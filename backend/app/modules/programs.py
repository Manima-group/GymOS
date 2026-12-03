"""Trainers & personal-training packages (feature `trainers`) and group classes with booking
(feature `classes`). Both are OFF by default; Manima enables them per gym."""
import secrets
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.config import get_settings
from app.core.db import get_db, utcnow
from app.core.deps import TenantContext, get_current_user, require
from app.core.entitlements import enabled_features, org_is_operational
from app.core.errors import bad_request, forbidden, not_found
from app.core.setup import ensure_live
from app.models import (
    Branch, ClassBooking, GymClass, Member, Organization, OrgUser, Payment, PtPackage, PtSession, PtSubscription,
    StaffRole, User,
)
from app.modules.billing import PaymentIn, _notify_channel, payment_out, post_payment
from app.modules.members import current_subscription
from app.modules.notify import queue

router = APIRouter(tags=["trainers & classes"])


def _tz() -> ZoneInfo:
    return ZoneInfo(get_settings().timezone)


def _trainer(ctx: TenantContext, user_id: int) -> OrgUser:
    ou = ctx.db.scalar(select(OrgUser).where(OrgUser.org_id == ctx.org_id, OrgUser.user_id == user_id,
                                             OrgUser.is_active.is_(True)))
    if not ou:
        raise bad_request("Trainer not found in your staff")
    return ou


# ======================= PT packages =======================
class PackageIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    sessions: int = Field(ge=1, le=500)
    validity_days: int = Field(ge=1, le=730)
    price: Decimal = Field(ge=0)
    description: str = ""


class PackagePatch(BaseModel):
    name: str | None = Field(None, min_length=2, max_length=120)
    sessions: int | None = Field(None, ge=1, le=500)
    validity_days: int | None = Field(None, ge=1, le=730)
    price: Decimal | None = Field(None, ge=0)
    description: str | None = None
    is_active: bool | None = None


def package_out(p: PtPackage) -> dict:
    return {"id": p.id, "name": p.name, "sessions": p.sessions, "validity_days": p.validity_days, "price": p.price,
            "description": p.description, "is_active": p.is_active}


@router.get("/pt/packages")
def list_packages(include_inactive: bool = False, ctx: TenantContext = Depends(require("plans.read", "trainers"))):
    stmt = select(PtPackage).where(PtPackage.org_id == ctx.org_id)
    if not include_inactive:
        stmt = stmt.where(PtPackage.is_active.is_(True))
    return [package_out(p) for p in ctx.db.scalars(stmt.order_by(PtPackage.sessions))]


@router.post("/pt/packages", status_code=201)
def create_package(body: PackageIn, ctx: TenantContext = Depends(require("plans.write", "trainers"))):
    p = PtPackage(org_id=ctx.org_id, **body.model_dump())
    ctx.db.add(p)
    ctx.db.commit()
    return package_out(p)


@router.patch("/pt/packages/{package_id}")
def update_package(package_id: int, body: PackagePatch, ctx: TenantContext = Depends(require("plans.write", "trainers"))):
    p = ctx.owned(PtPackage, package_id)
    for k, v in body.model_dump(exclude_unset=True).items():
        if v is not None:
            setattr(p, k, v)
    ctx.db.commit()
    return package_out(p)


# ======================= PT subscriptions =======================
class PtSellIn(BaseModel):
    package_id: int
    trainer_user_id: int
    start_date: date | None = None
    discount: Decimal = Field(Decimal(0), ge=0)
    payment: PaymentIn | None = None


def pt_out(s: PtSubscription, names: dict | None = None) -> dict:
    return {"id": s.id, "member_id": s.member_id, "trainer_user_id": s.trainer_user_id,
            "trainer_name": (names or {}).get(s.trainer_user_id), "package_id": s.package_id,
            "package_name": s.package.name, "sessions_total": s.sessions_total, "sessions_used": s.sessions_used,
            "sessions_left": s.sessions_left, "start_date": s.start_date, "end_date": s.end_date,
            "days_left": (s.end_date - date.today()).days, "price": s.price, "discount": s.discount,
            "amount_paid": s.amount_paid, "amount_due": s.amount_due, "status": s.status, "branch_id": s.branch_id}


