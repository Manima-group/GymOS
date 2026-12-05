"""Gym integrations settings + Razorpay online payments.

Member payments (feature `online_payments`, OFF by default): the gym connects its own Razorpay account
(keys stored encrypted). Staff or the member create a payment link for the membership due; Razorpay's
webhook records the payment with a normal invoice number and receipt.

Gymozo subscription payments (SaaS): owners pay Manima online with Manima's Razorpay keys from env.
Works even while the gym is suspended so they can reactivate themselves.
"""
import json
import logging
import time
from datetime import date
from decimal import Decimal

from dateutil.relativedelta import relativedelta
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.config import get_settings
from app.core.crypto import SecretsUnavailable, decrypt, encrypt, mask, secrets_available
from app.core.db import get_db, utcnow
from app.core.deps import TenantContext, get_current_user, require
from app.core.entitlements import enabled_features, org_is_operational
from app.core.errors import bad_request, forbidden, not_found
from app.integrations import razorpay
from app.integrations.common import ProviderError, ProviderNotConfigured
from app.models import (
    Member, MemberSubscription, OnlinePaymentLink, Organization, OrgStatus, OrgUser, PaymentMethod, SaasInvoice,
    StaffRole, User,
)
from app.modules.billing import PaymentIn, _notify_channel, payment_out, post_payment
from app.modules.notify import provider_ready, queue

log = logging.getLogger("gymos.payments")
router = APIRouter(tags=["integrations & online payments"])
LINK_DAYS = 7


# ---------------- helpers ----------------
def gym_keys(org: Organization) -> razorpay.Keys | None:
    cfg = (org.integrations or {}).get("razorpay") or {}
    if not cfg.get("key_id") or not cfg.get("key_secret_enc"):
        return None
    try:
        return razorpay.Keys(cfg["key_id"], decrypt(cfg["key_secret_enc"]),
                             decrypt(cfg["webhook_secret_enc"]) if cfg.get("webhook_secret_enc") else "")
    except SecretsUnavailable:
        return None


def gym_webhook_url(org_id: int) -> str:
    return f"{get_settings().public_api_url.rstrip('/')}/api/v1/webhooks/razorpay/gym/{org_id}"


def link_out(link: OnlinePaymentLink) -> dict:
    return {"id": link.id, "purpose": link.purpose, "member_id": link.member_id,
            "subscription_id": link.subscription_id, "periods": link.periods, "amount": link.amount,
            "short_url": link.short_url, "status": link.status, "payment_id": link.payment_id,
            "created_at": link.created_at, "paid_at": link.paid_at}


def _set_integration(org: Organization, key: str, value: dict | None) -> None:
    data = dict(org.integrations or {})  # reassign so SQLAlchemy sees the JSON change
    if value is None:
        data.pop(key, None)
    else:
        data[key] = value
    org.integrations = data


def _customer(member: Member) -> dict:
    return {"name": member.full_name, "contact": f"+91{member.phone}" if len(member.phone) == 10 else member.phone,
            "email": member.email}


def _create_member_link(db: Session, org: Organization, features: set[str], member: Member,
                        sub: MemberSubscription, amount: Decimal | None, user_id: int | None,
                        send: bool) -> OnlinePaymentLink:
    if "online_payments" not in features:
        raise HTTPException(status.HTTP_402_PAYMENT_REQUIRED,
                            {"code": "feature_not_in_plan", "feature": "online_payments",
                             "message": "Online payments are not enabled for this gym."})
    keys = gym_keys(org)
    if not keys:
        raise bad_request("Connect your Razorpay account in Settings → Integrations first")
    due = sub.amount_due
    amount = amount or due
    if amount <= 0:
        raise bad_request("Nothing is due on this membership")
    if amount > due:
        raise bad_request(f"Amount exceeds due ({due})")
    try:
        data = razorpay.create_payment_link(
            keys, amount=amount, description=f"{org.name} - {sub.plan.name} membership",
            reference_id=f"gym{org.id}-sub{sub.id}-{int(time.time())}", customer=_customer(member),
            notes={"org_id": str(org.id), "subscription_id": str(sub.id), "purpose": "member"},
            expire_by=int(time.time()) + LINK_DAYS * 86400)
    except (ProviderError, ProviderNotConfigured) as e:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"Razorpay error: {e}") from e
    link = OnlinePaymentLink(org_id=org.id, purpose="member", member_id=member.id, subscription_id=sub.id,
                             amount=amount, provider_link_id=data["id"], short_url=data.get("short_url", ""),
                             created_by=user_id)
    db.add(link)
    db.flush()
    if send:
        channel = _notify_channel(features)
        to = member.email if channel == "email" else member.phone
        if to:
            queue(db, org_id=org.id, member_id=member.id, channel=channel, recipient=to, template="payment_link",
                  payload={"name": member.full_name.split()[0], "gym": org.name, "amount": str(amount),
                           "url": link.short_url}, dedupe_key=f"paylink:{link.id}")
    audit(db, "payment_link.create", user_id=user_id, org_id=org.id, entity="payment_link", entity_id=link.id,
          amount=str(amount))
    return link


