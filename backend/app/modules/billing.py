"""Gym membership plans, member subscriptions (renew/freeze), payments + invoices/receipts."""
import html
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import brand
from app.core import gst
from app.core.codes import member_display_id
from app.core.audit import audit
from app.core.db import utcnow
from app.core.deps import TenantContext, require
from app.core.errors import bad_request
from app.core.sequences import next_seq
from app.core.setup import ensure_live
from app.models import (
    Branch, Member, MemberSubscription, MembershipPlan, Organization, Payment, PaymentMethod, PlanAddon,
    PtSubscription, SubscriptionStatus,
)
from app.modules.members import sub_out
from app.modules.notify import queue

router = APIRouter(tags=["memberships & payments"])
TWO = Decimal("0.01")


# ---------------- Gym's membership plans ----------------
class PlanIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    duration_days: int = Field(ge=1, le=1830)
    price: Decimal = Field(ge=0)
    all_branch_access: bool = False
    max_freeze_days: int = Field(0, ge=0, le=365)
    description: str = ""
    admission_fee: Decimal = Field(Decimal(0), ge=0)
    visit_limit: int | None = Field(None, ge=1, le=1000)
    tax_inclusive: bool = True


class PlanPatch(BaseModel):
    name: str | None = None
    duration_days: int | None = Field(None, ge=1, le=1830)
    price: Decimal | None = Field(None, ge=0)
    all_branch_access: bool | None = None
    max_freeze_days: int | None = Field(None, ge=0, le=365)
    description: str | None = None
    is_active: bool | None = None
    admission_fee: Decimal | None = Field(None, ge=0)
    visit_limit: int | None = Field(None, ge=1, le=1000)
    tax_inclusive: bool | None = None


def plan_out(p: MembershipPlan) -> dict:
    return {"id": p.id, "name": p.name, "duration_days": p.duration_days, "price": p.price,
            "all_branch_access": p.all_branch_access, "max_freeze_days": p.max_freeze_days,
            "description": p.description, "is_active": p.is_active, "admission_fee": p.admission_fee,
            "visit_limit": p.visit_limit, "tax_inclusive": p.tax_inclusive}


def _check_plan_features(ctx: TenantContext, data: dict) -> None:
    if data.get("visit_limit") and "visit_plans" not in ctx.features:
        raise bad_request("Visit-based plans aren't switched on for your gym")
    if data.get("admission_fee") and "membership_tools" not in ctx.features:
        raise bad_request("Admission fees aren't switched on for your gym")


@router.get("/membership-plans")
def list_plans(include_inactive: bool = False, ctx: TenantContext = Depends(require("plans.read", "memberships"))):
    stmt = select(MembershipPlan).where(MembershipPlan.org_id == ctx.org_id)
    if not include_inactive:
        stmt = stmt.where(MembershipPlan.is_active.is_(True))
    return [plan_out(p) for p in ctx.db.scalars(stmt.order_by(MembershipPlan.duration_days))]


@router.post("/membership-plans", status_code=201)
def create_plan(body: PlanIn, ctx: TenantContext = Depends(require("plans.write", "memberships"))):
    _check_plan_features(ctx, body.model_dump())
    p = MembershipPlan(org_id=ctx.org_id, **body.model_dump())
    ctx.db.add(p)
    ctx.db.commit()
    return plan_out(p)


@router.patch("/membership-plans/{plan_id}")
def update_plan(plan_id: int, body: PlanPatch, ctx: TenantContext = Depends(require("plans.write", "memberships"))):
    p = ctx.owned(MembershipPlan, plan_id)
    _check_plan_features(ctx, body.model_dump(exclude_unset=True))
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(p, k, v)
    ctx.db.commit()
    return plan_out(p)


# ---------------- Payments core ----------------
class PaymentIn(BaseModel):
    amount: Decimal = Field(gt=0)
    method: PaymentMethod = PaymentMethod.cash
    reference: str | None = Field(None, max_length=120)
    notes: str = ""
    next_due_on: date | None = None  # part payment: when the rest is due (dues_tracking)


def _notify_channel(features: set[str]) -> str:
    for ch, feat in (("whatsapp", "reminders_whatsapp"), ("sms", "reminders_sms")):
        if feat in features:
            return ch
    return "email"