def _names(db: Session, ids) -> dict:
    ids = {i for i in ids if i}
    return {u.id: u.full_name for u in db.scalars(select(User).where(User.id.in_(ids)))} if ids else {}


@router.post("/members/{member_id}/pt", status_code=201)
def sell_pt(member_id: int, body: PtSellIn, ctx: TenantContext = Depends(require("pt.write", "trainers"))):
    ensure_live(ctx.org)
    member = ctx.owned(Member, member_id)
    pkg = ctx.owned(PtPackage, body.package_id)
    if not pkg.is_active:
        raise bad_request("Package is inactive")
    if body.discount > pkg.price:
        raise bad_request("Discount exceeds price")
    trainer = _trainer(ctx, body.trainer_user_id)
    if trainer.role not in (StaffRole.trainer, StaffRole.owner, StaffRole.manager):
        raise bad_request("Pick a trainer")
    start = body.start_date or date.today()
    s = PtSubscription(org_id=ctx.org_id, branch_id=member.home_branch_id, member_id=member.id,
                       trainer_user_id=body.trainer_user_id, package_id=pkg.id, sessions_total=pkg.sessions,
                       start_date=start, end_date=start + timedelta(days=pkg.validity_days - 1), price=pkg.price,
                       discount=body.discount, amount_paid=Decimal(0))
    ctx.db.add(s)
    ctx.db.flush()
    pay = None
    if body.payment:
        body.payment.notes = body.payment.notes or f"PT: {pkg.name}"
        pay = post_payment(ctx.db, ctx.org, ctx.features, ctx.user.id, member, None, body.payment, pt_sub=s)
    audit(ctx.db, "pt.sell", user_id=ctx.user.id, org_id=ctx.org_id, entity="pt_subscription", entity_id=s.id)
    ctx.db.commit()
    return {"pt": pt_out(s, _names(ctx.db, [s.trainer_user_id])), "payment": payment_out(pay) if pay else None}


@router.get("/pt/subscriptions")
def list_pt(trainer_user_id: int | None = None, member_id: int | None = None,
            status_: str | None = Query("active", alias="status", pattern="^(active|completed|expired|cancelled|all)$"),
            ctx: TenantContext = Depends(require("members.read", "trainers"))):
    stmt = select(PtSubscription).where(PtSubscription.org_id == ctx.org_id,
                                        ctx.branch_filter(PtSubscription.branch_id))
    if ctx.role == StaffRole.trainer:  # trainers see their own clients only
        trainer_user_id = ctx.user.id
    if trainer_user_id:
        stmt = stmt.where(PtSubscription.trainer_user_id == trainer_user_id)
    if member_id:
        stmt = stmt.where(PtSubscription.member_id == member_id)
    if status_ and status_ != "all":
        stmt = stmt.where(PtSubscription.status == status_)
    rows = list(ctx.db.scalars(stmt.order_by(PtSubscription.end_date)))
    names = _names(ctx.db, [r.trainer_user_id for r in rows])
    members = {m.id: m for m in ctx.db.scalars(select(Member).where(Member.id.in_([r.member_id for r in rows])))} \
        if rows else {}
    return [{**pt_out(r, names), "member_name": members[r.member_id].full_name,
             "member_phone": members[r.member_id].phone} for r in rows]


class SessionIn(BaseModel):
    notes: str = Field("", max_length=500)
    held_at: datetime | None = None


@router.post("/pt/subscriptions/{pt_id}/sessions", status_code=201)
def log_session(pt_id: int, body: SessionIn, ctx: TenantContext = Depends(require("attendance.write", "trainers"))):
    """Mark one PT session as done (counts down). Trainers can only mark their own clients."""
    s = ctx.owned(PtSubscription, pt_id)
    if ctx.role == StaffRole.trainer and s.trainer_user_id != ctx.user.id:
        raise forbidden("This client belongs to another trainer")
    if s.status != "active":
        raise bad_request(f"PT package is {s.status}")
    if s.end_date < date.today():
        raise bad_request("PT package validity is over")
    if s.sessions_left <= 0:
        raise bad_request("No sessions left")
    ctx.db.add(PtSession(org_id=ctx.org_id, pt_subscription_id=s.id, trainer_user_id=s.trainer_user_id,
                         held_at=body.held_at or utcnow(), notes=body.notes, recorded_by=ctx.user.id))
    s.sessions_used += 1
    if s.sessions_left == 0:
        s.status = "completed"
    ctx.db.commit()
    return pt_out(s, _names(ctx.db, [s.trainer_user_id]))


