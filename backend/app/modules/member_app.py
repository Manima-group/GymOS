"""Member app pack (feature member_engage): streaks and milestones, gym crowd level, nudges, today's workout,
and renewing from the app. Staff see renewal requests from members of gyms without online payments."""
import time
from datetime import date, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import engage, gst
from app.core.insights import local_today
from app.core.audit import audit
from app.core.db import get_db, utcnow
from app.core.deps import TenantContext, get_current_user, require
from app.core.entitlements import enabled_features, org_is_operational
from app.core.errors import bad_request, not_found
from app.integrations import razorpay
from app.integrations.common import ProviderError, ProviderNotConfigured
from app.models import (
    Branch, Member, MembershipPlan, MemberSubscription, OnlinePaymentLink, Organization, RenewalRequest,
    SubscriptionStatus, User,
)
from app.modules.insights import _branch
from app.modules.members import current_subscription, sub_out

router = APIRouter(tags=["member app"])
FEATURE = "member_engage"


def _my_member(db: Session, user: User, member_id: int) -> tuple[Member, Organization, set[str]]:
    m = db.get(Member, member_id)
    if not m or m.user_id != user.id:
        raise not_found("Membership")
    org = db.get(Organization, m.org_id)
    feats = enabled_features(db, org)
    if not org_is_operational(org) or "member_app" not in feats or FEATURE not in feats:
        raise not_found("Membership")
    return m, org, feats


# ---------------- renewal pricing (no staff session: the member is buying) ----------------
def renewal_price(db: Session, org: Organization, features: set[str], member: Member,
                  plan: MembershipPlan) -> tuple[Decimal, Decimal]:
    """(total, admission fee) for this member buying this plan now, the same way the desk would price it
    without add-ons or a discount."""
    admission = Decimal(0)
    if plan.admission_fee and "membership_tools" in features:
        had = db.scalar(select(func.count()).select_from(MemberSubscription).where(
            MemberSubscription.member_id == member.id, MemberSubscription.status != SubscriptionStatus.cancelled))
        if not had:
            admission = Decimal(plan.admission_fee)
    total = Decimal(plan.price) + admission
    rate = Decimal(org.tax_percent or 0)
    if not plan.tax_inclusive and rate:
        total, admission = gst.add_tax(total, rate), gst.add_tax(admission, rate)
    return total, admission


def create_renewal(db: Session, org: Organization, features: set[str], member: Member,
                   plan: MembershipPlan) -> MemberSubscription:
    """New membership starting the day after the current one ends (or today). Called once paid online."""
    price, admission = renewal_price(db, org, features, member, plan)
    latest_end = db.scalar(select(func.max(MemberSubscription.end_date)).where(
        MemberSubscription.member_id == member.id,
        MemberSubscription.status.in_([SubscriptionStatus.active, SubscriptionStatus.frozen])))
    start = latest_end + timedelta(days=1) if latest_end and latest_end >= date.today() else date.today()
    sub = MemberSubscription(org_id=org.id, branch_id=member.home_branch_id, member_id=member.id, plan_id=plan.id,
                             start_date=start, end_date=start + timedelta(days=plan.duration_days - 1),
                             price=price, discount=Decimal(0), amount_paid=Decimal(0), admission_fee=admission,
                             addons=[], notes="Renewed in the member app",
                             visits_allowed=plan.visit_limit if "visit_plans" in features else None)
    db.add(sub)
    if plan.all_branch_access and not member.all_branch_access:
        member.all_branch_access = True
    db.flush()
    db.refresh(sub)
    return sub


def _plans(db: Session, org: Organization, feats: set[str], member: Member) -> list[dict]:
    out = []
    for p in db.scalars(select(MembershipPlan).where(MembershipPlan.org_id == org.id, MembershipPlan.is_active.is_(True))
                        .order_by(MembershipPlan.duration_days, MembershipPlan.price)):
        total, admission = renewal_price(db, org, feats, member, p)
        out.append({"id": p.id, "name": p.name, "duration_days": p.duration_days, "visit_limit": p.visit_limit,
                    "price": total, "admission_fee": admission,
                    "per_month": round(float(total) / max(p.duration_days / 30, 1)), "description": p.description})
    return out


