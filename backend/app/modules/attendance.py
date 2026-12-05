"""QR check-in (member self-service), manual check-in by staff, staff attendance, member self-service views."""
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import brand
from app.core import checkin, engage, ratelimit, themes
from app.core.insights import local_today
from app.core.codes import member_display_id
from app.core.db import get_db, utcnow
from app.core.deps import TenantContext, get_current_user, require
from app.core.entitlements import enabled_features, org_is_operational
from app.core.errors import bad_request, forbidden, not_found
from app.core.ratelimit import client_ip
from app.core.security import verify_rotating_qr_token
from app.core.setup import ensure_live
from app.models import (
    Attendance, Branch, CheckinAttempt, Member, MemberStatus, MemberSubscription, Organization, Payment, SubscriptionStatus, User,
)
from app.modules.members import current_subscription, sub_out
from app.modules.membership_tools import dues_block

router = APIRouter(tags=["attendance"])
CHECKIN_USER_LIMIT = (10, 600)  # attempts per member login per 10 minutes
CHECKIN_IP_LIMIT = (60, 600)  # per IP: a whole gym can share one Wi-Fi, so this is looser


class QrCheckinIn(BaseModel):
    branch_code: str = Field(min_length=4, max_length=16)
    token: str | None = Field(None, max_length=200)  # rotating QR token (reception screen)
    latitude: float | None = Field(None, ge=-90, le=90)
    longitude: float | None = Field(None, ge=-180, le=180)
    accuracy: float | None = Field(None, ge=0, le=100_000, description="GPS accuracy in metres, as the phone reports it")


class ManualCheckinIn(BaseModel):
    member_id: int
    branch_id: int | None = None
    force: bool = False  # manager override for expired memberships, used-up visits and overdue dues


def membership_problem(db: Session, member: Member, branch: Branch) -> tuple[str | None, MemberSubscription | None]:
    """(reason code or None, current subscription). Respects single-branch vs all-branch memberships."""
    if member.home_branch_id != branch.id and not member.all_branch_access:
        return "wrong_branch", None
    sub = current_subscription(db, member.id)
    if not sub or sub.end_date < date.today() or sub.status == SubscriptionStatus.frozen \
            or member.status == MemberStatus.inactive:
        return "membership_inactive", sub
    if sub.visits_allowed is not None and sub.visits_used >= sub.visits_allowed:
        return "no_visits_left", sub
    return None, sub


def _use_visit(sub: MemberSubscription | None) -> None:
    """Visit-based plans: an accepted (new) check-in uses one visit."""
    if sub is not None and sub.visits_allowed is not None:
        sub.visits_used += 1


def _dues_text(amount, due) -> str:
    return f"₹{amount} was due on {due:%d %b}."


def _validate_membership(db: Session, member: Member, branch: Branch) -> MemberSubscription:
    """Desk check-in: same rules, answered as errors the desk screen already understands."""
    reason, sub = membership_problem(db, member, branch)
    if reason == "wrong_branch":
        raise forbidden("Membership is not valid at this branch")
    if reason:
        if sub and sub.status == SubscriptionStatus.frozen:
            raise bad_request("Membership is frozen. Unfreeze it first.")
        if reason == "no_visits_left":
            raise HTTPException(status.HTTP_402_PAYMENT_REQUIRED,
                                {"code": "no_visits_left", "message": "All visits on this plan are used. Please renew."})
        raise HTTPException(status.HTTP_402_PAYMENT_REQUIRED,
                            {"code": "membership_expired", "message": "Membership expired. Please renew."})
    return sub


def _lock_member(db: Session, member: Member) -> None:
    """Row lock on the member until commit: two fast taps (or desk + phone) are handled one after the other,
    so the second one sees the first check-in and can't create a second row."""
    db.execute(select(Member.id).where(Member.id == member.id).with_for_update())


def _recent_checkin(db: Session, org_id: int, member: Member, gap_hours: int) -> Attendance | None:
    return db.scalar(select(Attendance).where(
        Attendance.org_id == org_id, Attendance.member_id == member.id,
        Attendance.check_in_at > utcnow() - timedelta(hours=gap_hours)).order_by(Attendance.id.desc()).limit(1))


def _local_time(dt: datetime) -> str:
    return dt.astimezone(checkin.tz()).strftime("%I:%M %p").lstrip("0")


