"""Check-in review: refused and suspicious QR check-ins for owners and managers, plus the Excel export.

Owners see every branch and full phone numbers. Managers see only their own branch when they are assigned
to one, and phone numbers masked to the last 4 digits. Trainers, front desk and accountants have no access.
"""
from datetime import date, datetime, time, timedelta

from fastapi import APIRouter, Depends, Query
from sqlalchemy import and_, cast, func, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import aliased

from app.core import checkin
from app.core.audit import audit
from app.core.codes import member_display_id
from app.core.deps import TenantContext, require
from app.core.errors import bad_request
from app.models import Branch, CheckinAttempt, Member, StaffRole, User
from app.modules.finance import _xlsx

router = APIRouter(tags=["check-in review"])
MAX_DAYS = 92
STATUS_PATTERN = "^(all|refused|suspicious)$"
REASON_PATTERN = "^(" + "|".join(checkin.REASONS + checkin.FLAGS) + ")$"
SUSPICIOUS = and_(CheckinAttempt.status == "accepted", func.json_array_length(CheckinAttempt.flags) > 0)
REFUSED = and_(CheckinAttempt.status == "refused", CheckinAttempt.reason != "duplicate")


def _window(date_from: date | None, date_to: date | None) -> tuple[date, date, datetime, datetime]:
    today = datetime.now(checkin.tz()).date()
    date_to = date_to or today
    date_from = date_from or date_to - timedelta(days=6)
    if date_from > date_to:
        raise bad_request("The start date is after the end date")
    if (date_to - date_from).days >= MAX_DAYS:
        raise bad_request(f"Pick at most {MAX_DAYS} days")
    start = datetime.combine(date_from, time.min, tzinfo=checkin.tz())
    end = datetime.combine(date_to + timedelta(days=1), time.min, tzinfo=checkin.tz())
    return date_from, date_to, start, end


def _scope(ctx: TenantContext, branch_id: int | None, start: datetime, end: datetime) -> list:
    conds = [CheckinAttempt.org_id == ctx.org_id, ctx.branch_filter(CheckinAttempt.branch_id),
             CheckinAttempt.created_at >= start, CheckinAttempt.created_at < end]
    if branch_id:
        ctx.owned(Branch, branch_id)  # 404 for another gym's branch, or another branch for branch staff
        conds.append(CheckinAttempt.branch_id == branch_id)
    return conds


def _filters(status: str, reason: str | None) -> list:
    conds = []
    if status == "refused":
        conds.append(CheckinAttempt.status == "refused")
    elif status == "suspicious":
        conds.append(SUSPICIOUS)
    if reason in checkin.FLAGS:
        conds.append(cast(CheckinAttempt.flags, JSONB).contains([reason]))
    elif reason:
        conds.append(CheckinAttempt.reason == reason)
    return conds


def _top(ctx: TenantContext, conds: list, which, mask: bool) -> list[dict]:
    rows = ctx.db.execute(
        select(Member.id, Member.full_name, Member.phone, Member.member_code, func.count().label("n"))
        .join(CheckinAttempt, CheckinAttempt.member_id == Member.id)
        .where(*conds, which).group_by(Member.id).order_by(func.count().desc(), Member.id).limit(5)).all()
    return [{"member_id": i, "name": n, "phone": checkin.mask_phone(p) if mask else p,
             "member_id_display": member_display_id(ctx.org.gym_code, code), "count": c} for i, n, p, code, c in rows]


def _summary(ctx: TenantContext, conds: list, mask: bool) -> dict:
    db = ctx.db
    by_status = dict(db.execute(select(CheckinAttempt.status, func.count()).where(*conds, CheckinAttempt.reason.is_distinct_from("duplicate"))
                                .group_by(CheckinAttempt.status)).all())
    by_reason = db.execute(select(CheckinAttempt.reason, func.count()).where(*conds, REFUSED)
                           .group_by(CheckinAttempt.reason).order_by(func.count().desc())).all()
    duplicates = db.scalar(select(func.count()).select_from(CheckinAttempt).where(
        *conds, CheckinAttempt.reason == "duplicate")) or 0
    suspicious = db.scalar(select(func.count()).select_from(CheckinAttempt).where(*conds, SUSPICIOUS)) or 0
    flag_counts = {f: db.scalar(select(func.count()).select_from(CheckinAttempt).where(
        *conds, SUSPICIOUS, cast(CheckinAttempt.flags, JSONB).contains([f]))) or 0 for f in checkin.FLAGS}
    return {
        "accepted": by_status.get("accepted", 0), "refused": by_status.get("refused", 0),
        "repeat_scans": duplicates, "suspicious": suspicious,
        "refused_by_reason": [{"reason": r, "count": c} for r, c in by_reason],
        "suspicious_by_flag": [{"flag": f, "count": c} for f, c in flag_counts.items() if c],
        "top_refused_members": _top(ctx, conds, REFUSED, mask),
        "top_suspicious_members": _top(ctx, conds, SUSPICIOUS, mask),
    }


