from datetime import timedelta

import jwt
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import brand
from app.core.codes import find_org_by_code, member_display_id, staff_display_id
from app.core.config import get_settings
from app.core.db import get_db, utcnow
from app.core.entitlements import enabled_features
from app.core.deps import get_current_user
from app.core.utils import normalize_phone
from app.core.ratelimit import current_count, enforce, limit_ip
from app.core.security import (
    create_access_token, create_mfa_token, create_refresh_token, decode_token, generate_otp, hash_otp,
    hash_password, session_claims, token_is_stale, verify_password,
)
from app.core import themes, totp
from app.models import AuditLog, Branch, Member, Organization, OrgUser, OtpCode, PasswordReset, User
from app.modules.notify import send_otp, send_now

router = APIRouter(prefix="/auth", tags=["auth"])
LOGIN_FAIL_LIMIT, LOGIN_FAIL_WINDOW = 10, 900  # 10 wrong passwords per account per 15 minutes


class LoginIn(BaseModel):
    login: str = Field(min_length=3, max_length=160, description="email or phone")
    password: str = Field(min_length=1, max_length=128)
    gym_code: str | None = Field(None, max_length=20, description="staff login: the gym to open (e.g. POWERFIT)")


class TokenOut(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    # set when the user logged in with a gym code: the gym (and branch) the app should open.
    # A UI hint only; every request is still checked against the user's staff membership.
    org_id: int | None = None
    branch_id: int | None = None


class RefreshIn(BaseModel):
    refresh_token: str


class OtpRequestIn(BaseModel):
    phone: str = Field(min_length=10, max_length=15)
    gym_code: str | None = Field(None, max_length=20, description="the gym's own app (white-label): its name goes in the OTP message")


class OtpVerifyIn(BaseModel):
    phone: str = Field(min_length=10, max_length=15)
    code: str = Field(min_length=6, max_length=6)


def _brand_name(db: Session, org: Organization | None, phone: str | None = None, user_id: int | None = None) -> str:
    """The name in login and reset messages: a white-label gym's own name when the person belongs to it."""
    if org is None or not brand.is_on(enabled_features(db, org)):
        return brand.PLATFORM
    belongs = (phone and db.scalar(select(Member.id).where(Member.org_id == org.id, Member.phone == phone).limit(1))) \
        or (user_id and db.scalar(select(OrgUser.id).where(OrgUser.org_id == org.id, OrgUser.user_id == user_id)))
    return org.name[:30] if belongs else brand.PLATFORM


class PasswordChangeIn(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8, max_length=128)


class ForgotIn(BaseModel):
    login: str = Field(min_length=3, max_length=160, description="email or phone")


class ResetIn(ForgotIn):
    code: str = Field(min_length=6, max_length=6)
    new_password: str = Field(min_length=8, max_length=128)


def _ident(login: str) -> str:
    """Canonical form of an email/phone, so "+91 98765 43210" and "9876543210" share one rate-limit counter."""
    ident = login.strip().lower()
    return ident if "@" in ident else normalize_phone(ident)


def _find_user(db: Session, login: str) -> User | None:
    ident = _ident(login)
    if "@" in ident:
        return db.scalar(select(User).where(User.email == ident))
    return db.scalar(select(User).where(User.phone == ident))


def _set_password(db: Session, user: User, new_password: str) -> None:
    user.password_hash = hash_password(new_password)
    user.password_changed_at = utcnow()  # signs out every other device


def _tokens(user: User, mfa: bool) -> TokenOut:
    claims = {**session_claims(user), **({"mfa": True} if mfa else {})}
    return TokenOut(access_token=create_access_token(user.id, claims),
                    refresh_token=create_refresh_token(user.id, extra=claims))


def issue_tokens(db: Session, user: User, mfa: bool = False) -> TokenOut:
    user.last_login_at = utcnow()
    db.commit()
    return _tokens(user, mfa)


def sign_in(db: Session, user: User) -> dict:
    """First factor done (password, SMS code or reset code). With two-step login on, hand back a short-lived
    challenge instead of tokens; the authenticator code is exchanged for tokens at /auth/2fa/verify."""
    if user.two_factor_enabled:
        db.commit()
        return {"mfa_required": True, "mfa_token": create_mfa_token(user.id, session_claims(user))}
    return issue_tokens(db, user).model_dump()


@router.post("/login", dependencies=[limit_ip("login", 30, 300)])
def login(body: LoginIn, db: Session = Depends(get_db)):
    fail_key = f"login_fail:id:{_ident(body.login)}"
    if get_settings().rate_limit_enabled and current_count(fail_key, LOGIN_FAIL_WINDOW) >= LOGIN_FAIL_LIMIT:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            {"code": "rate_limited", "message": "Too many failed attempts for this account. "
                                                               "Wait 15 minutes or reset your password."})
    org = None
    if body.gym_code and body.gym_code.strip():
        org = find_org_by_code(db, body.gym_code)
        if not org:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED,
                                {"code": "gym_code_unknown", "message": "No gym found with this gym code"})
    user = _find_user(db, body.login)
    if not user or not user.is_active or not verify_password(body.password, user.password_hash):
        enforce(fail_key, LOGIN_FAIL_LIMIT, LOGIN_FAIL_WINDOW)  # counts failures only
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid credentials")
    if org is None:
        return sign_in(db, user)
    ou = db.scalar(select(OrgUser).where(OrgUser.org_id == org.id, OrgUser.user_id == user.id,
                                         OrgUser.is_active.is_(True)))
    if not ou:
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            {"code": "not_staff_of_gym",
                             "message": f"This account isn't on the staff of {org.gym_code}. Check the gym code, "
                                        "or ask the gym owner to add you."})
    # which gym (and branch) the app should open: a UI hint only, every request is still checked
    return {**sign_in(db, user), "org_id": org.id, "branch_id": ou.branch_id}