def _do_checkin(db: Session, org_id: int, branch: Branch, member: Member, method: str,
                recorded_by: int | None = None, flags: list[str] | None = None) -> tuple[Attendance, bool]:
    _lock_member(db, member)
    recent = _recent_checkin(db, org_id, member, branch.checkin_min_gap_hours)
    if recent:
        return recent, False
    a = Attendance(org_id=org_id, branch_id=branch.id, member_id=member.id, method=method,
                   recorded_by=recorded_by, flags=flags or None)
    db.add(a)
    db.flush()
    return a, True


def _result(member: Member, sub: MemberSubscription | None, a: Attendance, new: bool, branch: Branch,
            warning: str | None = None) -> dict:
    return {"checked_in": True, "warning": warning, "duplicate": not new, "attendance_id": a.id, "at": a.check_in_at,
            "at_local": _local_time(a.check_in_at),
            "message": f"Welcome, {member.full_name.split()[0]}!" if new
            else f"You already checked in at {_local_time(a.check_in_at)}.",
            "member": {"id": member.id, "name": member.full_name, "code": member.member_code},
            "branch": {"id": branch.id, "name": branch.name, "area": branch.area},
            "subscription": sub_out(sub)}


def _record(db: Session, request: Request | None, *, branch: Branch, user_id: int | None, member: Member | None,
            status_: str, reason: str | None = None, loc: checkin.LocationResult | None = None,
            flags: list[str] | None = None, attendance_id: int | None = None, source: str = "qr_location") -> None:
    db.add(CheckinAttempt(
        org_id=branch.org_id, branch_id=branch.id, member_id=member.id if member else None, user_id=user_id,
        attendance_id=attendance_id, source=source, status=status_, reason=reason,
        distance_m=loc.distance_m if loc else None, accuracy_m=loc.accuracy_m if loc else None,
        flags=flags or [], ip=client_ip(request)[:64] if request else None,
        user_agent=(request.headers.get("user-agent") or "")[:255] if request else None))


def _refuse(db: Session, request: Request, *, branch: Branch, user: User, member: Member | None, reason: str,
            loc: checkin.LocationResult | None = None, message: str | None = None, extra: dict | None = None):
    """Log the refused attempt (committed, so it survives the error) and answer the member."""
    _record(db, request, branch=branch, user_id=user.id, member=member, status_="refused", reason=reason, loc=loc)
    db.commit()
    code, default = checkin.REFUSALS[reason]
    detail = {"code": reason, "status": "refused", "message": message or default, **(extra or {})}
    if loc and loc.distance_m is not None and reason == "too_far":
        detail["distance_m"] = loc.distance_m
    raise HTTPException(code, detail)