def _items(ctx: TenantContext, conds: list, limit: int, offset: int, mask: bool) -> tuple[int, list[dict]]:
    staff = aliased(User)
    total = ctx.db.scalar(select(func.count()).select_from(CheckinAttempt).where(*conds)) or 0
    rows = ctx.db.execute(
        select(CheckinAttempt, Member.full_name, Member.phone, Member.member_code, Branch.name, staff.full_name)
        .outerjoin(Member, Member.id == CheckinAttempt.member_id)
        .join(Branch, Branch.id == CheckinAttempt.branch_id)
        .outerjoin(staff, and_(staff.id == CheckinAttempt.user_id, CheckinAttempt.source == "manual"))
        .where(*conds).order_by(CheckinAttempt.created_at.desc(), CheckinAttempt.id.desc())
        .limit(limit).offset(offset)).all()
    tz = checkin.tz()
    out = []
    for a, name, phone, code, branch, staff_name in rows:
        out.append({
            "id": a.id, "at": a.created_at, "at_local": a.created_at.astimezone(tz).strftime("%d %b %Y, %I:%M %p"),
            "member_id": a.member_id, "member_name": name or "Not a member",
            "member_id_display": member_display_id(ctx.org.gym_code, code) if code else None,
            "phone": (checkin.mask_phone(phone) if mask else phone) if phone else None,
            "branch_id": a.branch_id, "branch_name": branch, "source": a.source, "status": a.status,
            "reason": a.reason, "flags": a.flags or [], "distance_m": a.distance_m, "accuracy_m": a.accuracy_m,
            "staff_name": staff_name,
        })
    return total, out


@router.get("/checkins/review")
def review(date_from: date | None = None, date_to: date | None = None, branch_id: int | None = None,
           status: str = Query("all", pattern=STATUS_PATTERN), reason: str | None = Query(None, pattern=REASON_PATTERN),
           limit: int = Query(200, ge=1, le=1000), offset: int = Query(0, ge=0),
           ctx: TenantContext = Depends(require("checkins.review"))):
    date_from, date_to, start, end = _window(date_from, date_to)
    mask = ctx.role != StaffRole.owner
    conds = _scope(ctx, branch_id, start, end)
    total, items = _items(ctx, conds + _filters(status, reason), limit, offset, mask)
    return {"date_from": date_from, "date_to": date_to, "branch_id": branch_id or ctx.branch_id,
            "phones_masked": mask, "summary": _summary(ctx, conds, mask), "total": total, "items": items}


@router.get("/exports/checkin-review.xlsx")
def export_review(date_from: date | None = None, date_to: date | None = None, branch_id: int | None = None,
                  status: str = Query("all", pattern=STATUS_PATTERN),
                  reason: str | None = Query(None, pattern=REASON_PATTERN),
                  ctx: TenantContext = Depends(require("checkins.review", "data_export"))):
    date_from, date_to, start, end = _window(date_from, date_to)
    mask = ctx.role != StaffRole.owner
    conds = _scope(ctx, branch_id, start, end) + _filters(status, reason)
    _, items = _items(ctx, conds, 50_000, 0, mask)
    rows = [[i["at_local"], i["member_id_display"] or "", i["member_name"], i["phone"] or "", i["branch_name"],
             i["source"], i["status"], i["reason"] or "", ", ".join(i["flags"]), i["distance_m"], i["accuracy_m"],
             i["staff_name"] or ""] for i in items]
    audit(ctx.db, "export.checkin_review", user_id=ctx.user.id, org_id=ctx.org_id, rows=len(rows))
    ctx.db.commit()
    return _xlsx("Checkins", ["Time (IST)", "Member ID", "Member", "Phone", "Branch", "Source", "Status", "Reason",
                              "Flags", "Distance (m)", "Accuracy (m)", "Desk staff"], rows)