# ---------------- gym: integrations ----------------
class RazorpayKeysIn(BaseModel):
    key_id: str = Field(pattern=r"^rzp_(test|live)_[A-Za-z0-9]{6,40}$")
    key_secret: str = Field(min_length=8, max_length=100)
    webhook_secret: str = Field(min_length=6, max_length=100)


@router.get("/integrations")
def gym_integrations(ctx: TenantContext = Depends(require("branches.read"))):
    """What's connected for this gym. Secrets are never returned."""
    org, feats = ctx.org, ctx.features
    rp = (org.integrations or {}).get("razorpay") or {}
    return {
        "razorpay": {
            "feature_enabled": "online_payments" in feats, "connected": gym_keys(org) is not None,
            "key_id": rp.get("key_id", ""), "mode": "live" if rp.get("key_id", "").startswith("rzp_live") else
            ("test" if rp.get("key_id") else None),
            "webhook_url": gym_webhook_url(org.id), "webhook_events": ["payment_link.paid", "payment_link.cancelled",
                                                                       "payment_link.expired"],
            "can_store_keys": secrets_available(),
        },
        "messaging": {
            "email": {"feature_enabled": "reminders_email" in feats, "provider_ready": provider_ready("email")},
            "sms": {"feature_enabled": "reminders_sms" in feats, "provider_ready": provider_ready("sms")},
            "whatsapp": {"feature_enabled": "reminders_whatsapp" in feats, "provider_ready": provider_ready("whatsapp")},
            "message_credits": org.message_credits,
        },
    }


@router.put("/integrations/razorpay")
def connect_razorpay(body: RazorpayKeysIn, ctx: TenantContext = Depends(require("settings.write", "online_payments"))):
    if not secrets_available():
        raise bad_request("Online payments can't be connected yet. Ask Manima support to finish server setup.")
    _set_integration(ctx.org, "razorpay", {"key_id": body.key_id, "key_secret_enc": encrypt(body.key_secret),
                                           "webhook_secret_enc": encrypt(body.webhook_secret),
                                           "connected_at": utcnow().isoformat()})
    audit(ctx.db, "integration.razorpay.connect", user_id=ctx.user.id, org_id=ctx.org_id, key_id=body.key_id)
    ctx.db.commit()
    return {"connected": True, "key_id": body.key_id, "key_secret": mask(body.key_secret),
            "webhook_url": gym_webhook_url(ctx.org_id)}


@router.delete("/integrations/razorpay")
def disconnect_razorpay(ctx: TenantContext = Depends(require("settings.write"))):
    _set_integration(ctx.org, "razorpay", None)
    audit(ctx.db, "integration.razorpay.disconnect", user_id=ctx.user.id, org_id=ctx.org_id)
    ctx.db.commit()
    return {"connected": False}


# ---------------- gym: payment links ----------------
class LinkIn(BaseModel):
    amount: Decimal | None = Field(None, gt=0, description="defaults to the full amount due")
    send: bool = Field(True, description="send the link to the member by WhatsApp/SMS/email")