def record_payment(ctx: TenantContext, member: Member, sub: MemberSubscription | None, body: PaymentIn) -> Payment:
    return post_payment(ctx.db, ctx.org, ctx.features, ctx.user.id, member, sub, body)


def post_payment(db: Session, org: Organization, features: set[str], user_id: int | None, member: Member,
                 sub: MemberSubscription | None, body: PaymentIn, *, allow_overpay: bool = False,
                 notify: bool = True, pt_sub=None) -> Payment:
    """Record a member payment: invoice number, GST split, membership paid amount, receipt message, audit.
    Used by the desk (record_payment) and by online payment webhooks (no logged-in user)."""
    target = sub if sub is not None else pt_sub
    if target is not None and body.amount > target.amount_due and not allow_overpay:
        raise bad_request(f"Amount exceeds due ({target.amount_due})")
    seq = next_seq(db, org.id, "invoice_seq")
    invoice_no = f"{org.slug[:6].upper()}-{date.today():%y%m}-{seq:05d}"
    rate = Decimal(org.tax_percent or 0)
    tax = (body.amount * rate / (100 + rate)).quantize(TWO, ROUND_HALF_UP) if rate else Decimal(0)
    p = Payment(org_id=org.id, branch_id=target.branch_id if target else member.home_branch_id, member_id=member.id,
                subscription_id=sub.id if sub else None, pt_subscription_id=pt_sub.id if pt_sub else None,
                invoice_no=invoice_no, amount=body.amount, tax_amount=tax, igst=gst.is_interstate(org, member),
                method=body.method, reference=body.reference, notes=body.notes, recorded_by=user_id)
    db.add(p)
    if target is not None:
        target.amount_paid += body.amount
    if sub is not None and body.next_due_on and sub.amount_due > 0:
        sub.balance_due_on = body.next_due_on
    db.flush()
    channel = _notify_channel(features)
    recipient = member.email if channel == "email" else member.phone
    if recipient and notify:
        queue(db, org_id=org.id, member_id=member.id, channel=channel, recipient=recipient,
              template="payment_receipt", payload={"amount": str(body.amount), "invoice_no": invoice_no, "gym": org.name},
              dedupe_key=f"receipt:{p.id}")
    audit(db, "payment.create", user_id=user_id, org_id=org.id, entity="payment", entity_id=p.id,
          amount=str(body.amount), method=body.method.value)
    return p


def payment_out(p: Payment) -> dict:
    return {"id": p.id, "invoice_no": p.invoice_no, "member_id": p.member_id, "subscription_id": p.subscription_id,
            "branch_id": p.branch_id, "amount": p.amount, "tax_amount": p.tax_amount, **gst.split(p.tax_amount, p.igst),
            "method": p.method.value,
            "reference": p.reference, "paid_at": p.paid_at, "recorded_by": p.recorded_by, "status": p.status,
            "refunded_amount": p.refunded_amount, "net_amount": p.net_amount, "void_reason": p.void_reason,
            "voided_at": p.voided_at, "pt_subscription_id": p.pt_subscription_id}


# ---------------- Subscriptions ----------------
class SubscribeIn(BaseModel):
    plan_id: int
    start_date: date | None = None
    discount: Decimal = Field(Decimal(0), ge=0)
    payment: PaymentIn | None = None
    addon_ids: list[int] = Field(default_factory=list, max_length=10)
    waive_admission: bool = False
    balance_due_on: date | None = None
    notes: str = Field("", max_length=500)
    coupon_code: str | None = Field(None, max_length=30)  # feature coupons: added on top of `discount`