@router.post("/refresh", response_model=TokenOut)
def refresh(body: RefreshIn, db: Session = Depends(get_db)):
    try:
        payload = decode_token(body.refresh_token, "refresh")
    except jwt.PyJWTError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid refresh token")
    user = db.get(User, int(payload["sub"]))
    if not user or not user.is_active or token_is_stale(payload, user.password_changed_at, user.token_version):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session expired. Please log in again.")
    return _tokens(user, bool(payload.get("mfa")))


@router.post("/otp/request", dependencies=[limit_ip("otp_req", 10, 600)])
def otp_request(body: OtpRequestIn, db: Session = Depends(get_db)):
    """Member login via phone OTP. Only phones registered as a member or user can receive an OTP."""
    phone = normalize_phone(body.phone)
    enforce(f"otp_req:phone:{phone}", 5, 3600, "Too many OTP requests for this number. Try again in an hour.")
    known = db.scalar(select(Member.id).where(Member.phone == phone).limit(1)) or db.scalar(
        select(User.id).where(User.phone == phone))
    resp: dict = {"sent": True}
    if not known:
        return resp  # don't reveal whether a phone is registered
    recent = db.scalar(select(OtpCode).where(
        OtpCode.phone == phone, OtpCode.created_at > utcnow() - timedelta(seconds=30)))
    if recent:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Please wait before requesting another OTP")
    code = generate_otp()
    s = get_settings()
    db.add(OtpCode(phone=phone, code_hash=hash_otp(code),
                   expires_at=utcnow() + timedelta(minutes=s.otp_ttl_minutes)))
    db.commit()
    org = find_org_by_code(db, body.gym_code) if (body.gym_code or "").strip() else None
    send_otp(phone, "otp", {"code": code, "brand": _brand_name(db, org, phone=phone)})
    if s.otp_dev_echo:
        resp["dev_otp"] = code
    return resp


@router.post("/otp/verify", dependencies=[limit_ip("otp_verify", 30, 600)])
def otp_verify(body: OtpVerifyIn, db: Session = Depends(get_db)):
    phone = normalize_phone(body.phone)
    otp = db.scalar(select(OtpCode).where(OtpCode.phone == phone, OtpCode.used.is_(False))
                    .order_by(OtpCode.id.desc()).limit(1))
    if not otp or otp.expires_at < utcnow() or otp.attempts >= 5:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "OTP expired, request a new one")
    if otp.code_hash != hash_otp(body.code):
        otp.attempts += 1
        db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Incorrect OTP")
    otp.used = True
    user = db.scalar(select(User).where(User.phone == phone))
    if user and user.is_platform_admin:
        # Manima admin accounts can open every gym, so an SMS code alone is never enough: password only.
        db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Use your password to sign in to this account")
    if user and not user.is_active:
        db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Account disabled")
    members = list(db.scalars(select(Member).where(Member.phone == phone)))
    if not user:
        if not members:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Phone not registered")
        user = User(full_name=members[0].full_name, phone=phone)
        db.add(user)
        db.flush()
    for m in members:  # link member profiles across gyms to this login
        if m.user_id is None:
            m.user_id = user.id
    return sign_in(db, user)


