"""Branches (with QR posters) and staff management."""
import io

import qrcode
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import Response
from PIL import Image, ImageDraw, ImageFont
from pydantic import BaseModel, EmailStr, Field, model_validator
from sqlalchemy import select

from app.core import brand
from app.core import checkin
from app.core.codes import next_staff_code, staff_display_id
from app.core.audit import audit
from app.core.config import get_settings
from app.core.deps import TenantContext, require
from app.core.entitlements import check_limit
from app.core.errors import bad_request, forbidden
from app.core.security import hash_password, new_secret, rotating_qr_token
from app.core.utils import normalize_phone
from app.models import Branch, OrgType, OrgUser, StaffRole, User
from app.modules.onboarding import create_branch

router = APIRouter(tags=["branches & staff"])


class BranchIn(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    area: str = Field(min_length=2, max_length=120)
    address: str = ""
    phone: str | None = None
    latitude: float | None = Field(None, ge=-90, le=90)
    longitude: float | None = Field(None, ge=-180, le=180)
    checkin_radius_m: int = Field(checkin.RADIUS_DEFAULT, ge=checkin.RADIUS_MIN, le=checkin.RADIUS_MAX)


class BranchPatch(BaseModel):
    name: str | None = None
    area: str | None = None
    address: str | None = None
    phone: str | None = None
    latitude: float | None = Field(None, ge=-90, le=90)
    longitude: float | None = Field(None, ge=-180, le=180)
    checkin_radius_m: int | None = Field(None, ge=checkin.RADIUS_MIN, le=checkin.RADIUS_MAX)
    is_active: bool | None = None


class OpeningHours(BaseModel):
    slots: list[list[str]] = Field(min_length=1, max_length=3)
    closed_days: list[int] = Field(default_factory=list, max_length=7)


class CheckinSettingsIn(BaseModel):
    """Owner / manager: where the branch is and how strict check-in is. All limits are checked here (422)."""
    latitude: float | None = Field(None, ge=-90, le=90)
    longitude: float | None = Field(None, ge=-180, le=180)
    checkin_radius_m: int = Field(checkin.RADIUS_DEFAULT, ge=checkin.RADIUS_MIN, le=checkin.RADIUS_MAX)
    checkin_min_gap_hours: int = Field(checkin.GAP_DEFAULT, ge=checkin.GAP_MIN, le=checkin.GAP_MAX)
    checkin_location_required: bool = True
    opening_hours: OpeningHours | None = None

    @model_validator(mode="after")
    def _check(self):
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("Enter both latitude and longitude, or leave both empty")
        if self.latitude == 0 and self.longitude == 0:
            raise ValueError("0, 0 is in the sea. Use your branch's real location")
        if self.opening_hours is not None:
            checkin.validate_hours(self.opening_hours.model_dump())
        return self


def branch_out(b: Branch) -> dict:
    return {"id": b.id, "name": b.name, "area": b.area, "code": b.code, "address": b.address, "phone": b.phone,
            "latitude": b.latitude, "longitude": b.longitude, "checkin_radius_m": b.checkin_radius_m,
            "checkin_min_gap_hours": b.checkin_min_gap_hours, "checkin_location_required": b.checkin_location_required,
            "opening_hours": b.opening_hours, "opening_hours_text": checkin.hours_text(b.opening_hours),
            "has_location": b.latitude is not None and b.longitude is not None,
            "is_active": b.is_active, "checkin_url": f"{get_settings().public_base_url}/c/{b.code}"}


@router.get("/branches")
def list_branches(ctx: TenantContext = Depends(require("branches.read"))):
    rows = ctx.db.scalars(select(Branch).where(Branch.org_id == ctx.org_id, ctx.branch_filter(Branch.id))
                          .order_by(Branch.id))
    return [branch_out(b) for b in rows]


@router.post("/branches", status_code=201)
def add_branch(body: BranchIn, ctx: TenantContext = Depends(require("branches.write"))):
    check_limit(ctx.db, ctx.org, "max_branches")
    b = create_branch(ctx.db, ctx.org, body.name, body.area, body.address, body.phone)
    b.latitude, b.longitude, b.checkin_radius_m = body.latitude, body.longitude, body.checkin_radius_m
    if ctx.org.type == OrgType.single:
        ctx.org.type = OrgType.multi  # second branch => multi-branch owner
    audit(ctx.db, "branch.create", user_id=ctx.user.id, org_id=ctx.org_id, entity="branch", entity_id=b.id)
    ctx.db.commit()
    return branch_out(b)


@router.patch("/branches/{branch_id}")
def edit_branch(branch_id: int, body: BranchPatch, ctx: TenantContext = Depends(require("branches.write"))):
    b = ctx.owned(Branch, branch_id)
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(b, k, v)
    ctx.db.commit()
    return branch_out(b)


@router.put("/branches/{branch_id}/checkin-settings")
def checkin_settings(branch_id: int, body: CheckinSettingsIn,
                     ctx: TenantContext = Depends(require("branches.checkin_settings"))):
    """Check-in location, radius, minimum gap and opening hours. Owner, or a manager of this branch."""
    b = ctx.owned(Branch, branch_id)
    before = {"lat": b.latitude, "lng": b.longitude, "radius": b.checkin_radius_m, "gap": b.checkin_min_gap_hours,
              "required": b.checkin_location_required, "hours": b.opening_hours}
    b.latitude, b.longitude = body.latitude, body.longitude
    b.checkin_radius_m, b.checkin_min_gap_hours = body.checkin_radius_m, body.checkin_min_gap_hours
    b.checkin_location_required = body.checkin_location_required
    b.opening_hours = checkin.validate_hours(body.opening_hours.model_dump()) if body.opening_hours else None
    audit(ctx.db, "branch.checkin_settings", user_id=ctx.user.id, org_id=ctx.org_id, entity="branch", entity_id=b.id,
          before={k: str(v) for k, v in before.items()})
    ctx.db.commit()
    return branch_out(b)


@router.post("/branches/{branch_id}/rotate-qr-secret")
def rotate_secret(branch_id: int, ctx: TenantContext = Depends(require("branches.write"))):
    b = ctx.owned(Branch, branch_id)
    b.qr_secret = new_secret()
    audit(ctx.db, "branch.rotate_secret", user_id=ctx.user.id, org_id=ctx.org_id, entity="branch", entity_id=b.id)
    ctx.db.commit()
    return {"ok": True}


def _font(size: int):
    for path in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _qr_img(data: str, box: int) -> Image.Image:
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=box, border=2)
    qr.add_data(data)
    qr.make(fit=True)
    return qr.make_image(fill_color="black", back_color="white").convert("RGB")