@router.get("/pt/subscriptions/{pt_id}/sessions")
def list_sessions(pt_id: int, ctx: TenantContext = Depends(require("members.read", "trainers"))):
    s = ctx.owned(PtSubscription, pt_id)
    rows = ctx.db.scalars(select(PtSession).where(PtSession.pt_subscription_id == s.id).order_by(PtSession.held_at.desc()))
    return [{"id": r.id, "held_at": r.held_at, "notes": r.notes, "trainer_user_id": r.trainer_user_id} for r in rows]


@router.post("/pt/subscriptions/{pt_id}/payments", status_code=201)
def pay_pt(pt_id: int, body: PaymentIn, ctx: TenantContext = Depends(require("payments.write", "trainers"))):
    s = ctx.owned(PtSubscription, pt_id)
    member = ctx.db.get(Member, s.member_id)
    body.notes = body.notes or f"PT: {s.package.name}"
    p = post_payment(ctx.db, ctx.org, ctx.features, ctx.user.id, member, None, body, pt_sub=s)
    ctx.db.commit()
    return payment_out(p)


@router.post("/pt/subscriptions/{pt_id}/cancel")
def cancel_pt(pt_id: int, ctx: TenantContext = Depends(require("pt.write", "trainers"))):
    s = ctx.owned(PtSubscription, pt_id)
    s.status = "cancelled"
    audit(ctx.db, "pt.cancel", user_id=ctx.user.id, org_id=ctx.org_id, entity="pt_subscription", entity_id=s.id)
    ctx.db.commit()
    return pt_out(s)


@router.get("/reports/trainers")
def trainer_report(month: str | None = None, ctx: TenantContext = Depends(require("reports.read", "trainers"))):
    """Per trainer: active PT clients, sessions taken this month, PT sales and collections this month."""
    try:
        m = datetime.strptime(month, "%Y-%m").date() if month else date.today().replace(day=1)
    except ValueError:
        raise bad_request("month must look like 2026-12")
    nxt = (m.replace(day=28) + timedelta(days=4)).replace(day=1)
    start, end = datetime.combine(m, time.min), datetime.combine(nxt, time.min)
    staff = list(ctx.db.scalars(select(OrgUser).where(OrgUser.org_id == ctx.org_id, OrgUser.is_active.is_(True),
                                                      OrgUser.role == StaffRole.trainer,
                                                      ctx.branch_filter(OrgUser.branch_id))))
    pt_ids = [u.user_id for u in staff]
    in_scope = ctx.branch_filter(PtSubscription.branch_id)
    active = dict(ctx.db.execute(select(PtSubscription.trainer_user_id, func.count()).where(
        PtSubscription.org_id == ctx.org_id, in_scope, PtSubscription.status == "active")
        .group_by(PtSubscription.trainer_user_id)).all())
    sessions = dict(ctx.db.execute(select(PtSession.trainer_user_id, func.count())
                                   .join(PtSubscription, PtSubscription.id == PtSession.pt_subscription_id).where(
        PtSession.org_id == ctx.org_id, in_scope, PtSession.held_at >= start, PtSession.held_at < end)
        .group_by(PtSession.trainer_user_id)).all())
    sold = dict(ctx.db.execute(select(PtSubscription.trainer_user_id,
                                      func.sum(PtSubscription.price - PtSubscription.discount)).where(
        PtSubscription.org_id == ctx.org_id, in_scope, PtSubscription.created_at >= start,
        PtSubscription.created_at < end, PtSubscription.status != "cancelled")
        .group_by(PtSubscription.trainer_user_id)).all())
    collected = dict(ctx.db.execute(select(PtSubscription.trainer_user_id, func.sum(Payment.net_amount))
                                    .join(PtSubscription, PtSubscription.id == Payment.pt_subscription_id).where(
        Payment.org_id == ctx.org_id, in_scope, Payment.paid_at >= start, Payment.paid_at < end)
        .group_by(PtSubscription.trainer_user_id)).all())
    ids = set(pt_ids) | set(active) | set(sessions) | set(sold)
    names = _names(ctx.db, ids)
    rows = [{"trainer_user_id": i, "name": names.get(i, ""), "active_clients": active.get(i, 0),
             "sessions_this_month": sessions.get(i, 0), "pt_sales": sold.get(i) or Decimal(0),
             "pt_collected": collected.get(i) or Decimal(0)} for i in ids]
    return {"month": f"{m:%Y-%m}", "trainers": sorted(rows, key=lambda r: -r["sessions_this_month"])}


