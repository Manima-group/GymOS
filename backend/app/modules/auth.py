from datetime import timedelta

import jwt
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_db, utcnow
from app.core.entitlements import enabled_features
from app.core.deps import get_current_user
from app.core.utils import normalize_phone
from app.core.ratelimit import current_count, enforce, limit_ip
from app.core.security import (
    create_access_token, create_refresh_token, decode_token, generate_otp, hash_otp, hash_password,
    token_is_stale, verify_password,
)
from app.models import Member, Organization, OtpCode, PasswordReset, User
from app.modules.notify import send_otp, send_now

router = APIRouter(prefix="/auth", tags=["auth"])
LOGIN_FAIL_LIMIT, LOGIN_FAIL_WINDOW = 10, 900  # 10 wrong passwords per account per 15 minutes


class LoginIn(BaseModel):
    login: str = Field(min_length=3, max_length=160, description="email or phone")
    password: str = Field(min_length=1, max_length=128)


class TokenOut(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class RefreshIn(BaseModel):
    refresh_token: str


class OtpRequestIn(BaseModel):
    phone: str = Field(min_length=10, max_length=15)


class OtpVerifyIn(OtpRequestIn):
    code: str = Field(min_length=6, max_length=6)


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


def issue_tokens(db: Session, user: User) -> TokenOut:
    user.last_login_at = utcnow()
    db.commit()
    return TokenOut(access_token=create_access_token(user.id, password_changed_at=user.password_changed_at),
                    refresh_token=create_refresh_token(user.id, user.password_changed_at))


@router.post("/login", response_model=TokenOut, dependencies=[limit_ip("login", 30, 300)])
def login(body: LoginIn, db: Session = Depends(get_db)):
    fail_key = f"login_fail:id:{_ident(body.login)}"
    if get_settings().rate_limit_enabled and current_count(fail_key, LOGIN_FAIL_WINDOW) >= LOGIN_FAIL_LIMIT:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            {"code": "rate_limited", "message": "Too many failed attempts for this account. "
                                                               "Wait 15 minutes or reset your password."})
    user = _find_user(db, body.login)
    if not user or not user.is_active or not verify_password(body.password, user.password_hash):
        enforce(fail_key, LOGIN_FAIL_LIMIT, LOGIN_FAIL_WINDOW)  # counts failures only
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid credentials")
    return issue_tokens(db, user)


@router.post("/refresh", response_model=TokenOut)
def refresh(body: RefreshIn, db: Session = Depends(get_db)):
    try:
        payload = decode_token(body.refresh_token, "refresh")
    except jwt.PyJWTError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid refresh token")
    user = db.get(User, int(payload["sub"]))
    if not user or not user.is_active or token_is_stale(payload, user.password_changed_at):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session expired. Please log in again.")
    return TokenOut(access_token=create_access_token(user.id, password_changed_at=user.password_changed_at),
                    refresh_token=create_refresh_token(user.id, user.password_changed_at))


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
    send_otp(phone, "otp", {"code": code})
    if s.otp_dev_echo:
        resp["dev_otp"] = code
    return resp


@router.post("/otp/verify", response_model=TokenOut, dependencies=[limit_ip("otp_verify", 30, 600)])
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
    return issue_tokens(db, user)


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
    return issue_tokens(db, user)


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
    payload = {"code": code, "minutes": s.password_reset_ttl_minutes}
    if user.email:
        send_now("email", user.email, "password_reset", payload)
        resp["channel"] = "email"
    elif user.phone:
        send_otp(user.phone, "password_reset", payload)
        resp["channel"] = "phone"
    if s.otp_dev_echo:
        resp["dev_code"] = code
    return resp


@router.post("/password/reset", response_model=TokenOut, dependencies=[limit_ip("pwd_reset", 20, 900)])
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
    return issue_tokens(db, user)


@router.get("/me")
def me(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    orgs = []
    for ou in user.org_roles:
        if not ou.is_active:
            continue
        org = db.get(Organization, ou.org_id)
        orgs.append({
            "org_id": org.id, "name": org.name, "type": org.type.value, "status": org.status.value,
            "plan": org.plan.code, "role": ou.role.value, "branch_id": ou.branch_id,
            "features": sorted(enabled_features(db, org)),
        })
    memberships = [
        {"member_id": m.id, "org_id": m.org_id, "org_name": db.get(Organization, m.org_id).name,
         "home_branch_id": m.home_branch_id}
        for m in db.scalars(select(Member).where(Member.user_id == user.id))
    ]
    return {
        "id": user.id, "full_name": user.full_name, "email": user.email, "phone": user.phone,
        "is_platform_admin": user.is_platform_admin, "staff_of": orgs, "member_of": memberships,
    }
