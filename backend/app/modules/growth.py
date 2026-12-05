"""Growth tools, each behind its own feature (OFF by default, Manima enables per gym):

- message_automation: the owner picks which automatic messages go out (renewal, ended, balance, birthday,
                      we miss you, win back, welcome), when, and in what words
- bulk_messages:      one WhatsApp/SMS to a group of members (with a count and preview first), or a list of
                      ready WhatsApp links to send from the desk phone at no cost; plus a message log
- coupons:            discount codes for memberships, used at the desk and shown as offers in the member app
- referrals:          members invite friends with their own link; when the friend joins, the member gets free days
"""
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from urllib.parse import quote

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import extract, func, select
from sqlalchemy.orm import Session

from app.core import growth
from app.core import message_safety as safety
from app.core.audit import audit
from app.core.db import get_db
from app.core.deps import TenantContext, get_current_user, require
from app.core.entitlements import enabled_features, org_is_operational
from app.core.errors import bad_request, not_found
from app.models import (
    Attendance, Coupon, CouponRedemption, Lead, Member, MemberStatus, MemberSubscription, MessageCampaign, Notification,
    ReferralReward, SubscriptionStatus,
)
from app.modules.notify import queue

router = APIRouter(tags=["growth"])
LIVE = [SubscriptionStatus.active, SubscriptionStatus.frozen]
MAX_RECIPIENTS = 2000
CHANNEL_FEATURE = {"whatsapp": "reminders_whatsapp", "sms": "reminders_sms"}


# ======================= automations =======================
@router.get("/growth/automations")
def get_automations(ctx: TenantContext = Depends(require("reports.read", "message_automation"))):
    rules = growth.automation_rules(ctx.org)
    channels = [c for c, f in CHANNEL_FEATURE.items() if f in ctx.features] or \
        (["email"] if "reminders_email" in ctx.features else [])
    return {"channels": channels[:1], "credits": ctx.org.message_credits,
            "rules": [{"key": k, "label": i["label"], "when": i["when"], "vars": i["vars"], "default": i["default"],
                       "has_days": "days" in i, "has_coupon": bool(i.get("coupon")), **rules[k]}
                      for k, i in growth.RULES.items()]}


class RuleIn(BaseModel):
    on: bool
    text: str = Field("", max_length=600)
    days: list[int] | None = Field(None, max_length=4)
    coupon_code: str | None = Field(None, max_length=20)

    @field_validator("days")
    @classmethod
    def _days(cls, v):
        if v is not None and any(d < 1 or d > 120 for d in v):
            raise ValueError("days must be between 1 and 120")
        return sorted(set(v), reverse=True) if v else v


@router.put("/growth/automations/{key}")
def set_automation(key: str, body: RuleIn, ctx: TenantContext = Depends(require("settings.write", "message_automation"))):
    if key not in growth.RULES:
        raise not_found("Automation")
    info = growth.RULES[key]
    rules = growth.automation_rules(ctx.org)
    r = {"on": body.on, "text": body.text.strip()}
    if r["text"] and r["text"] != rules[key].get("text"):
        _check_own_words(ctx, r["text"], (_channels(ctx) or ["email"])[0], f"automation:{key}")
    if "days" in info:
        r["days"] = body.days or info["days"]
    if info.get("coupon"):
        code = growth.norm_code(body.coupon_code or "")
        if code and not ctx.db.scalar(select(Coupon.id).where(Coupon.org_id == ctx.org_id, Coupon.code == code)):
            raise bad_request(f"Coupon {code} doesn't exist. Create it under Coupons first.")
        r["coupon_code"] = code
    rules[key] = r
    growth.save_growth(ctx.org, "automations", rules)
    audit(ctx.db, "growth.automation", user_id=ctx.user.id, org_id=ctx.org_id, rule=key, on=body.on)
    ctx.db.commit()
    return {"key": key, **r}


# ======================= shared-number safety =======================
def _check_own_words(ctx: TenantContext, text: str, channel: str, source: str) -> None:
    """The gym's own wording goes out from Gymozo's shared number: rules accepted first, then the filter."""
    if channel in safety.PAID_CHANNELS and not safety.rules_accepted(ctx.org):
        raise bad_request("Please read and accept the message rules before sending messages in your own words.")
    try:
        safety.refuse_text(ctx.db, ctx.org, user_id=ctx.user.id, channel=channel, source=source, text=text)
    except safety.MessageRefused as e:
        raise bad_request(e.message)


