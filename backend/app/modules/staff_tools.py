"""Staff and data tools (all opt-in):
- staff_permissions: switch individual permissions on or off for one staff member.
- staff_scorecard: what each staff member did over a period.
- activity_log: who did what in the gym, newest first (owner only)."""
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.core.audit import audit
from app.core.deps import TenantContext, require
from app.core.errors import bad_request, forbidden, not_found
from app.core.permissions import GRANTABLE, GRANTABLE_KEYS, ROLE_PERMISSIONS, role_permissions
from app.models import Attendance, AuditLog, OrgUser, Payment, StaffRole, TodoDone, User

router = APIRouter(tags=["staff tools"])


# ---------------- custom permissions ----------------
@router.get("/staff/permissions")
def permission_catalog(ctx: TenantContext = Depends(require("staff.read", "staff_permissions"))):
    """Every permission an owner can switch per person, grouped, with each role's default."""
    roles = {r.value: sorted(p for p in ROLE_PERMISSIONS[r] if p in GRANTABLE_KEYS)
             for r in StaffRole if r != StaffRole.owner}
    return {"permissions": [{"group": g, "key": k, "label": label} for g, k, label in GRANTABLE], "roles": roles}


class PermsIn(BaseModel):
    grants: list[str] = Field(default_factory=list, max_length=40)
    revokes: list[str] = Field(default_factory=list, max_length=40)


@router.put("/staff/{staff_id}/permissions")
def set_permissions(staff_id: int, body: PermsIn, ctx: TenantContext = Depends(require("staff.write", "staff_permissions"))):
    ou = ctx.db.get(OrgUser, staff_id)
    if not ou or ou.org_id != ctx.org_id:
        raise not_found("Staff")
    if ou.role == StaffRole.owner:
        raise forbidden("Owners always have every permission")
    unknown = (set(body.grants) | set(body.revokes)) - GRANTABLE_KEYS
    if unknown:
        raise bad_request(f"Unknown permission: {', '.join(sorted(unknown))}")
    base = role_permissions(ou.role)
    grants = sorted(set(body.grants) - base)  # only what the role doesn't already have
    revokes = sorted(set(body.revokes) & base)  # only what the role has
    ou.perm_grants, ou.perm_revokes = grants or None, revokes or None
    audit(ctx.db, "staff.permissions", user_id=ctx.user.id, org_id=ctx.org_id, entity="org_user", entity_id=ou.id,
          name=ou.user.full_name, grants=grants, revokes=revokes)
    ctx.db.commit()
    return {"id": ou.id, "role": ou.role.value, "grants": grants, "revokes": revokes,
            "effective": sorted((base - set(revokes)) | set(grants))}