def _can_pay_online(org: Organization, feats: set[str]) -> bool:
    return "online_payments" in feats and bool((org.integrations or {}).get("razorpay"))


# ---------------- member endpoints ----------------
@router.get("/me/boost")
def my_boost(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Everything that keeps a member coming back, one entry per gym that has the member pack switched on."""
    today, now = local_today(), utcnow()
    out = []
    for m in db.scalars(select(Member).where(Member.user_id == user.id)):
        org = db.get(Organization, m.org_id)
        feats = enabled_features(db, org)
        if not org_is_operational(org) or "member_app" not in feats or FEATURE not in feats:
            continue
        s = engage.stats(db, m, today)
        sub = current_subscription(db, m.id)
        branch = db.get(Branch, m.home_branch_id)
        open_req = db.scalar(select(RenewalRequest).where(RenewalRequest.member_id == m.id,
                                                          RenewalRequest.status == "open"))
        upcoming = db.scalar(select(MemberSubscription).where(
            MemberSubscription.member_id == m.id, MemberSubscription.start_date > today,
            MemberSubscription.status == SubscriptionStatus.active).order_by(MemberSubscription.start_date))
        out.append({
            "member_id": m.id, "org_id": org.id, "gym": org.name,
            "branch": {"id": branch.id, "name": branch.name, "code": branch.code},
            "streak": {"goal": s.goal, "this_week": s.this_week, "week_days": s.week_days, "current": s.streak,
                       "best": s.best_streak, "days_left_in_week": s.weeks_left_days},
            "totals": {"visits": s.total, "this_month": s.month, "last_visit": s.last_visit, "days_since": s.days_since},
            "milestones": s.milestones, "next_milestone": s.next_milestone,
            "crowd": engage.crowd(db, branch.id, now),
            "nudges": engage.nudges(s, sub, today),
            "workout": engage.todays_workout(db, m, today) if "workouts" in feats else None,
            "renew": {"plans": _plans(db, org, feats, m), "pay_online": _can_pay_online(org, feats),
                      "current_plan_id": sub.plan_id if sub else None,
                      "requested": {"id": open_req.id, "plan_id": open_req.plan_id, "at": open_req.created_at}
                      if open_req else None,
                      "upcoming": sub_out(upcoming)},
        })
    return out


class GoalIn(BaseModel):
    member_id: int
    weekly_goal: int = Field(ge=1, le=7)


@router.put("/me/goal")
def set_goal(body: GoalIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    m, _, _ = _my_member(db, user, body.member_id)
    m.weekly_goal = body.weekly_goal
    db.commit()
    s = engage.stats(db, m, local_today())
    return {"goal": s.goal, "current": s.streak, "best": s.best_streak, "this_week": s.this_week}


class RenewIn(BaseModel):
    member_id: int
    plan_id: int


@router.post("/me/renew", status_code=201)
def renew(body: RenewIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Online payments connected: a Razorpay link for the plan; the membership is created when it is paid.
    Otherwise the desk gets a renewal request on its to-do list."""
    m, org, feats = _my_member(db, user, body.member_id)
    plan = db.get(MembershipPlan, body.plan_id)
    if not plan or plan.org_id != org.id or not plan.is_active:
        raise not_found("Plan")
    if _can_pay_online(org, feats):
        from app.modules.online_payments import LINK_DAYS, _customer, gym_keys, link_out
        total, _ = renewal_price(db, org, feats, m, plan)
        fresh = db.scalar(select(OnlinePaymentLink).where(
            OnlinePaymentLink.member_id == m.id, OnlinePaymentLink.purpose == "renewal",
            OnlinePaymentLink.plan_id == plan.id, OnlinePaymentLink.status == "created",
            OnlinePaymentLink.amount == total, OnlinePaymentLink.created_at > utcnow() - timedelta(days=1)))
        if fresh:
            return {"mode": "pay", "link": link_out(fresh)}
        keys = gym_keys(org)
        if not keys:
            raise bad_request("Online payment isn't set up at this gym. Please renew at the desk.")
        try:
            data = razorpay.create_payment_link(
                keys, amount=total, description=f"{org.name} - {plan.name} membership",
                reference_id=f"gym{org.id}-ren{m.id}-{int(time.time())}", customer=_customer(m),
                notes={"org_id": str(org.id), "member_id": str(m.id), "plan_id": str(plan.id), "purpose": "renewal"},
                expire_by=int(time.time()) + LINK_DAYS * 86400)
        except (ProviderError, ProviderNotConfigured) as e:
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"Razorpay error: {e}") from e
        link = OnlinePaymentLink(org_id=org.id, purpose="renewal", member_id=m.id, plan_id=plan.id, amount=total,
                                 provider_link_id=data["id"], short_url=data.get("short_url", ""), created_by=user.id)
        db.add(link)
        db.flush()
        audit(db, "renewal.link", user_id=user.id, org_id=org.id, entity="payment_link", entity_id=link.id,
              amount=str(total))
        db.commit()
        return {"mode": "pay", "link": link_out(link)}
    req = db.scalar(select(RenewalRequest).where(RenewalRequest.member_id == m.id, RenewalRequest.status == "open"))
    if req:
        req.plan_id = plan.id
    else:
        req = RenewalRequest(org_id=org.id, member_id=m.id, plan_id=plan.id)
        db.add(req)
    db.commit()
    return {"mode": "request", "request": {"id": req.id, "plan_id": req.plan_id, "at": req.created_at}}