@router.get("/growth/safety")
def message_safety_status(ctx: TenantContext = Depends(require("reports.read"))):
    return safety.status(ctx.db, ctx.org)


@router.post("/growth/message-rules/accept")
def accept_message_rules(ctx: TenantContext = Depends(require("settings.write"))):
    ctx.org.messaging = {**(ctx.org.messaging or {}), "rules_version": safety.RULES_VERSION,
                         "rules_accepted_at": datetime.now(timezone.utc).isoformat(), "rules_accepted_by": ctx.user.id}
    audit(ctx.db, "growth.message_rules", user_id=ctx.user.id, org_id=ctx.org_id, version=safety.RULES_VERSION)
    ctx.db.commit()
    return safety.status(ctx.db, ctx.org)


# ======================= audiences & bulk messages =======================
AUDIENCES = {
    "active": "Members with a live membership",
    "expiring": "Membership ending in the next N days",
    "expired": "Membership ended in the last N days and not renewed",
    "inactive": "Live membership but no visit in N days",
    "dues": "Members with a balance to pay",
    "birthday_month": "Birthdays this month",
    "all": "Every member",
}


class AudienceIn(BaseModel):
    audience: str = Field(pattern="^(" + "|".join(AUDIENCES) + ")$")
    days: int = Field(7, ge=1, le=365)
    branch_id: int | None = None


def _audience(ctx: TenantContext, a: AudienceIn) -> list[Member]:
    today = date.today()
    q = select(Member).where(Member.org_id == ctx.org_id, Member.status == MemberStatus.active,
                             ctx.branch_filter(Member.home_branch_id))
    if a.branch_id:
        from app.models import Branch
        ctx.owned(Branch, a.branch_id)
        ctx.ensure_branch(a.branch_id)
        q = q.where(Member.home_branch_id == a.branch_id)
    live_ids = select(MemberSubscription.member_id).where(
        MemberSubscription.org_id == ctx.org_id, MemberSubscription.status.in_(LIVE),
        MemberSubscription.end_date >= today)
    if a.audience == "active":
        q = q.where(Member.id.in_(live_ids))
    elif a.audience == "expiring":
        latest = select(MemberSubscription.member_id, func.max(MemberSubscription.end_date).label("end")).where(
            MemberSubscription.org_id == ctx.org_id, MemberSubscription.status.in_(LIVE)).group_by(
            MemberSubscription.member_id).subquery()
        q = q.join(latest, latest.c.member_id == Member.id).where(
            latest.c.end.between(today, today + timedelta(days=a.days)))
    elif a.audience == "expired":
        ended = select(MemberSubscription.member_id).where(
            MemberSubscription.org_id == ctx.org_id, MemberSubscription.status != SubscriptionStatus.cancelled,
            MemberSubscription.end_date.between(today - timedelta(days=a.days), today - timedelta(days=1)))
        q = q.where(Member.id.in_(ended), Member.id.not_in(live_ids))
    elif a.audience == "inactive":
        cutoff = datetime.combine(today - timedelta(days=a.days), datetime.min.time(), tzinfo=timezone.utc)
        recent = select(Attendance.member_id).where(Attendance.org_id == ctx.org_id,
                                                    Attendance.member_id.is_not(None), Attendance.check_in_at >= cutoff)
        q = q.where(Member.id.in_(live_ids), Member.id.not_in(recent))
    elif a.audience == "dues":
        q = q.where(Member.id.in_(select(MemberSubscription.member_id).where(
            MemberSubscription.org_id == ctx.org_id, MemberSubscription.status.in_(LIVE),
            MemberSubscription.amount_due > 0)))
    elif a.audience == "birthday_month":
        q = q.where(extract("month", Member.dob) == today.month)
    return list(ctx.db.scalars(q.order_by(Member.full_name).limit(MAX_RECIPIENTS + 1)))


def _channels(ctx: TenantContext) -> list[str]:
    return [c for c, f in CHANNEL_FEATURE.items() if f in ctx.features]