@router.post("/subscriptions/{sub_id}/payment-link", status_code=201)
def create_link(sub_id: int, body: LinkIn, ctx: TenantContext = Depends(require("payments.write", "online_payments"))):
    sub = ctx.owned(MemberSubscription, sub_id)
    member = ctx.db.get(Member, sub.member_id)
    link = _create_member_link(ctx.db, ctx.org, ctx.features, member, sub, body.amount, ctx.user.id, body.send)
    ctx.db.commit()
    return link_out(link)


@router.get("/payment-links")
def list_links(status_: str | None = Query(None, alias="status", pattern="^(created|paid|cancelled|expired)$"),
               member_id: int | None = None, limit: int = Query(100, ge=1, le=500),
               ctx: TenantContext = Depends(require("payments.read", "online_payments"))):
    stmt = select(OnlinePaymentLink).where(OnlinePaymentLink.org_id == ctx.org_id,
                                           OnlinePaymentLink.purpose == "member")
    if ctx.branch_id is not None:  # branch staff see links for their branch's members only
        stmt = stmt.join(Member, Member.id == OnlinePaymentLink.member_id).where(
            ctx.branch_filter(Member.home_branch_id))
    if status_:
        stmt = stmt.where(OnlinePaymentLink.status == status_)
    if member_id:
        stmt = stmt.where(OnlinePaymentLink.member_id == member_id)
    return [link_out(x) for x in ctx.db.scalars(stmt.order_by(OnlinePaymentLink.id.desc()).limit(limit))]


@router.post("/payment-links/{link_id}/cancel")
def cancel_link(link_id: int, ctx: TenantContext = Depends(require("payments.write", "online_payments"))):
    link = ctx.db.get(OnlinePaymentLink, link_id)
    if not link or link.org_id != ctx.org_id or link.purpose != "member":
        raise not_found("Payment link")
    ctx.owned(Member, link.member_id, "Payment link")  # branch scope
    if link.status != "created":
        raise bad_request(f"Link is already {link.status}")
    keys = gym_keys(ctx.org)
    if keys:
        try:
            razorpay.cancel_payment_link(keys, link.provider_link_id)
        except Exception:  # noqa: BLE001 - cancel locally even if Razorpay is unreachable
            log.exception("razorpay cancel failed")
    link.status = "cancelled"
    ctx.db.commit()
    return link_out(link)