# ======================= Classes =======================
class ClassIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    description: str = ""
    branch_id: int | None = None
    trainer_user_id: int | None = None
    starts_at: datetime = Field(description="first class; local gym time if no timezone given")
    duration_minutes: int = Field(60, ge=10, le=300)
    capacity: int = Field(20, ge=1, le=500)
    repeat_weekly_until: date | None = Field(None, description="create the same class every week until this date")
    weekdays: list[int] | None = Field(None, description="0=Mon..6=Sun; defaults to the first class's weekday")


class ClassPatch(BaseModel):
    name: str | None = Field(None, min_length=2, max_length=120)
    description: str | None = None
    trainer_user_id: int | None = None
    starts_at: datetime | None = None
    duration_minutes: int | None = Field(None, ge=10, le=300)
    capacity: int | None = Field(None, ge=1, le=500)


def _counts(db: Session, class_ids: list[int]) -> dict:
    if not class_ids:
        return {}
    rows = db.execute(select(ClassBooking.class_id, ClassBooking.status, func.count()).where(
        ClassBooking.class_id.in_(class_ids)).group_by(ClassBooking.class_id, ClassBooking.status)).all()
    out: dict = {}
    for cid, st, n in rows:
        out.setdefault(cid, {})[st] = n
    return out


def class_out(c: GymClass, counts: dict | None = None, names: dict | None = None) -> dict:
    cnt = (counts or {}).get(c.id, {})
    booked = cnt.get("booked", 0) + cnt.get("attended", 0) + cnt.get("no_show", 0)
    return {"id": c.id, "series_id": c.series_id, "branch_id": c.branch_id, "name": c.name,
            "description": c.description, "trainer_user_id": c.trainer_user_id,
            "trainer_name": (names or {}).get(c.trainer_user_id), "starts_at": c.starts_at,
            "ends_at": c.starts_at + timedelta(minutes=c.duration_minutes), "duration_minutes": c.duration_minutes,
            "capacity": c.capacity, "booked": booked, "waitlisted": cnt.get("waitlisted", 0),
            "spots_left": max(c.capacity - booked, 0), "status": c.status}


def _local(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=_tz())


@router.post("/classes", status_code=201)
def create_classes(body: ClassIn, ctx: TenantContext = Depends(require("classes.write", "classes"))):
    branch_id = body.branch_id or ctx.branch_id or ctx.db.scalar(
        select(Branch.id).where(Branch.org_id == ctx.org_id).order_by(Branch.id).limit(1))
    ctx.owned(Branch, branch_id)
    if body.trainer_user_id:
        _trainer(ctx, body.trainer_user_id)
    first = _local(body.starts_at)
    starts = [first]
    if body.repeat_weekly_until:
        if body.repeat_weekly_until < first.date():
            raise bad_request("Repeat-until date is before the first class")
        if (body.repeat_weekly_until - first.date()).days > 366:
            raise bad_request("Repeat for at most a year")
        days = sorted(set(body.weekdays or [first.weekday()]))
        if any(d < 0 or d > 6 for d in days):
            raise bad_request("weekdays are 0 (Mon) to 6 (Sun)")
        starts, d = [], first.date()
        while d <= body.repeat_weekly_until:
            if d.weekday() in days:
                starts.append(datetime.combine(d, first.timetz()))
            d += timedelta(days=1)
    series = secrets.token_hex(8) if len(starts) > 1 else None
    made = []
    for st in starts:
        c = GymClass(org_id=ctx.org_id, branch_id=branch_id, series_id=series, name=body.name,
                     description=body.description, trainer_user_id=body.trainer_user_id, starts_at=st,
                     duration_minutes=body.duration_minutes, capacity=body.capacity)
        ctx.db.add(c)
        made.append(c)
    ctx.db.flush()
    audit(ctx.db, "classes.create", user_id=ctx.user.id, org_id=ctx.org_id, name=body.name, count=len(made))
    ctx.db.commit()
    names = _names(ctx.db, [body.trainer_user_id])
    return {"created": len(made), "series_id": series, "classes": [class_out(c, {}, names) for c in made[:60]]}