def _reachable(ctx: TenantContext, members: list[Member]) -> list[Member]:
    """Bulk WhatsApp/SMS from the shared number only reach members with a live membership or one that ended
    lately: people who haven't heard from the gym in months are the ones who block and report."""
    if not members:
        return members
    since = date.today() - timedelta(days=safety.limits(ctx.db)["recent_ended_days"])
    ok = set(ctx.db.scalars(select(MemberSubscription.member_id).where(
        MemberSubscription.org_id == ctx.org_id, MemberSubscription.status != SubscriptionStatus.cancelled,
        MemberSubscription.end_date >= since, MemberSubscription.member_id.in_([m.id for m in members]))))
    return [m for m in members if m.id in ok]


@router.post("/growth/audience")
def audience(body: AudienceIn, ctx: TenantContext = Depends(require("reports.read", "bulk_messages"))):
    members = _audience(ctx, body)
    reach = len(_reachable(ctx, [m for m in members[:MAX_RECIPIENTS] if m.phone]))
    return {"count": min(len(members), MAX_RECIPIENTS), "too_many": len(members) > MAX_RECIPIENTS,
            "reachable": reach,
            "sample": [{"id": m.id, "name": m.full_name, "phone": m.phone} for m in members[:8]],
            "channels": _channels(ctx), "credits": ctx.org.message_credits,
            "audiences": [{"key": k, "label": v} for k, v in AUDIENCES.items()]}


class CampaignIn(AudienceIn):
    channel: str = Field(pattern="^(whatsapp|sms|phone)$")
    text: str = Field(min_length=5, max_length=600)
    coupon_id: int | None = None


def _values(ctx: TenantContext, m: Member, coupon: Coupon | None) -> dict:
    return {"name": m.full_name.split()[0], "gym": ctx.org.name, "code": coupon.code if coupon else "",
            "offer": growth.coupon_label(coupon) if coupon else ""}


@router.post("/growth/campaigns", status_code=201)
def send_campaign(body: CampaignIn, ctx: TenantContext = Depends(require("reports.read", "bulk_messages"))):
    """Send one message to a group. channel=phone sends nothing: it returns WhatsApp links for the desk phone."""
    coupon = ctx.owned(Coupon, body.coupon_id, "Coupon") if body.coupon_id else None
    members = [m for m in _audience(ctx, body) if m.phone]
    if len(members) > MAX_RECIPIENTS:
        raise bad_request(f"That's more than {MAX_RECIPIENTS} members. Pick a branch or a smaller group.")
    if not members:
        raise bad_request("Nobody is in this group right now")
    if body.channel == "phone":
        return {"mode": "phone", "links": [
            {"member_id": m.id, "name": m.full_name, "phone": m.phone,
             "url": f"https://wa.me/91{m.phone[-10:]}?text={quote(growth.fill(body.text, _values(ctx, m, coupon)))}"}
            for m in members[:500]]}
    if body.channel not in _channels(ctx):
        raise bad_request(f"{body.channel.upper()} messages aren't switched on for your gym. Ask Manima to enable them.")
    from app.modules.notify import free_text_ok
    if not free_text_ok(body.channel):
        raise bad_request(f"Group messages by {body.channel.upper()} need an approved message template, which Manima "
                          "hasn't set up yet. Use 'From the desk phone' for now.")
    _check_own_words(ctx, body.text, body.channel, "campaign")
    members = _reachable(ctx, members)
    if not members:
        raise bad_request("Nobody in this group has a live membership or one that ended in the last "
                          f"{safety.limits(ctx.db)['recent_ended_days']} days. Send from the desk phone instead.")
    if ctx.org.message_credits < len(members):
        raise bad_request(f"This needs {len(members)} message credits and you have {ctx.org.message_credits}. "
                          "Buy credits under Settings.")
    try:
        safety.check_send(ctx.db, ctx.org, len(members), bulk=True)
    except safety.MessageRefused as e:
        raise bad_request(e.message)
    c = MessageCampaign(org_id=ctx.org_id, created_by=ctx.user.id, audience=body.audience,
                        filters={"days": body.days, "branch_id": body.branch_id}, channel=body.channel,
                        text=body.text, recipients=len(members), coupon_id=coupon.id if coupon else None)
    ctx.db.add(c)
    ctx.db.flush()
    for m in members:
        queue(ctx.db, org_id=ctx.org_id, member_id=m.id, channel=body.channel, recipient=m.phone,
              template="gym_message", payload={"text": growth.fill(body.text, _values(ctx, m, coupon)),
                                               "name": m.full_name.split()[0], "gym": ctx.org.name},
              dedupe_key=f"campaign:{c.id}:{m.id}", campaign_id=c.id)
    audit(ctx.db, "growth.campaign", user_id=ctx.user.id, org_id=ctx.org_id, entity="campaign", entity_id=c.id,
          audience=body.audience, channel=body.channel, rows=len(members))
    ctx.db.commit()
    return {"mode": "queued", "campaign": _campaign_out(ctx, c)}


