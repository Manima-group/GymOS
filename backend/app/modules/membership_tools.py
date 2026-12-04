"""Membership tools: plan change, transfer, extra days, add-ons, due dates, overdue list, billing rules.

Features (all opt-in, see core/catalog.py):
- membership_tools: change plan (what was paid counts), transfer to another member, extra days for one member or
  everyone, add-ons catalogue (admission fee lives on the plan).
- dues_tracking: due date for the balance, overdue/upcoming list, check-in dues rule (off / warn / block).
- visit_plans: handled in billing (plan.visit_limit) and attendance (each check-in uses a visit).
"""
from datetime import date, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.core import gst
from app.core.audit import audit
from app.core.deps import TenantContext, require
from app.core.errors import bad_request
from app.core.setup import ensure_live
from app.models import Branch, Member, MemberSubscription, MembershipPlan, PlanAddon, SubscriptionStatus
from app.modules.billing import PaymentIn, payment_out, record_payment, sale_price
from app.modules.members import current_subscription, sub_out

router = APIRouter(tags=["membership tools"])
LIVE = (SubscriptionStatus.active, SubscriptionStatus.frozen)
DUES_RULES = ("off", "warn", "block")


# ---------------- Add-ons catalogue ----------------
class AddonIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    price: Decimal = Field(ge=0, le=1_000_000)


class AddonPatch(BaseModel):
    name: str | None = Field(None, min_length=2, max_length=120)
    price: Decimal | None = Field(None, ge=0, le=1_000_000)
    is_active: bool | None = None


def addon_out(a: PlanAddon) -> dict:
    return {"id": a.id, "name": a.name, "price": a.price, "is_active": a.is_active}


@router.get("/plan-addons")
def list_addons(include_inactive: bool = False, ctx: TenantContext = Depends(require("plans.read", "membership_tools"))):
    stmt = select(PlanAddon).where(PlanAddon.org_id == ctx.org_id)
    if not include_inactive:
        stmt = stmt.where(PlanAddon.is_active.is_(True))
    return [addon_out(a) for a in ctx.db.scalars(stmt.order_by(PlanAddon.name))]


@router.post("/plan-addons", status_code=201)
def create_addon(body: AddonIn, ctx: TenantContext = Depends(require("plans.write", "membership_tools"))):
    a = PlanAddon(org_id=ctx.org_id, name=body.name.strip(), price=body.price)
    ctx.db.add(a)
    ctx.db.commit()
    return addon_out(a)


@router.patch("/plan-addons/{addon_id}")
def update_addon(addon_id: int, body: AddonPatch, ctx: TenantContext = Depends(require("plans.write", "membership_tools"))):
    a = ctx.owned(PlanAddon, addon_id, "Add-on")
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(a, k, v)
    ctx.db.commit()
    return addon_out(a)


# ---------------- Change plan ----------------
class ChangePlanIn(BaseModel):
    plan_id: int
    discount: Decimal = Field(Decimal(0), ge=0)
    addon_ids: list[int] = Field(default_factory=list, max_length=10)
    payment: PaymentIn | None = None
    balance_due_on: date | None = None


def _live_sub(ctx: TenantContext, sub_id: int) -> MemberSubscription:
    sub = ctx.owned(MemberSubscription, sub_id, "Membership")
    if sub.status not in LIVE:
        raise bad_request("Only an active or frozen membership can be changed")
    if sub.end_date < date.today():
        raise bad_request("This membership has already ended. Sell a new one instead.")
    return sub