@router.get("/classes")
def list_classes(date_from: date | None = None, date_to: date | None = None, branch_id: int | None = None,
                 include_cancelled: bool = False, ctx: TenantContext = Depends(require("branches.read", "classes"))):
    date_from = date_from or date.today()
    date_to = date_to or date_from + timedelta(days=6)
    stmt = select(GymClass).where(GymClass.org_id == ctx.org_id, ctx.branch_filter(GymClass.branch_id),
                                  GymClass.starts_at >= datetime.combine(date_from, time.min, _tz()),
                                  GymClass.starts_at < datetime.combine(date_to + timedelta(days=1), time.min, _tz()))
    if branch_id:
        stmt = stmt.where(GymClass.branch_id == branch_id)
    if not include_cancelled:
        stmt = stmt.where(GymClass.status == "scheduled")
    rows = list(ctx.db.scalars(stmt.order_by(GymClass.starts_at)))
    counts, names = _counts(ctx.db, [c.id for c in rows]), _names(ctx.db, [c.trainer_user_id for c in rows])
    return [class_out(c, counts, names) for c in rows]


@router.get("/classes/{class_id}")
def class_detail(class_id: int, ctx: TenantContext = Depends(require("branches.read", "classes"))):
    c = ctx.owned(GymClass, class_id)
    rows = ctx.db.execute(select(ClassBooking, Member).join(Member, Member.id == ClassBooking.member_id)
                          .where(ClassBooking.class_id == c.id).order_by(ClassBooking.id)).all()
    return {**class_out(c, _counts(ctx.db, [c.id]), _names(ctx.db, [c.trainer_user_id])),
            "bookings": [{"id": b.id, "member_id": m.id, "member_name": m.full_name, "member_code": m.member_code,
                          "phone": m.phone, "status": b.status, "booked_at": b.created_at} for b, m in rows]}


@router.patch("/classes/{class_id}")
def edit_class(class_id: int, body: ClassPatch, apply_to_series: bool = False,
               ctx: TenantContext = Depends(require("classes.write", "classes"))):
    c = ctx.owned(GymClass, class_id)
    data = body.model_dump(exclude_unset=True)
    if data.get("trainer_user_id"):
        _trainer(ctx, data["trainer_user_id"])
    targets = [c]
    if apply_to_series and c.series_id:
        targets = list(ctx.db.scalars(select(GymClass).where(GymClass.series_id == c.series_id,
                                                              GymClass.org_id == ctx.org_id,
                                                              GymClass.starts_at >= c.starts_at)))
    for t in targets:
        for k, v in data.items():
            if k == "starts_at" and v is not None:
                v = _local(v)
                if t is not c:  # keep each repeat on its own day, move the time only
                    v = datetime.combine(t.starts_at.astimezone(_tz()).date(), v.astimezone(_tz()).timetz())
            setattr(t, k, v)
    ctx.db.commit()
    return {"updated": len(targets), **class_out(c, _counts(ctx.db, [c.id]))}