def _campaign_out(ctx: TenantContext, c: MessageCampaign) -> dict:
    stats = dict(ctx.db.execute(select(Notification.status, func.count()).where(
        Notification.org_id == ctx.org_id, Notification.campaign_id == c.id).group_by(Notification.status)).all())
    return {"id": c.id, "audience": c.audience, "audience_label": AUDIENCES.get(c.audience, c.audience),
            "channel": c.channel, "text": c.text, "recipients": c.recipients, "created_at": c.created_at,
            "stats": {s: stats.get(s, 0) for s in ("queued", "sent", "failed", "skipped")}}


@router.get("/growth/campaigns")
def campaigns(ctx: TenantContext = Depends(require("reports.read", "bulk_messages"))):
    rows = ctx.db.scalars(select(MessageCampaign).where(MessageCampaign.org_id == ctx.org_id)
                          .order_by(MessageCampaign.id.desc()).limit(50))
    return [_campaign_out(ctx, c) for c in rows]


LOG_LABEL = {"renewal_due": "Renewal reminder", "membership_expired": "Membership ended", "dues_pending": "Balance reminder",
             "birthday": "Birthday wish", "inactive": "We miss you", "win_back": "Win back", "welcome": "Welcome",
             "gym_message": "Message", "payment_receipt": "Receipt", "payment_link": "Payment link",
             "referral_reward": "Invite reward", "streak_nudge": "Streak reminder", "class_cancelled": "Class cancelled"}


@router.get("/growth/log")
def message_log(status: str | None = Query(None, pattern="^(queued|sent|failed|skipped)$"),
                campaign_id: int | None = None, before_id: int | None = None, limit: int = Query(50, ge=1, le=200),
                ctx: TenantContext = Depends(require("reports.read", "bulk_messages"))):
    q = select(Notification, Member.full_name).outerjoin(Member, Member.id == Notification.member_id).where(
        Notification.org_id == ctx.org_id, Notification.channel.in_(["whatsapp", "sms", "email"]))
    if status:
        q = q.where(Notification.status == status)
    if campaign_id:
        q = q.where(Notification.campaign_id == campaign_id)
    if before_id:
        q = q.where(Notification.id < before_id)
    rows = ctx.db.execute(q.order_by(Notification.id.desc()).limit(limit)).all()
    since = datetime.now(timezone.utc) - timedelta(days=30)
    month = dict(ctx.db.execute(select(Notification.status, func.count()).where(
        Notification.org_id == ctx.org_id, Notification.created_at >= since).group_by(Notification.status)).all())
    from app.modules.notify import render
    items = [{"id": n.id, "at": n.created_at, "sent_at": n.sent_at, "channel": n.channel, "status": n.status,
              "error": n.error, "kind": LOG_LABEL.get(n.template, n.template.replace("_", " ").capitalize()),
              "member": name, "recipient": n.recipient[-4:].rjust(len(n.recipient), "•"),
              "text": render(n.template, n.payload or {}), "campaign_id": n.campaign_id} for n, name in rows]
    return {"items": items, "next_before_id": items[-1]["id"] if len(items) == limit else None,
            "last_30_days": {s: month.get(s, 0) for s in ("queued", "sent", "failed", "skipped")},
            "credits": ctx.org.message_credits}


# ======================= coupons =======================
class CouponIn(BaseModel):
    code: str = Field(min_length=3, max_length=20)
    description: str = Field("", max_length=200)
    kind: str = Field("percent", pattern="^(percent|flat)$")
    value: Decimal = Field(gt=0, le=100000)
    valid_from: date | None = None
    valid_to: date | None = None
    max_uses: int | None = Field(None, ge=1, le=100000)
    once_per_member: bool = True
    plan_ids: list[int] | None = Field(None, max_length=50)
    show_in_app: bool = False
    is_active: bool = True