def sale_price(ctx: TenantContext, plan: MembershipPlan, member: Member, addon_ids: list[int],
               waive_admission: bool) -> tuple[Decimal, Decimal, list[dict]]:
    """(total price, admission fee, add-on lines) for selling this plan to this member now.
    Admission fee applies to a member's first membership only. Tax-exclusive plans get GST added."""
    admission = Decimal(0)
    if plan.admission_fee and not waive_admission and "membership_tools" in ctx.features:
        had = ctx.db.scalar(select(func.count()).select_from(MemberSubscription).where(
            MemberSubscription.member_id == member.id, MemberSubscription.status != SubscriptionStatus.cancelled))
        if not had:
            admission = Decimal(plan.admission_fee)
    addons: list[dict] = []
    if addon_ids:
        if "membership_tools" not in ctx.features:
            raise bad_request("Add-ons aren't switched on for your gym")
        for aid in dict.fromkeys(addon_ids):
            a = ctx.owned(PlanAddon, aid, "Add-on")
            if not a.is_active:
                raise bad_request(f"{a.name} is no longer sold")
            addons.append({"id": a.id, "name": a.name, "price": str(a.price)})
    base = Decimal(plan.price) + admission + sum((Decimal(a["price"]) for a in addons), Decimal(0))
    rate = Decimal(ctx.org.tax_percent or 0)
    if not plan.tax_inclusive and rate:
        base, admission = gst.add_tax(base, rate), gst.add_tax(admission, rate)
        addons = [{**a, "price": str(gst.add_tax(Decimal(a["price"]), rate))} for a in addons]
    return base, admission, addons


@router.post("/members/{member_id}/subscriptions", status_code=201)
def subscribe(member_id: int, body: SubscribeIn,
              ctx: TenantContext = Depends(require("subscriptions.write", "memberships"))):
    """New membership or renewal. Renewals start the day after the current one ends."""
    ensure_live(ctx.org)
    member = ctx.owned(Member, member_id)
    plan = ctx.owned(MembershipPlan, body.plan_id)
    if not plan.is_active:
        raise bad_request("Plan is inactive")
    price, admission, addons = sale_price(ctx, plan, member, body.addon_ids, body.waive_admission)
    coupon, coupon_off = None, Decimal(0)
    if body.coupon_code:
        if "coupons" not in ctx.features:
            raise bad_request("Coupons aren't switched on for your gym")
        from app.core import growth
        try:
            coupon, coupon_off = growth.coupon_discount(ctx.db, ctx.org_id, body.coupon_code, plan.id, member.id,
                                                        price - body.discount)
        except growth.CouponError as e:
            raise bad_request(str(e)) from e
    if body.discount > price:
        raise bad_request("Discount exceeds price")
    latest_end = ctx.db.scalar(select(func.max(MemberSubscription.end_date)).where(
        MemberSubscription.member_id == member.id,
        MemberSubscription.status.in_([SubscriptionStatus.active, SubscriptionStatus.frozen])))
    start = body.start_date or (latest_end + timedelta(days=1) if latest_end and latest_end >= date.today()
                                else date.today())
    sub = MemberSubscription(org_id=ctx.org_id, branch_id=member.home_branch_id, member_id=member.id, plan_id=plan.id,
                             start_date=start, end_date=start + timedelta(days=plan.duration_days - 1),
                             price=price, discount=body.discount + coupon_off, amount_paid=Decimal(0),
                             admission_fee=admission, addons=addons,
                             notes=(f"{body.notes} · " if body.notes else "") + f"Coupon {coupon.code}" if coupon
                             else body.notes,
                             visits_allowed=plan.visit_limit if "visit_plans" in ctx.features else None,
                             balance_due_on=body.balance_due_on if "dues_tracking" in ctx.features else None)
    ctx.db.add(sub)
    ctx.db.flush()
    ctx.db.refresh(sub)
    if coupon:
        from app.core import growth
        try:
            growth.redeem(ctx.db, coupon, member.id, sub.id, coupon_off, ctx.user.id)
        except growth.CouponError as e:
            raise bad_request(str(e)) from e
    payment = record_payment(ctx, member, sub, body.payment) if body.payment else None
    audit(ctx.db, "subscription.create", user_id=ctx.user.id, org_id=ctx.org_id, entity="subscription",
          entity_id=sub.id, name=member.full_name, plan=plan.name, price=str(price),
          renewal=bool(latest_end), coupon=coupon.code if coupon else None)
    if plan.all_branch_access and not member.all_branch_access:
        member.all_branch_access = True
    ctx.db.commit()
    return {"subscription": sub_out(sub), "payment": payment_out(payment) if payment else None}