@router.post("/classes/{class_id}/cancel")
def cancel_class(class_id: int, apply_to_series: bool = False,
                 ctx: TenantContext = Depends(require("classes.write", "classes"))):
    """Cancel a class (or this and later repeats) and message everyone who booked."""
    c = ctx.owned(GymClass, class_id)
    targets = [c]
    if apply_to_series and c.series_id:
        targets = list(ctx.db.scalars(select(GymClass).where(GymClass.series_id == c.series_id,
                                                              GymClass.org_id == ctx.org_id,
                                                              GymClass.starts_at >= c.starts_at)))
    channel = _notify_channel(ctx.features)
    notified = 0
    for t in targets:
        t.status = "cancelled"
        for b, m in ctx.db.execute(select(ClassBooking, Member).join(Member, Member.id == ClassBooking.member_id)
                                   .where(ClassBooking.class_id == t.id,
                                          ClassBooking.status.in_(["booked", "waitlisted"]))):
            b.status = "cancelled"
            to = m.email if channel == "email" else m.phone
            if to and queue(ctx.db, org_id=ctx.org_id, member_id=m.id, channel=channel, recipient=to,
                            template="class_cancelled",
                            payload={"name": m.full_name.split()[0], "gym": ctx.org.name, "class_name": t.name,
                                     "when": f"{t.starts_at.astimezone(_tz()):%a %d %b, %I:%M %p}"},
                            dedupe_key=f"class_cancel:{t.id}:{m.id}"):
                notified += 1
    audit(ctx.db, "classes.cancel", user_id=ctx.user.id, org_id=ctx.org_id, entity="class", entity_id=c.id,
          count=len(targets))
    ctx.db.commit()
    return {"cancelled": len(targets), "members_notified": notified}


def _book(db: Session, c: GymClass, member: Member) -> ClassBooking:
    if c.status != "scheduled":
        raise bad_request("This class is cancelled")
    if c.starts_at <= utcnow():
        raise bad_request("This class has already started")
    sub = current_subscription(db, member.id)
    if not sub or sub.end_date < date.today() or sub.status.value != "active":
        raise HTTPException(status.HTTP_402_PAYMENT_REQUIRED,
                            {"code": "membership_expired", "message": "An active membership is needed to book."})
    if member.home_branch_id != c.branch_id and not member.all_branch_access:
        raise forbidden("Membership is not valid at this branch")
    db.execute(select(GymClass.id).where(GymClass.id == c.id).with_for_update())  # serialize seat counting
    b = db.scalar(select(ClassBooking).where(ClassBooking.class_id == c.id, ClassBooking.member_id == member.id))
    if b and b.status in ("booked", "waitlisted", "attended"):
        return b
    taken = db.scalar(select(func.count()).select_from(ClassBooking).where(
        ClassBooking.class_id == c.id, ClassBooking.status.in_(["booked", "attended", "no_show"]))) or 0
    new_status = "booked" if taken < c.capacity else "waitlisted"
    if b:
        b.status = new_status
    else:
        b = ClassBooking(org_id=c.org_id, class_id=c.id, member_id=member.id, status=new_status)
        db.add(b)
    db.flush()
    return b


def _unbook(db: Session, c: GymClass, b: ClassBooking) -> None:
    was_booked = b.status == "booked"
    b.status = "cancelled"
    if was_booked:  # first in the waitlist gets the seat
        nxt = db.scalar(select(ClassBooking).where(ClassBooking.class_id == c.id, ClassBooking.status == "waitlisted")
                        .order_by(ClassBooking.created_at, ClassBooking.id).limit(1))
        if nxt:
            nxt.status = "booked"
    db.flush()


class BookIn(BaseModel):
    member_id: int


@router.post("/classes/{class_id}/bookings", status_code=201)
def desk_book(class_id: int, body: BookIn, ctx: TenantContext = Depends(require("attendance.write", "classes"))):
    c = ctx.owned(GymClass, class_id)
    member = ctx.owned(Member, body.member_id)
    b = _book(ctx.db, c, member)
    ctx.db.commit()
    return {"id": b.id, "status": b.status}


@router.post("/classes/{class_id}/bookings/{booking_id}/cancel")
def desk_unbook(class_id: int, booking_id: int, ctx: TenantContext = Depends(require("attendance.write", "classes"))):
    c = ctx.owned(GymClass, class_id)
    b = ctx.db.get(ClassBooking, booking_id)
    if not b or b.class_id != c.id:
        raise not_found("Booking")
    _unbook(ctx.db, c, b)
    ctx.db.commit()
    return {"id": b.id, "status": b.status}