@router.post("/me/checkin")
def qr_checkin(body: QrCheckinIn, request: Request, user: User = Depends(get_current_user),
               db: Session = Depends(get_db)):
    """Member scanned the branch QR poster. Every decision is made here; see app/core/checkin.py."""
    ratelimit.enforce(f"checkin:user:{user.id}", *CHECKIN_USER_LIMIT,
                      "Too many check-in attempts. Please wait a few minutes or ask the front desk.")
    ratelimit.enforce(f"checkin:ip:{client_ip(request)}", *CHECKIN_IP_LIMIT)
    # a. branch code -> gym and branch
    branch = db.scalar(select(Branch).where(Branch.code == body.branch_code.upper(), Branch.is_active.is_(True)))
    if not branch:
        raise not_found("Branch")
    org = db.get(Organization, branch.org_id)
    feats = enabled_features(db, org)
    if not org_is_operational(org) or "attendance_qr" not in feats:
        raise not_found("Branch")
    ensure_live(org)
    # b. this login's member record in THIS gym only (the same phone can be a member of several gyms)
    member = db.scalar(select(Member).where(Member.org_id == org.id, Member.user_id == user.id))
    if not member:
        _refuse(db, request, branch=branch, user=user, member=None, reason="not_a_member")
    # c. membership active and valid at this branch
    reason, sub = membership_problem(db, member, branch)
    if reason:
        _refuse(db, request, branch=branch, user=user, member=member, reason=reason)
    # c2. gym's dues rule: overdue balance -> warn or refuse
    warning = None
    dues = dues_block(org, feats, sub)
    if dues and dues[0] == "block":
        _refuse(db, request, branch=branch, user=user, member=member, reason="dues_overdue",
                message=f"{_dues_text(dues[1], dues[2])} Please clear it at the front desk to check in.",
                extra={"amount_due": str(dues[1])})
    elif dues:
        warning = f"{_dues_text(dues[1], dues[2])} Please clear it at the front desk."
    # d. opening hours (± 30 min)
    if not checkin.is_open(branch.opening_hours, utcnow()):
        hours = checkin.hours_text(branch.opening_hours)
        _refuse(db, request, branch=branch, user=user, member=member, reason="outside_hours",
                message=f"The gym is closed right now. Check-in works during opening hours: {hours}." if hours else None)
    # rotating reception-screen QR, for gyms that use it
    method = "qr_location"
    if "qr_rotating" in feats and (not body.token or not verify_rotating_qr_token(branch.qr_secret, body.token)):
        _refuse(db, request, branch=branch, user=user, member=member, reason="qr_expired")
    # e. one accepted check-in per gap: lock the member row so two fast taps can't both get through
    _lock_member(db, member)
    recent = _recent_checkin(db, org.id, member, branch.checkin_min_gap_hours)
    if recent:
        _record(db, request, branch=branch, user_id=user.id, member=member, status_="refused", reason="duplicate",
                attendance_id=recent.id)
        db.commit()
        return {**_result(member, sub, recent, False, branch, warning), "status": "accepted"}
    # f. distance to the branch (coordinates are used for this calculation only, never stored)
    loc = checkin.check_location(
        branch_lat=branch.latitude, branch_lng=branch.longitude, radius_m=branch.checkin_radius_m,
        required=branch.checkin_location_required, lat=body.latitude, lng=body.longitude, accuracy=body.accuracy)
    if loc.reason:
        _refuse(db, request, branch=branch, user=user, member=member, reason=loc.reason, loc=loc, message=loc.message)
    flags = list(loc.flags)
    refusals = db.scalar(select(func.count()).select_from(CheckinAttempt).where(
        CheckinAttempt.org_id == org.id, CheckinAttempt.member_id == member.id,
        CheckinAttempt.status == "refused", CheckinAttempt.reason != "duplicate",
        CheckinAttempt.created_at > utcnow() - timedelta(hours=24))) or 0
    if refusals >= checkin.MANY_REFUSALS:
        flags.append("many_refusals")
    # g. accepted
    before = engage.stats(db, member, local_today()) if "member_engage" in feats else None
    a = Attendance(org_id=org.id, branch_id=branch.id, member_id=member.id, method=method, flags=flags or None)
    db.add(a)
    _use_visit(sub)
    db.flush()
    _record(db, request, branch=branch, user_id=user.id, member=member, status_="accepted", loc=loc, flags=flags,
            attendance_id=a.id)
    celebrate = engage.celebration(before, engage.stats(db, member, local_today())) if before else None
    db.commit()
    return {**_result(member, sub, a, True, branch, warning), "status": "accepted", "celebrate": celebrate}


@router.post("/attendance/checkin")
def manual_checkin(body: ManualCheckinIn, request: Request,
                   ctx: TenantContext = Depends(require("attendance.write", "attendance_qr"))):
    ensure_live(ctx.org)
    member = ctx.db.get(Member, body.member_id)
    if not member or member.org_id != ctx.org_id:
        raise not_found("Member")
    # branch staff may check in their own branch's members, plus members whose plan covers every branch
    if not ctx.can_access_branch(member.home_branch_id) and not member.all_branch_access:
        raise not_found("Member")
    branch_id = body.branch_id or ctx.branch_id or member.home_branch_id
    branch = ctx.owned(Branch, branch_id)
    try:
        sub = _validate_membership(ctx.db, member, branch)
    except HTTPException:
        if not (body.force and ctx.can("subscriptions.write")):
            raise
        sub = current_subscription(ctx.db, member.id)
    warning = None
    dues = dues_block(ctx.org, ctx.features, sub)
    if dues:
        warning = f"{_dues_text(dues[1], dues[2])} Collect it before the member trains."
        if dues[0] == "block" and not (body.force and ctx.can("subscriptions.write")):
            raise HTTPException(status.HTTP_402_PAYMENT_REQUIRED,
                                {"code": "dues_overdue", "message": f"{_dues_text(dues[1], dues[2])} "
                                 "Collect the balance first, or a manager can let them in.",
                                 "amount_due": str(dues[1])})
    a, new = _do_checkin(ctx.db, ctx.org_id, branch, member, "manual", recorded_by=ctx.user.id)
    if new:
        _use_visit(sub)  # desk check-ins show up in the Check-in review too, with the staff member who did it
        _record(ctx.db, request, branch=branch, user_id=ctx.user.id, member=member, status_="accepted",
                attendance_id=a.id, source="manual")
    ctx.db.commit()
    return _result(member, sub, a, new, branch, warning)