@router.post("/subscriptions/{sub_id}/change-plan", status_code=201)
def change_plan(sub_id: int, body: ChangePlanIn,
                ctx: TenantContext = Depends(require("subscriptions.write", "membership_tools"))):
    """Upgrade (or switch) a running membership. The new plan starts on the same day as the old one, and
    everything already paid on the old one counts towards the new price. The old one is closed."""
    ensure_live(ctx.org)
    old = _live_sub(ctx, sub_id)
    member = ctx.db.get(Member, old.member_id)
    plan = ctx.owned(MembershipPlan, body.plan_id, "Plan")
    if not plan.is_active:
        raise bad_request("Plan is inactive")
    if plan.id == old.plan_id and not body.addon_ids:
        raise bad_request("The member is already on this plan")
    price, _, addons = sale_price(ctx, plan, member, body.addon_ids, waive_admission=True)
    if body.discount > price:
        raise bad_request("Discount exceeds price")
    credit = old.amount_paid + old.credit
    if credit > price - body.discount:
        raise bad_request(f"The member has already paid ₹{credit}, more than the new plan's ₹{price - body.discount}. "
                          "Refund the difference first, or pick a bigger plan.")
    end = old.start_date + timedelta(days=plan.duration_days - 1)
    if end < date.today():
        raise bad_request("With the new plan's length this membership would already be over")
    visits = None
    if plan.visit_limit and "visit_plans" in ctx.features:
        visits = plan.visit_limit
    new = MemberSubscription(
        org_id=ctx.org_id, branch_id=old.branch_id, member_id=old.member_id, plan_id=plan.id,
        start_date=old.start_date, end_date=end, price=price, discount=body.discount, credit=credit,
        amount_paid=Decimal(0), addons=addons, status=old.status, frozen_from=old.frozen_from,
        freeze_days_used=old.freeze_days_used, visits_allowed=visits,
        visits_used=old.visits_used if visits is not None else 0,
        balance_due_on=body.balance_due_on if "dues_tracking" in ctx.features else None,
        changed_from_id=old.id, change_kind="change_plan", notes=f"Changed from {old.plan.name}")
    old.status = SubscriptionStatus.cancelled
    old.notes = (old.notes + "\n" if old.notes else "") + f"Changed to {plan.name} on {date.today():%d %b %Y}"
    ctx.db.add(new)
    ctx.db.flush()
    ctx.db.refresh(new)
    payment = record_payment(ctx, member, new, body.payment) if body.payment else None
    if plan.all_branch_access and not member.all_branch_access:
        member.all_branch_access = True
    audit(ctx.db, "subscription.change_plan", user_id=ctx.user.id, org_id=ctx.org_id, entity="subscription",
          entity_id=new.id, old_id=old.id, old_plan=old.plan.name, new_plan=plan.name, credit=str(credit))
    ctx.db.commit()
    return {"subscription": sub_out(new), "payment": payment_out(payment) if payment else None}


# ---------------- Transfer ----------------
class TransferIn(BaseModel):
    to_member_id: int
    fee: Decimal = Field(Decimal(0), ge=0, le=100_000)
    payment: PaymentIn | None = None
    reason: str = Field("", max_length=300)


@router.post("/subscriptions/{sub_id}/transfer", status_code=201)
def transfer(sub_id: int, body: TransferIn,
             ctx: TenantContext = Depends(require("subscriptions.write", "membership_tools"))):
    """Give the rest of a membership to another member (e.g. moving out of town, passing it to a family
    member). The new member gets the remaining days (and visits) from today; an optional transfer fee is
    charged to them. The original membership is closed."""
    ensure_live(ctx.org)
    old = _live_sub(ctx, sub_id)
    if old.status == SubscriptionStatus.frozen:
        raise bad_request("Unfreeze the membership before transferring it")
    if body.to_member_id == old.member_id:
        raise bad_request("Pick a different member to transfer to")
    target = ctx.owned(Member, body.to_member_id, "Member")
    running = current_subscription(ctx.db, target.id)
    if running and running.end_date >= date.today() and running.status in LIVE:
        raise bad_request(f"{target.full_name} already has a running membership")
    start = max(date.today(), old.start_date)
    visits = old.visits_left
    new = MemberSubscription(
        org_id=ctx.org_id, branch_id=target.home_branch_id, member_id=target.id, plan_id=old.plan_id,
        start_date=start, end_date=old.end_date, price=body.fee, discount=Decimal(0), amount_paid=Decimal(0),
        visits_allowed=visits, changed_from_id=old.id, change_kind="transfer",
        notes=f"Transferred from {ctx.db.get(Member, old.member_id).full_name}"
              + (f": {body.reason}" if body.reason else ""))
    old.status = SubscriptionStatus.cancelled
    old.notes = (old.notes + "\n" if old.notes else "") + \
        f"Transferred to {target.full_name} on {date.today():%d %b %Y}" + (f": {body.reason}" if body.reason else "")
    ctx.db.add(new)
    ctx.db.flush()
    ctx.db.refresh(new)
    payment = record_payment(ctx, target, new, body.payment) if body.payment and body.fee > 0 else None
    audit(ctx.db, "subscription.transfer", user_id=ctx.user.id, org_id=ctx.org_id, entity="subscription",
          entity_id=new.id, old_id=old.id, from_member=old.member_id, to_member=target.id, fee=str(body.fee))
    ctx.db.commit()
    return {"subscription": sub_out(new), "payment": payment_out(payment) if payment else None}