@router.post("/subscriptions/{sub_id}/payments", status_code=201)
def pay_subscription(sub_id: int, body: PaymentIn, ctx: TenantContext = Depends(require("payments.write", "payments"))):
    sub = ctx.owned(MemberSubscription, sub_id)
    member = ctx.db.get(Member, sub.member_id)
    p = record_payment(ctx, member, sub, body)
    ctx.db.commit()
    return payment_out(p)


@router.post("/subscriptions/{sub_id}/freeze")
def freeze(sub_id: int, ctx: TenantContext = Depends(require("subscriptions.write", "membership_freeze"))):
    sub = ctx.owned(MemberSubscription, sub_id)
    if sub.status != SubscriptionStatus.active:
        raise bad_request("Only active memberships can be frozen")
    if sub.freeze_days_used >= sub.plan.max_freeze_days:
        raise bad_request("No freeze days left on this plan")
    sub.status, sub.frozen_from = SubscriptionStatus.frozen, date.today()
    ctx.db.commit()
    return sub_out(sub)


@router.post("/subscriptions/{sub_id}/unfreeze")
def unfreeze(sub_id: int, ctx: TenantContext = Depends(require("subscriptions.write", "membership_freeze"))):
    sub = ctx.owned(MemberSubscription, sub_id)
    if sub.status != SubscriptionStatus.frozen or not sub.frozen_from:
        raise bad_request("Membership is not frozen")
    days = min((date.today() - sub.frozen_from).days, sub.plan.max_freeze_days - sub.freeze_days_used)
    sub.end_date += timedelta(days=max(days, 0))
    sub.freeze_days_used += max(days, 0)
    sub.status, sub.frozen_from = SubscriptionStatus.active, None
    ctx.db.commit()
    return sub_out(sub)


@router.post("/subscriptions/{sub_id}/cancel")
def cancel(sub_id: int, ctx: TenantContext = Depends(require("subscriptions.write", "memberships"))):
    sub = ctx.owned(MemberSubscription, sub_id)
    sub.status = SubscriptionStatus.cancelled
    audit(ctx.db, "subscription.cancel", user_id=ctx.user.id, org_id=ctx.org_id, entity="subscription", entity_id=sub.id)
    ctx.db.commit()
    return sub_out(sub)


# ---------------- Corrections: void & refund ----------------
class VoidIn(BaseModel):
    reason: str = Field(min_length=3, max_length=300)


class RefundIn(BaseModel):
    amount: Decimal = Field(gt=0)
    reason: str = Field(min_length=3, max_length=300)


def _reduce_paid(ctx: TenantContext, p: Payment, amount: Decimal) -> None:
    for model, ref in ((MemberSubscription, p.subscription_id), (PtSubscription, p.pt_subscription_id)):
        target = ctx.db.get(model, ref) if ref else None
        if target:
            target.amount_paid = max(Decimal(0), target.amount_paid - amount)
    if p.subscription_id:  # money moved to a new plan by a plan change: the new plan's credit shrinks too
        nxt = ctx.db.scalar(select(MemberSubscription).where(MemberSubscription.changed_from_id == p.subscription_id,
                                                             MemberSubscription.change_kind == "change_plan"))
        while nxt is not None:
            nxt.credit = max(Decimal(0), nxt.credit - amount)
            nxt = ctx.db.scalar(select(MemberSubscription).where(MemberSubscription.changed_from_id == nxt.id,
                                                                 MemberSubscription.change_kind == "change_plan"))


@router.post("/payments/{payment_id}/void")
def void_payment(payment_id: int, body: VoidIn, ctx: TenantContext = Depends(require("payments.void", "payments"))):
    """Cancel a payment entered by mistake. The invoice number stays (marked VOID) so numbering has no gaps,
    the amount leaves revenue, and the member's due goes back up."""
    p = ctx.owned(Payment, payment_id, "Payment")
    if p.status == "void":
        raise bad_request("Payment is already void")
    if p.refunded_amount > 0:
        raise bad_request("This payment has a refund. Void is only for untouched payments.")
    _reduce_paid(ctx, p, p.amount)
    p.status, p.void_reason, p.voided_at, p.voided_by = "void", body.reason, utcnow(), ctx.user.id
    audit(ctx.db, "payment.void", user_id=ctx.user.id, org_id=ctx.org_id, entity="payment", entity_id=p.id,
          amount=str(p.amount), reason=body.reason)
    ctx.db.commit()
    return payment_out(p)