@router.post("/attendance/{attendance_id}/checkout")
def checkout(attendance_id: int, ctx: TenantContext = Depends(require("attendance.write"))):
    a = ctx.owned(Attendance, attendance_id)
    a.check_out_at = a.check_out_at or utcnow()
    ctx.db.commit()
    return {"id": a.id, "check_out_at": a.check_out_at}


@router.get("/attendance")
def list_attendance(day: date | None = None, branch_id: int | None = None,
                    ctx: TenantContext = Depends(require("attendance.read"))):
    day = day or date.today()
    start = datetime.combine(day, datetime.min.time())
    conds = [Attendance.org_id == ctx.org_id, ctx.branch_filter(Attendance.branch_id),
             Attendance.check_in_at >= start, Attendance.check_in_at < start + timedelta(days=1)]
    if branch_id:
        conds.append(Attendance.branch_id == branch_id)
    rows = ctx.db.execute(
        select(Attendance, Member.full_name, Member.member_code, User.full_name)
        .outerjoin(Member, Member.id == Attendance.member_id)
        .outerjoin(User, User.id == Attendance.staff_user_id)
        .where(*conds).order_by(Attendance.check_in_at.desc())
    ).all()
    return [{"id": a.id, "branch_id": a.branch_id, "member_id": a.member_id, "member_name": mn, "member_code": mc,
             "staff_user_id": a.staff_user_id, "staff_name": sn, "check_in_at": a.check_in_at,
             "check_out_at": a.check_out_at, "method": a.method} for a, mn, mc, sn in rows]


@router.post("/attendance/staff/checkin")
def staff_checkin(ctx: TenantContext = Depends(require("branches.read", "staff_attendance"))):
    branch_id = ctx.branch_id or ctx.db.scalar(
        select(Branch.id).where(Branch.org_id == ctx.org_id).order_by(Branch.id).limit(1))
    today = datetime.combine(date.today(), datetime.min.time())
    existing = ctx.db.scalar(select(Attendance).where(
        Attendance.staff_user_id == ctx.user.id, Attendance.org_id == ctx.org_id, Attendance.check_in_at >= today))
    if existing:
        if not existing.check_out_at:
            existing.check_out_at = utcnow()
            ctx.db.commit()
        return {"id": existing.id, "check_in_at": existing.check_in_at, "check_out_at": existing.check_out_at}
    a = Attendance(org_id=ctx.org_id, branch_id=branch_id, staff_user_id=ctx.user.id, method="manual")
    ctx.db.add(a)
    ctx.db.commit()
    return {"id": a.id, "check_in_at": a.check_in_at, "check_out_at": None}


# ---------------- Member self-service (PWA) ----------------
@router.get("/me/gyms")
def my_gyms(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    out = []
    for m in db.scalars(select(Member).where(Member.user_id == user.id)):
        org = db.get(Organization, m.org_id)
        feats = enabled_features(db, org)
        if "member_app" not in feats:
            continue
        branch = db.get(Branch, m.home_branch_id)
        sub = current_subscription(db, m.id)
        pays = db.scalars(select(Payment).where(Payment.member_id == m.id, Payment.status != "void").order_by(Payment.paid_at.desc()).limit(10))
        visits = db.scalars(select(Attendance.check_in_at).where(Attendance.member_id == m.id)
                            .order_by(Attendance.check_in_at.desc()).limit(30))
        out.append({
            "member_id": m.id, "member_code": m.member_code, "member_name": m.full_name, "gym": org.name, "org_id": org.id,
            "gym_code": org.gym_code, "member_display_id": member_display_id(org.gym_code, m.member_code),
            "home_branch": {"name": branch.name, "area": branch.area, "code": branch.code},
            "subscription": sub_out(sub),
            # member app shows "Pay now" only when the gym has online payments switched on and Razorpay connected
            "pay_online": "online_payments" in feats and bool((org.integrations or {}).get("razorpay")),
            "payments": [{"invoice_no": p.invoice_no, "amount": p.amount, "paid_at": p.paid_at,
                          "refunded_amount": p.refunded_amount} for p in pays],
            "recent_visits": list(visits),
            "theme": themes.effective(db, org, feats),
            # white-label gyms: logo, cover, banners, photos, hours and contact for the member home
            "brand": brand.member_view(db, org, feats),
        })
    return out