# ---------------- Extra days ----------------
class ExtendIn(BaseModel):
    days: int = Field(ge=1, le=365)
    reason: str = Field(min_length=3, max_length=300)


class ExtendAllIn(ExtendIn):
    branch_id: int | None = None


def _extend(sub: MemberSubscription, days: int) -> None:
    sub.end_date += timedelta(days=days)
    if sub.status == SubscriptionStatus.expired and sub.end_date >= date.today():
        sub.status = SubscriptionStatus.active


@router.post("/subscriptions/{sub_id}/extend")
def extend(sub_id: int, body: ExtendIn, ctx: TenantContext = Depends(require("subscriptions.write", "membership_tools"))):
    """Gift days to one member (e.g. a complaint, a referral reward, an injury)."""
    sub = ctx.owned(MemberSubscription, sub_id, "Membership")
    if sub.status == SubscriptionStatus.cancelled:
        raise bad_request("This membership was cancelled")
    _extend(sub, body.days)
    sub.notes = (sub.notes + "\n" if sub.notes else "") + f"+{body.days} days on {date.today():%d %b %Y}: {body.reason}"
    audit(ctx.db, "subscription.extend", user_id=ctx.user.id, org_id=ctx.org_id, entity="subscription",
          entity_id=sub.id, days=body.days, reason=body.reason)
    ctx.db.commit()
    return sub_out(sub)


@router.post("/subscriptions/extend-all")
def extend_all(body: ExtendAllIn, ctx: TenantContext = Depends(require("plans.write", "membership_tools"))):
    """Add days to every running membership, e.g. when the gym was closed for renovation or a festival."""
    conds = [MemberSubscription.org_id == ctx.org_id, MemberSubscription.status.in_(LIVE),
             MemberSubscription.end_date >= date.today(), ctx.branch_filter(MemberSubscription.branch_id)]
    if body.branch_id:
        ctx.owned(Branch, body.branch_id)
        conds.append(MemberSubscription.branch_id == body.branch_id)
    subs = list(ctx.db.scalars(select(MemberSubscription).where(*conds)))
    note = f"+{body.days} days on {date.today():%d %b %Y} (all members): {body.reason}"
    for s in subs:
        _extend(s, body.days)
        s.notes = (s.notes + "\n" if s.notes else "") + note
    audit(ctx.db, "subscription.extend_all", user_id=ctx.user.id, org_id=ctx.org_id, entity="organization",
          entity_id=ctx.org_id, days=body.days, reason=body.reason, count=len(subs), branch_id=body.branch_id)
    ctx.db.commit()
    return {"extended": len(subs), "days": body.days}


# ---------------- Dues: due dates and overdue list ----------------
class DueDateIn(BaseModel):
    balance_due_on: date


@router.put("/subscriptions/{sub_id}/due-date")
def set_due_date(sub_id: int, body: DueDateIn,
                 ctx: TenantContext = Depends(require("payments.write", "dues_tracking"))):
    sub = ctx.owned(MemberSubscription, sub_id, "Membership")
    if sub.amount_due <= 0:
        raise bad_request("Nothing is due on this membership")
    old = sub.balance_due_on
    sub.balance_due_on = body.balance_due_on
    audit(ctx.db, "subscription.due_date", user_id=ctx.user.id, org_id=ctx.org_id, entity="subscription",
          entity_id=sub.id, old=str(old) if old else None, new=str(body.balance_due_on))
    ctx.db.commit()
    return sub_out(sub)