@router.post("/payments/{payment_id}/refund")
def refund_payment(payment_id: int, body: RefundIn,
                   ctx: TenantContext = Depends(require("payments.void", "payments"))):
    """Record money given back to the member (full or partial). Revenue reports use the net amount."""
    p = ctx.owned(Payment, payment_id, "Payment")
    if p.status == "void":
        raise bad_request("Payment is void")
    left = p.amount - p.refunded_amount
    if body.amount > left:
        raise bad_request(f"Refund exceeds refundable amount ({left})")
    p.refunded_amount += body.amount
    if p.refunded_amount >= p.amount:
        p.status = "refunded"
    p.void_reason = body.reason
    _reduce_paid(ctx, p, body.amount)
    audit(ctx.db, "payment.refund", user_id=ctx.user.id, org_id=ctx.org_id, entity="payment", entity_id=p.id,
          amount=str(body.amount), reason=body.reason)
    ctx.db.commit()
    return payment_out(p)


# ---------------- Payment listing & receipts ----------------
@router.get("/payments")
def list_payments(
    date_from: date | None = None, date_to: date | None = None, branch_id: int | None = None,
    method: PaymentMethod | None = None, member_id: int | None = None,
    status: str | None = Query(None, pattern="^(paid|refunded|void)$"),
    page: int = Query(1, ge=1), size: int = Query(50, ge=1, le=200),
    ctx: TenantContext = Depends(require("payments.read", "payments")),
):
    conds = [Payment.org_id == ctx.org_id, ctx.branch_filter(Payment.branch_id)]
    if date_from:
        conds.append(Payment.paid_at >= datetime.combine(date_from, datetime.min.time()))
    if date_to:
        conds.append(Payment.paid_at < datetime.combine(date_to + timedelta(days=1), datetime.min.time()))
    if branch_id:
        conds.append(Payment.branch_id == branch_id)
    if method:
        conds.append(Payment.method == method)
    if member_id:
        conds.append(Payment.member_id == member_id)
    if status:
        conds.append(Payment.status == status)
    total, count = ctx.db.execute(select(func.coalesce(func.sum(Payment.net_amount), 0), func.count()).where(*conds)).one()
    rows = ctx.db.scalars(select(Payment).where(*conds).order_by(Payment.paid_at.desc())
                          .offset((page - 1) * size).limit(size))
    return {"total_amount": total, "count": count, "items": [payment_out(p) for p in rows]}