class MarkIn(BaseModel):
    status: str = Field(pattern="^(attended|no_show|booked)$")


@router.post("/classes/{class_id}/bookings/{booking_id}/mark")
def mark_booking(class_id: int, booking_id: int, body: MarkIn,
                 ctx: TenantContext = Depends(require("attendance.write", "classes"))):
    c = ctx.owned(GymClass, class_id)
    b = ctx.db.get(ClassBooking, booking_id)
    if not b or b.class_id != c.id:
        raise not_found("Booking")
    if b.status in ("cancelled", "waitlisted"):
        raise bad_request(f"Booking is {b.status}")
    b.status = body.status
    ctx.db.commit()
    return {"id": b.id, "status": b.status}


# ---------------- member app ----------------
def _member_contexts(db: Session, user: User) -> list[tuple[Member, Organization]]:
    out = []
    for m in db.scalars(select(Member).where(Member.user_id == user.id)):
        org = db.get(Organization, m.org_id)
        feats = enabled_features(db, org)
        if org_is_operational(org) and "classes" in feats and "member_app" in feats:
            out.append((m, org))
    return out


@router.get("/me/classes")
def my_classes(days: int = Query(7, ge=1, le=30), user: User = Depends(get_current_user),
               db: Session = Depends(get_db)):
    """Upcoming classes at the member's gyms (home branch, or all branches with all-branch access)."""
    out = []
    for m, org in _member_contexts(db, user):
        stmt = select(GymClass).where(GymClass.org_id == org.id, GymClass.status == "scheduled",
                                      GymClass.starts_at >= utcnow(),
                                      GymClass.starts_at < utcnow() + timedelta(days=days))
        if not m.all_branch_access:
            stmt = stmt.where(GymClass.branch_id == m.home_branch_id)
        rows = list(db.scalars(stmt.order_by(GymClass.starts_at)))
        mine = {b.class_id: b.status for b in db.scalars(select(ClassBooking).where(
            ClassBooking.member_id == m.id, ClassBooking.class_id.in_([c.id for c in rows])))} if rows else {}
        counts, names = _counts(db, [c.id for c in rows]), _names(db, [c.trainer_user_id for c in rows])
        out += [{**class_out(c, counts, names), "gym": org.name, "my_booking": mine.get(c.id)} for c in rows]
    return sorted(out, key=lambda c: c["starts_at"])


def _my_class(db: Session, user: User, class_id: int) -> tuple[GymClass, Member]:
    c = db.get(GymClass, class_id)
    if c:
        for m, org in _member_contexts(db, user):
            if org.id == c.org_id:
                return c, m
    raise not_found("Class")


@router.post("/me/classes/{class_id}/book", status_code=201)
def member_book(class_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    c, m = _my_class(db, user, class_id)
    b = _book(db, c, m)
    db.commit()
    return {"status": b.status, "message": "You're booked!" if b.status == "booked" else
            "Class is full. You're on the waitlist and will get the seat if someone cancels."}


@router.post("/me/classes/{class_id}/cancel")
def member_unbook(class_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    c, m = _my_class(db, user, class_id)
    b = db.scalar(select(ClassBooking).where(ClassBooking.class_id == c.id, ClassBooking.member_id == m.id))
    if not b or b.status not in ("booked", "waitlisted"):
        raise bad_request("You haven't booked this class")
    _unbook(db, c, b)
    db.commit()
    return {"status": b.status}


# ---------------- staff helper ----------------
@router.get("/trainers")
def list_trainers(ctx: TenantContext = Depends(require("branches.read"))):
    """Staff who can take PT clients or classes (for pickers)."""
    rows = ctx.db.scalars(select(OrgUser).where(OrgUser.org_id == ctx.org_id, OrgUser.is_active.is_(True),
                                                OrgUser.role.in_([StaffRole.trainer, StaffRole.manager,
                                                                  StaffRole.owner])))
    return [{"user_id": ou.user_id, "name": ou.user.full_name, "role": ou.role.value, "branch_id": ou.branch_id}
            for ou in rows]