@router.get("/dues")
def list_dues(kind: str = Query("all", pattern="^(all|overdue|upcoming)$"), branch_id: int | None = None,
              ctx: TenantContext = Depends(require("payments.read", "dues_tracking"))):
    """Every membership with money still to collect, oldest due date first."""
    today = date.today()
    conds = [MemberSubscription.org_id == ctx.org_id, MemberSubscription.status != SubscriptionStatus.cancelled,
             MemberSubscription.amount_due > 0, ctx.branch_filter(MemberSubscription.branch_id)]
    if branch_id:
        conds.append(MemberSubscription.branch_id == branch_id)
    rows = ctx.db.execute(select(MemberSubscription, Member).join(Member, Member.id == MemberSubscription.member_id)
                          .where(*conds)).all()
    items = []
    for s, m in rows:
        late = (today - s.due_date).days
        if kind == "overdue" and late <= 0:
            continue
        if kind == "upcoming" and late > 0:
            continue
        items.append({"subscription": sub_out(s), "member": {"id": m.id, "name": m.full_name, "phone": m.phone,
                                                             "code": m.member_code},
                      "due_date": s.due_date, "days_overdue": max(late, 0), "amount_due": s.amount_due})
    items.sort(key=lambda x: x["due_date"])
    overdue = [x for x in items if x["days_overdue"] > 0]
    return {"total_due": sum((x["amount_due"] for x in items), Decimal(0)),
            "overdue_amount": sum((x["amount_due"] for x in overdue), Decimal(0)),
            "overdue_count": len(overdue), "count": len(items), "items": items}


# ---------------- Billing rules (settings) ----------------
class BillingSettingsIn(BaseModel):
    dues_rule: str = Field("off", pattern="^(off|warn|block)$")
    dues_grace_days: int = Field(0, ge=0, le=60)
    state_code: str | None = Field(None, pattern="^[0-9]{2}$")


def billing_settings(org) -> dict:
    s = org.billing_settings or {}
    return {"dues_rule": s.get("dues_rule", "off"), "dues_grace_days": int(s.get("dues_grace_days", 0)),
            "state_code": gst.gym_state(org), "state_from_gstin": bool(gst.state_of_gstin(org.gstin)),
            "states": gst.STATES}


@router.get("/settings/billing")
def get_billing_settings(ctx: TenantContext = Depends(require("branches.read"))):
    return billing_settings(ctx.org)


@router.put("/settings/billing")
def put_billing_settings(body: BillingSettingsIn, ctx: TenantContext = Depends(require("settings.write"))):
    if body.state_code and body.state_code not in gst.STATES:
        raise bad_request("Unknown GST state code")
    data = dict(ctx.org.billing_settings or {})
    if "dues_tracking" in ctx.features:
        data["dues_rule"], data["dues_grace_days"] = body.dues_rule, body.dues_grace_days
    if body.state_code:
        data["state_code"] = body.state_code
    ctx.org.billing_settings = data
    audit(ctx.db, "org.billing_settings", user_id=ctx.user.id, org_id=ctx.org_id, entity="organization",
          entity_id=ctx.org_id, **{k: data.get(k) for k in ("dues_rule", "dues_grace_days", "state_code")})
    ctx.db.commit()
    return billing_settings(ctx.org)


def dues_block(org, features: set[str], sub: MemberSubscription | None) -> tuple[str, Decimal, date] | None:
    """('warn' | 'block', amount, due date) when this membership has an overdue balance under the gym's
    dues rule, else None. Used by QR and desk check-in."""
    if sub is None or "dues_tracking" not in features:
        return None
    s = org.billing_settings or {}
    rule = s.get("dues_rule", "off")
    if rule not in ("warn", "block") or sub.amount_due <= 0:
        return None
    if sub.due_date + timedelta(days=int(s.get("dues_grace_days", 0))) >= date.today():
        return None
    return rule, sub.amount_due, sub.due_date
