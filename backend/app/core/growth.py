"""Growth helpers shared by the API, the daily job and the member app:
message automation rules, safe message placeholders, coupons and invite-a-friend rewards."""
import re
from copy import deepcopy
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models import (
    Coupon, CouponRedemption, Lead, Member, MemberSubscription, Organization, ReferralReward, SubscriptionStatus,
)

# ---------------- automation rules ----------------
# key: (label, when it is sent, placeholders the owner may use, default text)
RULES: dict[str, dict] = {
    "renewal": {"label": "Renewal reminder", "when": "Before a membership ends", "days": [7, 3, 1],
                "vars": ["name", "gym", "plan", "end_date"],
                "default": "Hi {name}, your {plan} membership at {gym} ends on {end_date}. Renew to keep training!"},
    "expired": {"label": "Membership ended", "when": "The day after a membership ends",
                "vars": ["name", "gym", "end_date"],
                "default": "Hi {name}, your membership at {gym} ended on {end_date}. Renew today to continue."},
    "dues": {"label": "Balance reminder", "when": "Mondays, and around a part payment's due date",
             "vars": ["name", "gym", "amount"],
             "default": "Hi {name}, ₹{amount} is pending for your {gym} membership. Please clear it at the desk."},
    "birthday": {"label": "Birthday wish", "when": "On the member's birthday", "vars": ["name", "gym"],
                 "default": "Happy birthday {name}! 🎉 Wishing you a strong year ahead from {gym}."},
    "inactive": {"label": "We miss you", "when": "Active members who stopped coming", "days": [10],
                 "vars": ["name", "gym", "days"],
                 "default": "Hi {name}, we missed you at {gym}! It's been {days} days. See you soon 💪"},
    "win_back": {"label": "Win back", "when": "Days after a membership ended without renewal", "days": [7, 30],
                 "vars": ["name", "gym", "days", "code"], "coupon": True,
                 "default": "Hi {name}, we miss you at {gym}! Come back this week{offer}."},
    "welcome": {"label": "Welcome", "when": "The day after a member joins", "vars": ["name", "gym"], "on": False,
                "default": "Welcome to {gym}, {name}! Show your QR at the desk or scan the poster to check in. "
                           "See you at the gym 💪"},
}
VAR_RE = re.compile(r"\{([a-z_]+)\}")


def fill(text: str, values: dict) -> str:
    """Replace only known {placeholders}; anything else is left as typed (no str.format surprises)."""
    return VAR_RE.sub(lambda m: str(values[m.group(1)]) if m.group(1) in values else m.group(0), text)


def automation_rules(org: Organization) -> dict[str, dict]:
    saved = ((org.growth_settings or {}).get("automations") or {})
    out = {}
    for key, info in RULES.items():
        r = {"on": info.get("on", True), "text": "", **({"days": list(info["days"])} if "days" in info else {}),
             **({"coupon_code": ""} if info.get("coupon") else {})}
        r.update({k: v for k, v in (saved.get(key) or {}).items() if k in r})
        out[key] = r
    return out


def referral_settings(org: Organization) -> dict:
    s = {"reward_days": 7, "friend_offer": "Free trial session"}
    s.update({k: v for k, v in ((org.growth_settings or {}).get("referrals") or {}).items() if k in s})
    return s


def save_growth(org: Organization, section: str, value: dict) -> None:
    g = deepcopy(org.growth_settings or {})
    g[section] = value
    org.growth_settings = g  # reassign so SQLAlchemy sees the JSON change


# ---------------- coupons ----------------
class CouponError(ValueError):
    pass


def norm_code(code: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", (code or "").upper())[:20]


def coupon_discount(db: Session, org_id: int, code: str, plan_id: int | None, member_id: int | None,
                    price: Decimal, today: date | None = None) -> tuple[Coupon, Decimal]:
    """Check a code for this plan/member and return (coupon, discount in rupees). Raises CouponError."""
    today = today or date.today()
    c = db.scalar(select(Coupon).where(Coupon.org_id == org_id, Coupon.code == norm_code(code)))
    if not c or not c.is_active:
        raise CouponError("This coupon code doesn't exist")
    if c.valid_from and today < c.valid_from:
        raise CouponError(f"This coupon starts on {c.valid_from:%d %b %Y}")
    if c.valid_to and today > c.valid_to:
        raise CouponError("This coupon has expired")
    if c.max_uses is not None and c.used_count >= c.max_uses:
        raise CouponError("This coupon has been used up")
    if plan_id and c.plan_ids and plan_id not in c.plan_ids:
        raise CouponError("This coupon isn't valid for this plan")
    if member_id and c.once_per_member and db.scalar(select(CouponRedemption.id).where(
            CouponRedemption.coupon_id == c.id, CouponRedemption.member_id == member_id)):
        raise CouponError("This member has already used this coupon")
    if c.kind == "percent":
        d = (Decimal(price) * Decimal(c.value) / 100).quantize(Decimal("1"), ROUND_HALF_UP)
    else:
        d = Decimal(c.value)
    return c, min(d, Decimal(price))


def redeem(db: Session, c: Coupon, member_id: int, sub_id: int | None, amount: Decimal, user_id: int | None) -> None:
    """Count one use. The guarded UPDATE stops two desks from using the last coupon at the same time."""
    cond = [Coupon.id == c.id]
    if c.max_uses is not None:
        cond.append(Coupon.used_count < c.max_uses)
    if not db.execute(update(Coupon).where(*cond).values(used_count=Coupon.used_count + 1)).rowcount:
        raise CouponError("This coupon has just been used up")
    db.add(CouponRedemption(org_id=c.org_id, coupon_id=c.id, member_id=member_id, subscription_id=sub_id,
                            amount=amount, user_id=user_id))


def coupon_label(c: Coupon) -> str:
    v = f"{Decimal(c.value).normalize():f}"
    return f"{v}% off" if c.kind == "percent" else f"₹{v} off"


# ---------------- invite a friend ----------------
def find_referrer(db: Session, org_id: int, ref: str | None) -> Member | None:
    """`ref` is the member code on the invite link (M00012) or the full printed ID (POWERFIT-M00012)."""
    code = re.sub(r"[^A-Z0-9]", "", (ref or "").upper().split("-")[-1])[:20]
    if not code:
        return None
    return db.scalar(select(Member).where(Member.org_id == org_id, Member.member_code == code))


def reward_referrer(db: Session, org: Organization, lead: Lead, new_member: Member) -> ReferralReward | None:
    """The friend joined: give the member who invited them free days on their live membership."""
    if not lead.referred_by_member_id or lead.referred_by_member_id == new_member.id:
        return None
    if db.scalar(select(ReferralReward.id).where(ReferralReward.lead_id == lead.id)):
        return None
    days = int(referral_settings(org)["reward_days"])
    today = date.today()
    sub = db.scalar(select(MemberSubscription).where(
        MemberSubscription.member_id == lead.referred_by_member_id,
        MemberSubscription.status.in_([SubscriptionStatus.active, SubscriptionStatus.frozen]),
        MemberSubscription.end_date >= today).order_by(MemberSubscription.end_date.desc()).limit(1))
    r = ReferralReward(org_id=org.id, referrer_member_id=lead.referred_by_member_id, lead_id=lead.id,
                       new_member_id=new_member.id, reward_days=days if sub else 0,
                       subscription_id=sub.id if sub else None, status="given" if sub and days else "pending")
    if sub and days:
        sub.end_date = sub.end_date + timedelta(days=days)
    db.add(r)
    return r