# ---------------- scorecard ----------------
@router.get("/staff/scorecard")
def scorecard(days: int = Query(30, ge=1, le=365), ctx: TenantContext = Depends(require("reports.read", "staff_scorecard"))):
    since = datetime.now(timezone.utc) - timedelta(days=days)
    staff = list(ctx.db.scalars(select(OrgUser).where(OrgUser.org_id == ctx.org_id, ctx.branch_filter(OrgUser.branch_id))))
    ids = [s.user_id for s in staff]
    card: dict[int, dict] = defaultdict(lambda: {
        "payments": 0, "collected": 0.0, "members_added": 0, "memberships_sold": 0, "renewals": 0,
        "desk_checkins": 0, "leads_added": 0, "leads_contacted": 0, "leads_converted": 0, "voids": 0, "refunds": 0,
        "todo_done": 0, "days_present": 0})
    for uid, n, amt in ctx.db.execute(
            select(Payment.recorded_by, func.count(), func.coalesce(func.sum(Payment.amount - Payment.refunded_amount), 0))
            .where(Payment.org_id == ctx.org_id, Payment.recorded_by.in_(ids), Payment.status != "void",
                   Payment.paid_at >= since).group_by(Payment.recorded_by)):
        card[uid]["payments"], card[uid]["collected"] = n, float(amt)
    for uid, n in ctx.db.execute(
            select(Attendance.recorded_by, func.count()).where(
                Attendance.org_id == ctx.org_id, Attendance.recorded_by.in_(ids), Attendance.member_id.is_not(None),
                Attendance.check_in_at >= since).group_by(Attendance.recorded_by)):
        card[uid]["desk_checkins"] = n
    for uid, n in ctx.db.execute(
            select(Attendance.staff_user_id, func.count(func.distinct(func.date(Attendance.check_in_at)))).where(
                Attendance.org_id == ctx.org_id, Attendance.staff_user_id.in_(ids),
                Attendance.check_in_at >= since).group_by(Attendance.staff_user_id)):
        card[uid]["days_present"] = n
    for uid, n in ctx.db.execute(
            select(TodoDone.user_id, func.count()).where(
                TodoDone.org_id == ctx.org_id, TodoDone.user_id.in_(ids), TodoDone.created_at >= since)
            .group_by(TodoDone.user_id)):
        card[uid]["todo_done"] = n
    for a in ctx.db.scalars(select(AuditLog).where(
            AuditLog.org_id == ctx.org_id, AuditLog.user_id.in_(ids), AuditLog.created_at >= since,
            AuditLog.action.in_(["member.create", "subscription.create", "lead.create", "lead.contact", "lead.status",
                                 "payment.void", "payment.refund"]))):
        c = card[a.user_id]
        d = a.data or {}
        if a.action == "member.create":
            c["members_added"] += 1
        elif a.action == "subscription.create":
            c["memberships_sold"] += 1
            c["renewals"] += 1 if d.get("renewal") else 0
        elif a.action == "lead.create":
            c["leads_added"] += 1
        elif a.action == "lead.contact":
            c["leads_contacted"] += 1
        elif a.action == "lead.status" and d.get("after") == "converted":
            c["leads_converted"] += 1
        elif a.action == "payment.void":
            c["voids"] += 1
        elif a.action == "payment.refund":
            c["refunds"] += 1
    rows = []
    for s in staff:
        c = card[s.user_id]
        rows.append({"staff_id": s.id, "user_id": s.user_id, "name": s.user.full_name, "role": s.role.value,
                     "branch_id": s.branch_id, "is_active": s.is_active, **c})
    rows.sort(key=lambda r: (-r["collected"], -r["memberships_sold"], r["name"]))
    return {"days": days, "since": since, "staff": rows,
            "totals": {k: sum(r[k] for r in rows) for k in ("payments", "collected", "members_added",
                                                            "memberships_sold", "desk_checkins", "leads_converted")}}


# ---------------- activity log ----------------
HIDDEN = {"support.access"}  # page views by Manima support are noise here; support.write stays visible


@router.get("/activity")
def activity(user_id: int | None = None, area: str | None = Query(None, pattern="^[a-z_]{2,30}$"),
             before_id: int | None = None, limit: int = Query(50, ge=1, le=200),
             ctx: TenantContext = Depends(require("activity.read", "activity_log"))):
    """Who did what, newest first. `area` filters by the first part of the action (member, payment, staff...)."""
    q = select(AuditLog, User.full_name).outerjoin(User, User.id == AuditLog.user_id).where(
        AuditLog.org_id == ctx.org_id, AuditLog.action.not_in(HIDDEN))
    if user_id:
        q = q.where(AuditLog.user_id == user_id)
    if area:
        q = q.where(AuditLog.action.like(f"{area}.%"))
    if before_id:
        q = q.where(AuditLog.id < before_id)
    rows = ctx.db.execute(q.order_by(AuditLog.id.desc()).limit(limit)).all()
    items = [{"id": a.id, "at": a.created_at, "user_id": a.user_id, "who": who or "System", "action": a.action,
              "entity": a.entity, "entity_id": a.entity_id, "data": a.data or {}} for a, who in rows]
    return {"items": items, "next_before_id": items[-1]["id"] if len(items) == limit else None}