def coupon_out(c: Coupon) -> dict:
    return {"id": c.id, "code": c.code, "description": c.description, "kind": c.kind, "value": c.value,
            "label": growth.coupon_label(c), "valid_from": c.valid_from, "valid_to": c.valid_to,
            "max_uses": c.max_uses, "used_count": c.used_count, "once_per_member": c.once_per_member,
            "plan_ids": c.plan_ids, "show_in_app": c.show_in_app, "is_active": c.is_active}


def _check_coupon_body(ctx: TenantContext, body: CouponIn) -> None:
    if body.kind == "percent" and body.value > 100:
        raise bad_request("A percentage discount can't be more than 100%")
    if body.valid_from and body.valid_to and body.valid_to < body.valid_from:
        raise bad_request("The end date is before the start date")
    from app.models import MembershipPlan
    for pid in body.plan_ids or []:
        ctx.owned(MembershipPlan, pid, "Plan")


@router.get("/coupons")
def list_coupons(ctx: TenantContext = Depends(require("plans.read", "coupons"))):
    rows = ctx.db.scalars(select(Coupon).where(Coupon.org_id == ctx.org_id).order_by(Coupon.is_active.desc(),
                                                                                    Coupon.id.desc()))
    saved = dict(ctx.db.execute(select(CouponRedemption.coupon_id, func.coalesce(func.sum(CouponRedemption.amount), 0))
                                .where(CouponRedemption.org_id == ctx.org_id).group_by(CouponRedemption.coupon_id)).all())
    return [{**coupon_out(c), "discount_given": saved.get(c.id, 0)} for c in rows]


@router.post("/coupons", status_code=201)
def create_coupon(body: CouponIn, ctx: TenantContext = Depends(require("plans.write", "coupons"))):
    _check_coupon_body(ctx, body)
    code = growth.norm_code(body.code)
    if len(code) < 3:
        raise bad_request("Use at least 3 letters or digits for the code")
    if ctx.db.scalar(select(Coupon.id).where(Coupon.org_id == ctx.org_id, Coupon.code == code)):
        raise bad_request(f"You already have a coupon {code}")
    c = Coupon(org_id=ctx.org_id, **{**body.model_dump(), "code": code})
    ctx.db.add(c)
    ctx.db.flush()
    audit(ctx.db, "coupon.create", user_id=ctx.user.id, org_id=ctx.org_id, entity="coupon", entity_id=c.id,
          name=code, offer=growth.coupon_label(c))
    ctx.db.commit()
    return coupon_out(c)


@router.put("/coupons/{coupon_id}")
def update_coupon(coupon_id: int, body: CouponIn, ctx: TenantContext = Depends(require("plans.write", "coupons"))):
    c = ctx.owned(Coupon, coupon_id, "Coupon")
    _check_coupon_body(ctx, body)
    for k, v in body.model_dump(exclude={"code"}).items():
        setattr(c, k, v)
    audit(ctx.db, "coupon.update", user_id=ctx.user.id, org_id=ctx.org_id, entity="coupon", entity_id=c.id,
          name=c.code, active=c.is_active)
    ctx.db.commit()
    return coupon_out(c)


class CouponCheckIn(BaseModel):
    code: str = Field(min_length=1, max_length=30)
    plan_id: int
    member_id: int | None = None


@router.post("/coupons/check")
def check_coupon(body: CouponCheckIn, ctx: TenantContext = Depends(require("subscriptions.write", "coupons"))):
    """What the coupon takes off this plan for this member (the sale applies it again, so this is a preview)."""
    from app.models import MembershipPlan
    from app.modules.billing import sale_price
    plan = ctx.owned(MembershipPlan, body.plan_id, "Plan")
    member = ctx.owned(Member, body.member_id) if body.member_id else None
    price = sale_price(ctx, plan, member, [], False)[0] if member else Decimal(plan.price)
    try:
        c, d = growth.coupon_discount(ctx.db, ctx.org_id, body.code, plan.id, member.id if member else None, price)
    except growth.CouponError as e:
        raise bad_request(str(e)) from e
    return {"coupon": coupon_out(c), "discount": d, "price": price, "total": price - d}


# ======================= invite a friend =======================
class ReferralSettingsIn(BaseModel):
    reward_days: int = Field(ge=0, le=90)
    friend_offer: str = Field("", max_length=120)