@router.get("/branches/{branch_id}/qr-poster.png", response_class=Response)
def qr_poster(branch_id: int, ctx: TenantContext = Depends(require("branches.read", "attendance_qr"))):
    """Printable A5-ish poster: gym name, branch + area tag, check-in QR (+ enquiry QR if CRM enabled)."""
    b = ctx.owned(Branch, branch_id)
    base = get_settings().public_base_url
    W, H = 1240, 1754
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    color = (ctx.org.branding or {}).get("primary_color") or "#0F172A" if "white_label" in ctx.features else "#0F172A"
    d.rectangle([0, 0, W, 260], fill=color)
    logo = brand.logo_png(ctx.db, ctx.org, ctx.features, 180)
    if logo is not None:  # white-label: the gym's logo on a white tile at the top left
        tile = Image.new("RGB", (logo.width + 24, logo.height + 24), "white")
        tile.paste(logo, (12, 12), logo.convert("RGBA"))
        img.paste(tile, (40, (260 - tile.height) // 2))
    d.text((W // 2, 110), ctx.org.name, font=_font(78), fill="white", anchor="mm")
    d.text((W // 2, 200), f"{b.name}  •  {b.area}", font=_font(44), fill="white", anchor="mm")
    qr = _qr_img(f"{base}/c/{b.code}", 22).resize((820, 820))
    img.paste(qr, ((W - 820) // 2, 330))
    d.text((W // 2, 1200), "SCAN TO CHECK IN", font=_font(64), fill="#0F172A", anchor="mm")
    d.text((W // 2, 1275), f"Branch code: {b.code}", font=_font(36), fill="#475569", anchor="mm")
    if "crm" in ctx.features:
        small = _qr_img(f"{base}/c/{b.code}/join", 8).resize((280, 280))
        img.paste(small, (120, 1360))
        d.text((460, 1460), "New here? Scan to enquire", font=_font(40), fill="#0F172A")
        d.text((460, 1520), "or book a free trial", font=_font(34), fill="#475569")
    if not brand.is_on(ctx.features):
        d.text((W // 2, H - 50), "Powered by Gym-OS • Manima AI Tech Solutions", font=_font(26), fill="#94A3B8", anchor="mm")
    if ctx.role == StaffRole.owner and not (ctx.org.setup_state or {}).get("qr_poster"):
        ctx.org.setup_state = {**(ctx.org.setup_state or {}), "qr_poster": True}  # setup wizard step
        ctx.db.commit()
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return Response(buf.getvalue(), media_type="image/png",
                    headers={"Content-Disposition": f'inline; filename="{b.code}-qr.png"'})


@router.get("/branches/{branch_id}/live-qr")
def live_qr(branch_id: int, ctx: TenantContext = Depends(require("attendance.read", "qr_rotating"))):
    """For the reception tablet: a QR payload that changes every N seconds (anti-cheat)."""
    b = ctx.owned(Branch, branch_id)
    token = rotating_qr_token(b.qr_secret)
    return {"payload": f"{get_settings().public_base_url}/c/{b.code}?t={token}", "token": token,
            "refresh_seconds": get_settings().rotating_qr_window_seconds}


# ---------------- Staff ----------------
class StaffIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: EmailStr | None = None
    phone: str = Field(min_length=10, max_length=15)
    password: str = Field(min_length=8, max_length=128)
    role: StaffRole
    branch_id: int | None = None


class StaffPatch(BaseModel):
    role: StaffRole | None = None
    branch_id: int | None = None
    is_active: bool | None = None


def staff_out(ou: OrgUser, gym_code: str | None = None) -> dict:
    u = ou.user
    return {"id": ou.id, "user_id": u.id, "full_name": u.full_name, "email": u.email, "phone": u.phone,
            "role": ou.role.value, "branch_id": ou.branch_id, "is_active": ou.is_active,
            "staff_code": ou.staff_code, "staff_id": staff_display_id(gym_code, ou.staff_code),
            "grants": ou.perm_grants or [], "revokes": ou.perm_revokes or []}


@router.get("/staff")
def list_staff(ctx: TenantContext = Depends(require("staff.read"))):
    rows = ctx.db.scalars(select(OrgUser).where(OrgUser.org_id == ctx.org_id, ctx.branch_filter(OrgUser.branch_id))
                          .order_by(OrgUser.id))
    return [staff_out(ou, ctx.org.gym_code) for ou in rows]


@router.post("/staff", status_code=201)
def add_staff(body: StaffIn, ctx: TenantContext = Depends(require("staff.write"))):
    if body.role == StaffRole.owner:
        raise forbidden("Owners are assigned by Manima support")
    if body.branch_id is not None:
        ctx.owned(Branch, body.branch_id)
    elif body.role != StaffRole.manager and ctx.org.type == OrgType.multi:
        raise bad_request("Assign a branch to this staff member")
    check_limit(ctx.db, ctx.org, "max_staff")
    phone = normalize_phone(body.phone)
    email = body.email.lower() if body.email else None
    user = ctx.db.scalar(select(User).where(User.phone == phone))
    if user is None:
        if email and ctx.db.scalar(select(User.id).where(User.email == email)):
            raise HTTPException(status.HTTP_409_CONFLICT, "Email already used by another account")
        user = User(full_name=body.full_name, phone=phone, email=email, password_hash=hash_password(body.password))
        ctx.db.add(user)
        ctx.db.flush()
    elif ctx.db.scalar(select(OrgUser.id).where(OrgUser.org_id == ctx.org_id, OrgUser.user_id == user.id)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Already a staff member")
    ou = OrgUser(org_id=ctx.org_id, user_id=user.id, role=body.role, branch_id=body.branch_id,
                 staff_code=next_staff_code(ctx.db, ctx.org_id))
    ctx.db.add(ou)
    audit(ctx.db, "staff.create", user_id=ctx.user.id, org_id=ctx.org_id, entity="org_user", entity_id=user.id,
          role=body.role.value)
    ctx.db.commit()
    return staff_out(ou, ctx.org.gym_code)


@router.patch("/staff/{staff_id}")
def edit_staff(staff_id: int, body: StaffPatch, ctx: TenantContext = Depends(require("staff.write"))):
    ou = ctx.db.get(OrgUser, staff_id)
    if not ou or ou.org_id != ctx.org_id:
        raise HTTPException(404, "Staff not found")
    if ou.role == StaffRole.owner or body.role == StaffRole.owner:
        raise forbidden("Owner role can't be changed here")
    data = body.model_dump(exclude_unset=True)
    if data.get("branch_id") is not None:
        ctx.owned(Branch, data["branch_id"])
    for k, v in data.items():
        setattr(ou, k, v)
    audit(ctx.db, "staff.update", user_id=ctx.user.id, org_id=ctx.org_id, entity="org_user", entity_id=ou.id,
          changes={k: str(v) for k, v in data.items()})
    ctx.db.commit()
    return staff_out(ou, ctx.org.gym_code)


@router.post("/staff/{staff_id}/sign-out")
def sign_out_staff(staff_id: int, ctx: TenantContext = Depends(require("staff.write"))):
    """End every login of this staff member right away (lost phone, left the job). They can log in again
    unless you also switch them off."""
    ou = ctx.db.get(OrgUser, staff_id)
    if not ou or ou.org_id != ctx.org_id:
        raise HTTPException(404, "Staff not found")
    if ou.role == StaffRole.owner:
        raise forbidden("Use \u201cSign out all devices\u201d in your own account instead")
    ou.user.token_version = (ou.user.token_version or 0) + 1
    audit(ctx.db, "staff.sign_out", user_id=ctx.user.id, org_id=ctx.org_id, entity="org_user", entity_id=ou.id)
    ctx.db.commit()
    return {"ok": True}