@router.get("/payments/{payment_id}/receipt", response_class=HTMLResponse)
def receipt(payment_id: int, ctx: TenantContext = Depends(require("payments.read", "invoices"))):
    """Printable receipt / GST tax invoice (browser 'Save as PDF' — no PDF dependency needed)."""
    p = ctx.owned(Payment, payment_id)
    m, b, org = ctx.db.get(Member, p.member_id), ctx.db.get(Branch, p.branch_id), ctx.org
    sub = ctx.db.get(MemberSubscription, p.subscription_id) if p.subscription_id else None
    e = html.escape

    def row(label: str, amount, cls: str = "") -> str:
        a = str(amount)
        a = f"−₹{a[1:]}" if a.startswith("-") else f"₹{a}"
        return f'<tr class="{cls}"><td>{label}</td><td>{a}</td></tr>'

    rows = ""
    if sub:
        extras = Decimal(sub.admission_fee or 0) + sum((Decimal(a["price"]) for a in sub.addons or []), Decimal(0))
        rows += row(f"{e(sub.plan.name)} ({sub.start_date:%d %b %Y} – {sub.end_date:%d %b %Y})"
                    + (f" · {sub.visits_allowed} visits" if sub.visits_allowed else ""), sub.price - extras)
        if sub.admission_fee:
            rows += row("Admission fee", sub.admission_fee)
        for a in sub.addons or []:
            rows += row(f"Add-on: {e(a['name'])}", a["price"])
        if sub.discount:
            rows += row("Discount", f"-{sub.discount}")
        if sub.credit:
            rows += row("Paid on earlier plan", f"-{sub.credit}")
        rows += row("<b>Membership total</b>", f"<b>{sub.price - sub.discount - sub.credit}</b>", "sum")
    elif p.pt_subscription_id:
        pt = ctx.db.get(PtSubscription, p.pt_subscription_id)
        rows += row(f"Personal training: {e(pt.package.name)} ({pt.sessions_total} sessions, "
                    f"{pt.start_date:%d %b %Y} – {pt.end_date:%d %b %Y})", pt.price - pt.discount)
    else:
        rows += row(e(p.notes or "Payment"), p.amount)
    rows += row(f"<b>Paid now ({e(p.method.value.upper())})</b>", f"<b>{p.amount}</b>", "sum")
    if sub and sub.amount_due > 0 and p.status != "void":
        due = f" (by {sub.due_date:%d %b %Y})" if "dues_tracking" in ctx.features else ""
        rows += row(f"Balance due{due}", sub.amount_due, "due")

    tax_html = ""
    if p.tax_amount:
        rate = Decimal(org.tax_percent or 0)
        parts = gst.split(p.tax_amount, p.igst)
        lines = [("Taxable value", p.amount - p.tax_amount)]
        if p.igst:
            lines.append((f"IGST @ {rate.normalize()}%", parts["igst"]))
        else:
            half = (rate / 2).normalize()
            lines += [(f"CGST @ {half}%", parts["cgst"]), (f"SGST @ {half}%", parts["sgst"])]
        tax_html = "<table class='tax'>" + "".join(row(k, v) for k, v in lines) + "</table>"
        tax_html += f"<p class='muted'>SAC {gst.SAC_FITNESS} · Place of supply: " \
                    f"{e(gst.STATES.get(gst.member_state(m) or gst.gym_state(org) or '', '—'))}</p>"
    status_html = ""
    if p.status == "void":
        status_html = f'<p class="void">VOID — {e(p.void_reason)}</p>'
    elif p.refunded_amount:
        status_html = f"<p><b>Refunded ₹{p.refunded_amount}</b> (net ₹{p.net_amount})</p>"
    from app.modules.desk_tools import receipt_upi_block  # local import: desk_tools imports billing
    upi = receipt_upi_block(org, ctx.features, sub, p.invoice_no) if p.status != "void" else ""
    title = "Tax invoice" if org.gstin and p.tax_amount else "Receipt"
    gstin = f"<p>GSTIN: {e(org.gstin)}</p>" if org.gstin else ""
    member_gst = f"<br>GSTIN: {e(m.gstin)}" if m.gstin else ""
    return f"""<!doctype html><html><head><meta charset="utf-8"><title>{e(p.invoice_no)}</title>
<style>body{{font-family:system-ui,sans-serif;max-width:640px;margin:32px auto;color:#0f172a;padding:0 16px}}
table{{width:100%;border-collapse:collapse;margin-top:8px}}td{{padding:8px;border-bottom:1px solid #e2e8f0}}
td:last-child{{text-align:right;white-space:nowrap}}tr.sum td{{border-top:2px solid #0f172a}}tr.due td{{color:#b45309;font-weight:600}}
table.tax td{{font-size:14px;color:#334155;padding:6px 8px}}.muted{{color:#64748b;font-size:14px}}
.void{{color:#dc2626;font-weight:700;font-size:20px}}@media print{{button{{display:none}}}}</style></head><body>
{brand.receipt_header(ctx.db, org, ctx.features)}<h2>{e(org.name)}</h2><p class="muted">{e(b.name)} • {e(b.area)}<br>{e(b.address)}</p>{gstin}
<h3>{title} {e(p.invoice_no)}</h3><p>Date: {p.paid_at:%d %b %Y}<br>Member: {e(m.full_name)} (ID {e(member_display_id(org.gym_code, m.member_code))})
<br>Phone: {e(m.phone)}{member_gst}</p><table>{rows}</table>{tax_html}{status_html}{upi}
{brand.receipt_footer(ctx.features)}<button onclick="window.print()">Print / Save PDF</button></body></html>"""