@router.post("/password/change", response_model=TokenOut)
def change_password(body: PasswordChangeIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Logged-in user changes their password. Other devices are signed out; this one gets fresh tokens."""
    enforce(f"pwd_change:user:{user.id}", 10, 900)
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Current password is incorrect")
    if body.current_password == body.new_password:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "New password must be different")
    _set_password(db, user, body.new_password)
    db.commit()
    return issue_tokens(db, user, mfa=getattr(user, "_token_mfa", False))


@router.post("/password/forgot", dependencies=[limit_ip("pwd_forgot", 10, 900)])
def forgot_password(body: ForgotIn, db: Session = Depends(get_db)):
    """Send a 6-digit reset code to the account's email (or phone if it has no email).
    Always answers the same way so nobody can probe which accounts exist."""
    enforce(f"pwd_forgot:id:{_ident(body.login)}", 3, 3600,
            "Too many reset requests for this account. Try again in an hour.")
    s = get_settings()
    resp: dict = {"sent": True, "message": "If this account exists, a reset code has been sent."}
    user = _find_user(db, body.login)
    if not user or not user.is_active or not user.password_hash:
        return resp
    code = generate_otp()
    db.add(PasswordReset(user_id=user.id, code_hash=hash_otp(code),
                         expires_at=utcnow() + timedelta(minutes=s.password_reset_ttl_minutes)))
    db.commit()
    orgs = [ou.org_id for ou in user.org_roles]
    org = db.get(Organization, orgs[0]) if len(orgs) == 1 else None  # staff of one gym: that gym's name
    payload = {"code": code, "minutes": s.password_reset_ttl_minutes, "brand": _brand_name(db, org, user_id=user.id)}
    if user.email:
        send_now("email", user.email, "password_reset", payload)
        resp["channel"] = "email"
    elif user.phone:
        send_otp(user.phone, "password_reset", payload)
        resp["channel"] = "phone"
    if s.otp_dev_echo:
        resp["dev_code"] = code
    return resp


@router.post("/password/reset", dependencies=[limit_ip("pwd_reset", 20, 900)])
def reset_password(body: ResetIn, db: Session = Depends(get_db)):
    user = _find_user(db, body.login)
    pr = db.scalar(select(PasswordReset).where(PasswordReset.user_id == user.id, PasswordReset.used.is_(False))
                   .order_by(PasswordReset.id.desc()).limit(1)) if user else None
    if not pr or pr.expires_at < utcnow() or pr.attempts >= 5:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Reset code expired. Please request a new one.")
    if pr.code_hash != hash_otp(body.code):
        pr.attempts += 1
        db.commit()
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Incorrect reset code")
    pr.used = True
    _set_password(db, user, body.new_password)
    db.commit()
    return sign_in(db, user)  # a reset code never skips the authenticator step


@router.get("/me")
def me(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    orgs = []
    for ou in user.org_roles:
        if not ou.is_active:
            continue
        org = db.get(Organization, ou.org_id)
        branch = db.get(Branch, ou.branch_id) if ou.branch_id else None
        orgs.append({
            "org_id": org.id, "name": org.name, "type": org.type.value, "status": org.status.value,
            "plan": org.plan.code, "role": ou.role.value, "branch_id": ou.branch_id,
            "features": sorted(enabled_features(db, org)), "gym_code": org.gym_code,
            "branch_name": branch.name if branch else None,
            "staff_id": staff_display_id(org.gym_code, ou.staff_code),
            "theme": themes.effective(db, org),
        })
    memberships = []
    for m in db.scalars(select(Member).where(Member.user_id == user.id)):
        org = db.get(Organization, m.org_id)
        memberships.append({"member_id": m.id, "org_id": m.org_id, "org_name": org.name, "gym_code": org.gym_code,
                            "home_branch_id": m.home_branch_id, "member_code": m.member_code,
                            "member_display_id": member_display_id(org.gym_code, m.member_code)})
    return {
        "id": user.id, "full_name": user.full_name, "email": user.email, "phone": user.phone,
        "is_platform_admin": user.is_platform_admin, "staff_of": orgs, "member_of": memberships,
        "two_factor_enabled": user.two_factor_enabled,
    }


# ---------------- sign out everywhere ----------------
@router.post("/logout-all")
def logout_all(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Lost phone, shared computer, staff member left: every login of this account ends now, this one too."""
    user.token_version = (user.token_version or 0) + 1
    db.add(AuditLog(user_id=user.id, action="auth.logout_all", entity="user", entity_id=str(user.id), data={}))
    db.commit()
    return {"ok": True}


# ---------------- two-step login (authenticator app) ----------------
class MfaVerifyIn(BaseModel):
    mfa_token: str = Field(max_length=2000)
    code: str = Field(min_length=6, max_length=12, description="6-digit app code or an 8-digit backup code")


class PasswordIn(BaseModel):
    password: str = Field(min_length=1, max_length=128)


class CodeIn(BaseModel):
    code: str = Field(min_length=6, max_length=12)


class DisableIn(PasswordIn, CodeIn):
    pass


def _check_second_factor(db: Session, user: User, code: str) -> bool:
    """An authenticator code (not reused) or an unused backup code."""
    secret = totp.unseal(user.totp_secret_enc or "")
    if secret:
        step = totp.verify(secret, code, user.totp_last_step)
        if step is not None:
            user.totp_last_step = step
            return True
    digits = "".join(c for c in code if c.isdigit())
    if len(digits) == 8 and user.backup_codes:
        h = totp.hash_backup(digits)
        if h in user.backup_codes:
            user.backup_codes = [c for c in user.backup_codes if c != h]  # each backup code works once
            return True
    return False


@router.post("/2fa/verify", dependencies=[limit_ip("mfa_verify", 30, 600)])
def mfa_verify(body: MfaVerifyIn, db: Session = Depends(get_db)):
    try:
        payload = decode_token(body.mfa_token, "mfa")
    except jwt.PyJWTError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Login expired. Please enter your password again.")
    user = db.get(User, int(payload["sub"]))
    if not user or not user.is_active or not user.two_factor_enabled or \
            token_is_stale(payload, user.password_changed_at, user.token_version):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Login expired. Please enter your password again.")
    enforce(f"mfa:user:{user.id}", 6, 900, "Too many wrong codes. Wait 15 minutes and try again.")
    if not _check_second_factor(db, user, body.code):
        db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong code. Check the time on your phone and try again.")
    return issue_tokens(db, user, mfa=True)


@router.get("/2fa")
def mfa_status(user: User = Depends(get_current_user)):
    return {"enabled": user.two_factor_enabled, "enabled_at": user.totp_enabled_at,
            "backup_codes_left": len(user.backup_codes or []),
            "required": user.is_platform_admin and get_settings().require_admin_2fa}


@router.post("/2fa/setup")
def mfa_setup(body: PasswordIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Step 1: a new secret to scan into the authenticator app. Nothing changes until /2fa/enable."""
    enforce(f"pwd_check:user:{user.id}", 10, 900)
    if not verify_password(body.password, user.password_hash):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Password is incorrect")
    secret = totp.new_secret()
    user.totp_pending_enc = totp.seal(secret)
    db.commit()
    account = user.email or user.phone or str(user.id)
    return {"secret": secret, "otpauth_uri": totp.otpauth_uri(secret, account)}


@router.post("/2fa/enable")
def mfa_enable(body: CodeIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Step 2: prove the app is set up by typing its current code. Returns one-time backup codes, shown once."""
    enforce(f"mfa_enable:user:{user.id}", 10, 900)
    secret = totp.unseal(user.totp_pending_enc or "")
    step = totp.verify(secret, body.code) if secret else None
    if step is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "That code didn't match. Scan the QR again and retry.")
    codes = totp.new_backup_codes()
    user.totp_secret_enc, user.totp_pending_enc = user.totp_pending_enc, None
    user.totp_enabled_at, user.totp_last_step = utcnow(), step
    user.backup_codes = [totp.hash_backup(c) for c in codes]
    db.add(AuditLog(user_id=user.id, action="auth.2fa_enable", entity="user", entity_id=str(user.id), data={}))
    tokens = issue_tokens(db, user, mfa=True)
    return {"enabled": True, "backup_codes": [f"{c[:4]}-{c[4:]}" for c in codes], **tokens.model_dump()}


@router.post("/2fa/disable")
def mfa_disable(body: DisableIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    enforce(f"pwd_check:user:{user.id}", 10, 900)
    if not user.two_factor_enabled:
        return {"enabled": False}
    if not verify_password(body.password, user.password_hash) or not _check_second_factor(db, user, body.code):
        db.commit()
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Password or code is incorrect")
    user.totp_secret_enc = user.totp_pending_enc = None
    user.totp_enabled_at, user.totp_last_step, user.backup_codes = None, None, None
    db.add(AuditLog(user_id=user.id, action="auth.2fa_disable", entity="user", entity_id=str(user.id), data={}))
    db.commit()
    return {"enabled": False}