@router.delete("/me/renew/{request_id}")
def cancel_request(request_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    req = db.get(RenewalRequest, request_id)
    if not req:
        raise not_found("Request")
    _my_member(db, user, req.member_id)
    if req.status == "open":
        req.status, req.closed_at = "cancelled", utcnow()
        db.commit()
    return {"ok": True}


# ---------------- staff: renewal requests ----------------
def request_out(r: RenewalRequest, m: Member, plan: MembershipPlan) -> dict:
    return {"id": r.id, "member_id": m.id, "name": m.full_name, "phone": m.phone, "plan_id": plan.id,
            "plan_name": plan.name, "price": plan.price, "status": r.status, "created_at": r.created_at}


@router.get("/renewal-requests")
def list_requests(status_: str = Query("open", alias="status", pattern="^(open|done|cancelled)$"),
                  branch_id: int | None = None, ctx: TenantContext = Depends(require("members.read", FEATURE))):
    q = (select(RenewalRequest, Member, MembershipPlan).join(Member, Member.id == RenewalRequest.member_id)
         .join(MembershipPlan, MembershipPlan.id == RenewalRequest.plan_id)
         .where(RenewalRequest.org_id == ctx.org_id, RenewalRequest.status == status_,
                ctx.branch_filter(Member.home_branch_id)).order_by(RenewalRequest.created_at.desc()))
    b = _branch(ctx, branch_id)
    if b:
        q = q.where(Member.home_branch_id == b)
    return [request_out(r, m, p) for r, m, p in ctx.db.execute(q).all()]


class CloseIn(BaseModel):
    status: str = Field("done", pattern="^(done|cancelled)$")


@router.post("/renewal-requests/{request_id}/close")
def close_request(request_id: int, body: CloseIn, ctx: TenantContext = Depends(require("subscriptions.write", FEATURE))):
    r = ctx.owned(RenewalRequest, request_id, "Request")
    m = ctx.db.get(Member, r.member_id)
    if not ctx.can_access_branch(m.home_branch_id):
        raise not_found("Request")
    r.status, r.closed_by, r.closed_at = body.status, ctx.user.id, utcnow()
    ctx.db.commit()
    return request_out(r, m, ctx.db.get(MembershipPlan, r.plan_id))