# ---------------- member app: pay online ----------------
@router.post("/me/subscriptions/{sub_id}/pay", status_code=201)
def member_pay(sub_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    sub = db.get(MemberSubscription, sub_id)
    member = db.get(Member, sub.member_id) if sub else None
    if not sub or not member or member.user_id != user.id:
        raise not_found("Membership")
    org = db.get(Organization, sub.org_id)
    if member.org_id != org.id or not org_is_operational(org):
        raise not_found("Membership")
    feats = enabled_features(db, org)
    if "member_app" not in feats:
        raise not_found("Membership")
    existing = db.scalar(select(OnlinePaymentLink).where(
        OnlinePaymentLink.subscription_id == sub.id, OnlinePaymentLink.status == "created",
        OnlinePaymentLink.amount == sub.amount_due, OnlinePaymentLink.created_at > utcnow() - relativedelta(days=1)))
    if existing:  # reuse a fresh link instead of creating one per tap
        return link_out(existing)
    link = _create_member_link(db, org, feats, member, sub, None, user.id, send=False)
    db.commit()
    return link_out(link)


# ---------------- gym owner: pay Gymozo subscription ----------------
def owner_org(x_org_id: int = Header(..., alias="X-Org-Id"), user: User = Depends(get_current_user),
              db: Session = Depends(get_db)) -> tuple[Organization, User]:
    """Owner of the org, allowed even when the org is suspended (so they can pay to reactivate)."""
    org = db.get(Organization, x_org_id)
    if not org:
        raise not_found("Organization")
    ou = db.scalar(select(OrgUser).where(OrgUser.org_id == org.id, OrgUser.user_id == user.id,
                                         OrgUser.is_active.is_(True)))
    if not (ou and ou.role == StaffRole.owner) and not user.is_platform_admin:
        raise forbidden("Only the gym owner can manage the Gymozo subscription")
    return org, user


def saas_unit_price(org: Organization) -> Decimal:
    return org.plan.price_yearly if org.billing_cycle == "yearly" else org.plan.price_monthly


@router.get("/billing/saas")
def saas_status(dep=Depends(owner_org), db: Session = Depends(get_db)):
    org, _ = dep
    invoices = db.scalars(select(SaasInvoice).where(SaasInvoice.org_id == org.id).order_by(SaasInvoice.id.desc())
                          .limit(24))
    return {
        "plan": {"code": org.plan.code, "name": org.plan.name, "price_monthly": org.plan.price_monthly,
                 "price_yearly": org.plan.price_yearly},
        "billing_cycle": org.billing_cycle, "status": org.status.value, "trial_ends_at": org.trial_ends_at,
        "subscription_ends_at": org.subscription_ends_at, "amount_per_period": saas_unit_price(org),
        "pay_online_available": razorpay.platform_keys() is not None,
        "invoices": [{"id": i.id, "kind": i.kind, "amount": i.amount, "period_start": i.period_start,
                      "period_end": i.period_end, "status": i.status, "method": i.method, "paid_at": i.paid_at}
                     for i in invoices],
    }


class SaasLinkIn(BaseModel):
    periods: int = Field(1, ge=1, le=12)


@router.post("/billing/saas/pay-link", status_code=201)
def saas_pay_link(body: SaasLinkIn, dep=Depends(owner_org), db: Session = Depends(get_db)):
    org, user = dep
    keys = razorpay.platform_keys()
    if not keys:
        raise bad_request("Online payment isn't available yet. Please contact Manima support to renew.")
    amount = saas_unit_price(org) * body.periods
    unit = "year" if org.billing_cycle == "yearly" else "month"
    try:
        data = razorpay.create_payment_link(
            keys, amount=amount, description=f"Gymozo {org.plan.name} for {org.name} - {body.periods} {unit}(s)",
            reference_id=f"saas{org.id}-{int(time.time())}",
            customer={"name": org.name, "contact": f"+91{org.phone}" if org.phone else None, "email": org.email},
            notes={"org_id": str(org.id), "purpose": "saas", "periods": str(body.periods)},
            expire_by=int(time.time()) + LINK_DAYS * 86400)
    except (ProviderError, ProviderNotConfigured) as e:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"Razorpay error: {e}") from e
    link = OnlinePaymentLink(org_id=org.id, purpose="saas", periods=body.periods, amount=amount,
                             provider_link_id=data["id"], short_url=data.get("short_url", ""), created_by=user.id)
    db.add(link)
    audit(db, "saas.pay_link", user_id=user.id, org_id=org.id, amount=str(amount), periods=body.periods)
    db.commit()
    return link_out(link)


def apply_saas_payment(db: Session, org: Organization, *, periods: int, amount: Decimal, method: str,
                       reference: str | None, user_id: int | None) -> SaasInvoice:
    """Gym paid Manima: extend the subscription, reactivate, add the plan's monthly message credits."""
    yearly = org.billing_cycle == "yearly"
    start = max(org.subscription_ends_at or date.today(), date.today())
    end = start + (relativedelta(years=periods) if yearly else relativedelta(months=periods))
    inv = SaasInvoice(org_id=org.id, plan_id=org.plan_id, amount=amount, period_start=start, period_end=end,
                      status="paid", method=method, reference=reference, paid_at=utcnow())
    db.add(inv)
    org.subscription_ends_at, org.status = end, OrgStatus.active
    org.message_credits += org.plan.limits.get("monthly_message_credits", 0) * periods * (12 if yearly else 1)
    audit(db, "saas.payment", user_id=user_id, org_id=org.id, entity="saas_invoice", amount=str(amount),
          method=method)
    return inv


# ---------------- webhooks ----------------
def _event(raw: bytes) -> dict:
    try:
        return json.loads(raw)
    except ValueError:
        raise bad_request("Invalid JSON")