@router.get("/referrals")
def referrals(ctx: TenantContext = Depends(require("reports.read", "referrals"))):
    rows = ctx.db.scalars(select(ReferralReward).where(ReferralReward.org_id == ctx.org_id)
                          .order_by(ReferralReward.id.desc()).limit(200)).all()
    ids = {r.referrer_member_id for r in rows} | {r.new_member_id for r in rows if r.new_member_id}
    names = dict(ctx.db.execute(select(Member.id, Member.full_name).where(Member.id.in_(ids))).all()) if ids else {}
    invited = ctx.db.scalar(select(func.count()).select_from(Lead).where(
        Lead.org_id == ctx.org_id, Lead.referred_by_member_id.is_not(None))) or 0
    top = Counter(r.referrer_member_id for r in rows).most_common(5)
    return {"settings": growth.referral_settings(ctx.org), "invited": invited, "joined": len(rows),
            "days_given": sum(r.reward_days for r in rows),
            "top": [{"member_id": mid, "name": names.get(mid, "Member"), "friends": n} for mid, n in top],
            "rewards": [{"id": r.id, "at": r.created_at, "referrer": names.get(r.referrer_member_id, "Member"),
                         "referrer_id": r.referrer_member_id, "friend": names.get(r.new_member_id or 0, "Member"),
                         "friend_id": r.new_member_id, "days": r.reward_days, "status": r.status} for r in rows]}


@router.put("/referrals/settings")
def set_referral_settings(body: ReferralSettingsIn,
                          ctx: TenantContext = Depends(require("settings.write", "referrals"))):
    growth.save_growth(ctx.org, "referrals", body.model_dump())
    audit(ctx.db, "growth.referrals", user_id=ctx.user.id, org_id=ctx.org_id, days=body.reward_days)
    ctx.db.commit()
    return growth.referral_settings(ctx.org)


# ======================= member app: invite a friend & offers =======================
@router.get("/me/invite")
def my_invite(user=Depends(get_current_user), db: Session = Depends(get_db)):
    """For each gym of this member that has referrals or coupons switched on: the invite link, what the member
    and the friend get, how many friends joined, and the gym's current offers."""
    from app.core.config import get_settings
    from app.models import Organization
    today = date.today()
    base = get_settings().public_base_url.rstrip("/")
    out = []
    for m in db.scalars(select(Member).where(Member.user_id == user.id)):
        org = db.get(Organization, m.org_id)
        feats = enabled_features(db, org)
        if not org_is_operational(org) or "member_app" not in feats or not ({"referrals", "coupons"} & feats):
            continue
        item: dict = {"member_id": m.id, "org_id": org.id, "gym": org.name, "invite": None, "offers": []}
        if "referrals" in feats and "crm" in feats:
            s = growth.referral_settings(org)
            rewards = db.scalars(select(ReferralReward).where(ReferralReward.referrer_member_id == m.id)).all()
            invited = db.scalar(select(func.count()).select_from(Lead).where(Lead.referred_by_member_id == m.id)) or 0
            url = f"{base}/e/{org.gym_code}?ref={m.member_code}"
            first = m.full_name.split()[0]
            item["invite"] = {
                "url": url, "reward_days": s["reward_days"], "friend_offer": s["friend_offer"],
                "invited": invited, "joined": len(rewards), "days_earned": sum(r.reward_days for r in rewards),
                "share_text": f"I train at {org.name} and love it! Join me"
                              + (f" ({s['friend_offer'].lower()})" if s["friend_offer"] else "")
                              + f": {url} - {first}"}
        if "coupons" in feats:
            for c in db.scalars(select(Coupon).where(Coupon.org_id == org.id, Coupon.is_active.is_(True),
                                                     Coupon.show_in_app.is_(True)).order_by(Coupon.id.desc())):
                if (c.valid_from and c.valid_from > today) or (c.valid_to and c.valid_to < today) or \
                        (c.max_uses is not None and c.used_count >= c.max_uses):
                    continue
                if c.once_per_member and db.scalar(select(CouponRedemption.id).where(
                        CouponRedemption.coupon_id == c.id, CouponRedemption.member_id == m.id)):
                    continue
                item["offers"].append({"code": c.code, "label": growth.coupon_label(c), "description": c.description,
                                       "valid_to": c.valid_to})
        out.append(item)
    return out