def _entities(evt: dict) -> tuple[dict, dict]:
    payload = evt.get("payload") or {}
    return (payload.get("payment_link") or {}).get("entity") or {}, (payload.get("payment") or {}).get("entity") or {}


def _close_link(link: OnlinePaymentLink, event: str) -> None:
    if link.status == "created" and event in ("payment_link.cancelled", "payment_link.expired"):
        link.status = event.split(".")[1]


@router.post("/webhooks/razorpay/gym/{org_id}", include_in_schema=False)
async def razorpay_gym_webhook(org_id: int, request: Request, db: Session = Depends(get_db),
                               x_razorpay_signature: str | None = Header(None)):
    raw = await request.body()
    org = db.get(Organization, org_id)
    keys = gym_keys(org) if org else None
    if not keys or not razorpay.verify_webhook(raw, x_razorpay_signature, keys.webhook_secret):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid signature")
    evt = _event(raw)
    pl, pay = _entities(evt)
    link = db.scalar(select(OnlinePaymentLink).where(OnlinePaymentLink.provider_link_id == pl.get("id"))
                     .with_for_update()) if pl.get("id") else None
    if not link or link.org_id != org.id or link.purpose not in ("member", "renewal"):
        return {"ok": True, "ignored": True}
    event = evt.get("event", "")
    if event != "payment_link.paid":
        _close_link(link, event)
        db.commit()
        return {"ok": True}
    if link.status == "paid":
        return {"ok": True, "duplicate": True}  # Razorpay retries webhooks; record once
    member = db.get(Member, link.member_id)
    if link.purpose == "renewal" and not link.subscription_id:  # renewed in the member app: membership starts now
        from app.models import MembershipPlan
        from app.modules.member_app import create_renewal
        plan = db.get(MembershipPlan, link.plan_id) if link.plan_id else None
        if not plan or not member:
            return {"ok": True, "ignored": True}
        link.subscription_id = create_renewal(db, org, enabled_features(db, org), member, plan).id
    sub = db.get(MemberSubscription, link.subscription_id) if link.subscription_id else None
    amount = (Decimal(pl.get("amount_paid") or pay.get("amount") or 0) / 100).quantize(Decimal("0.01"))
    p = post_payment(db, org, enabled_features(db, org), None, member, sub,
                     PaymentIn(amount=amount, method=PaymentMethod.online, reference=pay.get("id"),
                               notes="Paid online (Razorpay)"), allow_overpay=True)
    link.status, link.paid_at, link.payment_id, link.provider_payment_id = "paid", utcnow(), p.id, pay.get("id")
    db.commit()
    return {"ok": True, "payment": payment_out(p)}


@router.post("/webhooks/razorpay/platform", include_in_schema=False)
async def razorpay_platform_webhook(request: Request, db: Session = Depends(get_db),
                                    x_razorpay_signature: str | None = Header(None)):
    raw = await request.body()
    keys = razorpay.platform_keys()
    if not keys or not razorpay.verify_webhook(raw, x_razorpay_signature, keys.webhook_secret):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid signature")
    evt = _event(raw)
    pl, pay = _entities(evt)
    link = db.scalar(select(OnlinePaymentLink).where(OnlinePaymentLink.provider_link_id == pl.get("id"))
                     .with_for_update()) if pl.get("id") else None
    if not link or link.purpose != "saas":
        return {"ok": True, "ignored": True}
    event = evt.get("event", "")
    if event != "payment_link.paid":
        _close_link(link, event)
        db.commit()
        return {"ok": True}
    if link.status == "paid":
        return {"ok": True, "duplicate": True}
    org = db.get(Organization, link.org_id)
    amount = (Decimal(pl.get("amount_paid") or pay.get("amount") or 0) / 100).quantize(Decimal("0.01"))
    inv = apply_saas_payment(db, org, periods=link.periods, amount=amount, method="razorpay",
                             reference=pay.get("id"), user_id=None)
    link.status, link.paid_at, link.provider_payment_id = "paid", utcnow(), pay.get("id")
    db.commit()
    return {"ok": True, "invoice_id": inv.id, "subscription_ends_at": org.subscription_ends_at}
