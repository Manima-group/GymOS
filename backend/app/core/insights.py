"""Owner insights: who needs a call today, members dropping off, money expected, last week in numbers.

Everything here is plain rules on the gym's own data (check-ins, memberships, payments, enquiries), so the
owner can see why a member is on a list. No hardware and no AI service needed. Used by the gym app
(modules/insights.py) and by the Monday report job (jobs/daily.py).
"""
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import checkin
from app.models import (
    Attendance, AuditLog, Lead, Member, MembershipPlan, MemberSubscription, Payment, RenewalRequest,
    SubscriptionStatus, TodoDone, User,
)

LIVE = (SubscriptionStatus.active, SubscriptionStatus.frozen)
LOOKBACK_DAYS = 42  # 6 weeks of visits
RECENT_DAYS = 14
DEFAULT_RENEWAL_RATE = 0.7



def _rs(x) -> str:
    """₹6,750 (paise shown only when there are any)."""
    v = float(x or 0)
    return f"₹{v:,.0f}" if v == int(v) else f"₹{v:,.2f}"

def local_today() -> date:
    return datetime.now(checkin.tz()).date()


def _local_date(dt: datetime) -> date:
    return dt.astimezone(checkin.tz()).date()


def _in_scope(col, branch_id: int | None):
    return True if branch_id is None else col == branch_id


# ---------------- visit patterns ----------------
@dataclass
class Habit:
    member_id: int
    usual_per_week: float  # weeks 3-6 back
    recent_per_week: float  # last 2 weeks
    last_visit: date | None
    visits_since_start: int

    @property
    def days_since(self) -> int | None:
        return None if self.last_visit is None else (local_today() - self.last_visit).days


def live_subs(db: Session, org_id: int, today: date, branch_id: int | None = None) -> list[MemberSubscription]:
    """The membership each member is on today (latest-ending running one)."""
    rows = db.scalars(select(MemberSubscription).where(
        MemberSubscription.org_id == org_id, MemberSubscription.status.in_(LIVE),
        MemberSubscription.start_date <= today, MemberSubscription.end_date >= today,
        _in_scope(MemberSubscription.branch_id, branch_id)).order_by(MemberSubscription.end_date))
    return list({s.member_id: s for s in rows}.values())


def habits(db: Session, org_id: int, subs: list[MemberSubscription], today: date) -> dict[int, Habit]:
    ids = [s.member_id for s in subs]
    if not ids:
        return {}
    since = datetime.combine(today - timedelta(days=LOOKBACK_DAYS), datetime.min.time(), tzinfo=checkin.tz())
    days: dict[int, set[date]] = defaultdict(set)
    for mid, at in db.execute(select(Attendance.member_id, Attendance.check_in_at).where(
            Attendance.org_id == org_id, Attendance.member_id.in_(ids), Attendance.check_in_at >= since)):
        days[mid].add(_local_date(at))
    last = dict(db.execute(select(Attendance.member_id, func.max(Attendance.check_in_at)).where(
        Attendance.org_id == org_id, Attendance.member_id.in_(ids)).group_by(Attendance.member_id)).all())
    out = {}
    for s in subs:
        d = days.get(s.member_id, set())
        recent = sum(1 for x in d if (today - x).days < RECENT_DAYS)
        usual = sum(1 for x in d if RECENT_DAYS <= (today - x).days < LOOKBACK_DAYS)
        lv = last.get(s.member_id)
        since_start = sum(1 for x in d if x >= s.start_date)
        out[s.member_id] = Habit(s.member_id, usual / 4, recent / 2, _local_date(lv) if lv else None, since_start)
    return out


def dropoff_reason(h: Habit, sub: MemberSubscription, today: date) -> str | None:
    """Why this member looks like they are slipping away, or None."""
    if sub.status == SubscriptionStatus.frozen:
        return None
    joined_days = (today - sub.start_date).days
    if h.last_visit is None or (h.visits_since_start == 0 and joined_days >= 7):
        if joined_days >= 7:
            return f"Hasn't come since joining {joined_days} days ago"
        return None
    if h.usual_per_week >= 2 and h.recent_per_week <= h.usual_per_week * 0.4:
        return f"Used to come {h.usual_per_week:.0f}× a week, {h.recent_per_week * 2:.0f} visit" \
               f"{'s' if h.recent_per_week * 2 != 1 else ''} in the last 2 weeks"
    if h.usual_per_week >= 1 and (h.days_since or 0) >= 10:
        return f"No visit for {h.days_since} days (usually {h.usual_per_week:.0f}× a week)"
    return None


def engagement(h: Habit | None, dropping: bool) -> str:
    """likely / unsure / at_risk to renew, from how recently they trained."""
    if h is None or dropping or h.days_since is None or h.days_since > 14:
        return "at_risk"
    return "likely" if h.days_since <= 7 else "unsure"


def dropoffs(db: Session, org_id: int, today: date, branch_id: int | None = None) -> list[dict]:
    subs = live_subs(db, org_id, today, branch_id)
    hs = habits(db, org_id, subs, today)
    members = {m.id: m for m in db.scalars(select(Member).where(Member.id.in_([s.member_id for s in subs])))} if subs else {}
    out = []
    for s in subs:
        h = hs.get(s.member_id)
        why = h and dropoff_reason(h, s, today)
        if why:
            m = members[s.member_id]
            out.append({"member_id": m.id, "name": m.full_name, "phone": m.phone, "code": m.member_code,
                        "reason": why, "last_visit": h.last_visit, "days_since": h.days_since,
                        "usual_per_week": round(h.usual_per_week, 1), "recent_per_week": round(h.recent_per_week, 1),
                        "plan": s.plan.name, "end_date": s.end_date, "days_left": (s.end_date - today).days,
                        "score": round(h.usual_per_week - h.recent_per_week + (h.days_since or 30) / 7, 2)})
    out.sort(key=lambda x: -x["score"])
    return out


# ---------------- renewal rate & forecast ----------------
def renewal_rate(db: Session, org_id: int, today: date) -> tuple[float, int]:
    """Share of memberships that ended in the last 180 days (more than 7 days ago) and were renewed."""
    ended = list(db.execute(select(MemberSubscription.id, MemberSubscription.member_id, MemberSubscription.end_date).where(
        MemberSubscription.org_id == org_id, MemberSubscription.end_date.between(today - timedelta(days=180),
                                                                                 today - timedelta(days=7)),
        MemberSubscription.status != SubscriptionStatus.cancelled)))
    if not ended:
        return DEFAULT_RENEWAL_RATE, 0
    renewed = 0
    for _, mid, end in ended:
        if db.scalar(select(MemberSubscription.id).where(
                MemberSubscription.member_id == mid, MemberSubscription.start_date > end - timedelta(days=7),
                MemberSubscription.start_date <= end + timedelta(days=30)).limit(1)):
            renewed += 1
    if len(ended) < 10:  # too few to trust: lean on the default
        return (renewed + DEFAULT_RENEWAL_RATE * 10) / (len(ended) + 10), len(ended)
    return renewed / len(ended), len(ended)


def _renewed(db: Session, sub: MemberSubscription) -> bool:
    return bool(db.scalar(select(MemberSubscription.id).where(
        MemberSubscription.member_id == sub.member_id, MemberSubscription.start_date > sub.end_date,
        MemberSubscription.status.in_(LIVE)).limit(1)))


def forecast(db: Session, org_id: int, today: date, days: int = 30, branch_id: int | None = None) -> dict:
    rate, sample = renewal_rate(db, org_id, today)
    weights = {"likely": min(0.95, rate * 1.25), "unsure": rate * 0.75, "at_risk": rate * 0.3}
    end = today + timedelta(days=days)
    ending = [s for s in db.scalars(select(MemberSubscription).where(
        MemberSubscription.org_id == org_id, MemberSubscription.status.in_(LIVE),
        MemberSubscription.end_date.between(today, end), _in_scope(MemberSubscription.branch_id, branch_id)))
        if not _renewed(db, s)]
    hs = habits(db, org_id, ending, today)
    buckets = {k: {"count": 0, "value": Decimal(0)} for k in weights}
    weeks = [{"week_start": today + timedelta(days=7 * i), "expected": Decimal(0), "count": 0}
             for i in range((days + 6) // 7)]
    members = {m.id: m for m in db.scalars(select(Member).where(Member.id.in_([s.member_id for s in ending])))} if ending else {}
    renewals = []
    for s in ending:
        h = hs.get(s.member_id)
        b = engagement(h, bool(h and dropoff_reason(h, s, today)))
        value = Decimal(s.plan.price)
        buckets[b]["count"] += 1
        buckets[b]["value"] += value
        w = weeks[min((s.end_date - today).days // 7, len(weeks) - 1)]
        w["expected"] += value * Decimal(str(round(weights[b], 3)))
        w["count"] += 1
        m = members[s.member_id]
        renewals.append({"member_id": m.id, "name": m.full_name, "phone": m.phone, "plan": s.plan.name,
                         "end_date": s.end_date, "value": value, "chance": b,
                         "last_visit": h.last_visit if h else None})
    expected_renewals = sum((buckets[k]["value"] * Decimal(str(round(weights[k], 3))) for k in buckets), Decimal(0))
    dues = list(db.scalars(select(MemberSubscription).where(
        MemberSubscription.org_id == org_id, MemberSubscription.status != SubscriptionStatus.cancelled,
        MemberSubscription.amount_due > 0, _in_scope(MemberSubscription.branch_id, branch_id))))
    dues_in_window = [d for d in dues if d.due_date <= end]
    overdue = sum((d.amount_due for d in dues_in_window if d.due_date < today), Decimal(0))
    due_soon = sum((d.amount_due for d in dues_in_window if d.due_date >= today), Decimal(0))
    last30 = db.scalar(select(func.coalesce(func.sum(Payment.net_amount), 0)).where(
        Payment.org_id == org_id, _in_scope(Payment.branch_id, branch_id),
        Payment.paid_at >= datetime.combine(today - timedelta(days=30), datetime.min.time(), tzinfo=checkin.tz()))) or 0
    q = Decimal("1")
    return {
        "days": days, "renewal_rate": round(rate, 3), "renewal_rate_sample": sample,
        "expected_total": (expected_renewals + due_soon + overdue * Decimal("0.6")).quantize(q),
        "expected_renewals": expected_renewals.quantize(q),
        "renewals_possible": sum((b["value"] for b in buckets.values()), Decimal(0)),
        "at_risk_value": buckets["at_risk"]["value"],
        "buckets": buckets, "dues_due_soon": due_soon, "dues_overdue": overdue,
        "collected_last_30": Decimal(last30),
        "weeks": [{**w, "expected": w["expected"].quantize(q)} for w in weeks],
        "renewals": sorted(renewals, key=lambda r: r["end_date"]),
    }


# ---------------- today's to-do ----------------
def _first(name: str) -> str:
    return name.split()[0]


def todo(db: Session, org, today: date, features: set[str], branch_id: int | None = None) -> list[dict]:
    org_id, gym = org.id, org.name
    done = {(k, r) for k, r in db.execute(select(TodoDone.kind, TodoDone.ref_id).where(
        TodoDone.org_id == org_id, TodoDone.day == today))}
    items: list[dict] = []

    def add(kind: str, ref_id: int, member: Member | None, priority: int, title: str, why: str, message: str,
            value=None, name=None, phone=None, href=None):
        if (kind, ref_id) in done:
            return
        items.append({"kind": kind, "ref_id": ref_id, "member_id": member.id if member else None,
                      "name": name or member.full_name, "phone": phone or member.phone, "title": title, "why": why,
                      "message": message, "value": value, "priority": priority,
                      "href": href or (f"/app/members/{member.id}" if member else None)})

    # 1. memberships ending in the next 3 days, not renewed
    for s, m in db.execute(select(MemberSubscription, Member).join(Member, Member.id == MemberSubscription.member_id).where(
            MemberSubscription.org_id == org_id, MemberSubscription.status.in_(LIVE),
            MemberSubscription.end_date.between(today, today + timedelta(days=3)),
            _in_scope(MemberSubscription.branch_id, branch_id))):
        if _renewed(db, s):
            continue
        when = "today" if s.end_date == today else f"on {s.end_date:%d %b}"
        add("renew", s.id, m, 1, "Renewal due", f"{s.plan.name} ends {when}",
            f"Hi {_first(m.full_name)}, your {s.plan.name} membership at {gym} ends {when}. Renew now to keep your "
            f"streak going! Reply here or pay at the desk.", value=s.plan.price)
    # 2. ended in the last 7 days and not back
    for s, m in db.execute(select(MemberSubscription, Member).join(Member, Member.id == MemberSubscription.member_id).where(
            MemberSubscription.org_id == org_id, MemberSubscription.status != SubscriptionStatus.cancelled,
            MemberSubscription.end_date.between(today - timedelta(days=7), today - timedelta(days=1)),
            _in_scope(MemberSubscription.branch_id, branch_id))):
        if _renewed(db, s) or db.scalar(select(MemberSubscription.id).where(
                MemberSubscription.member_id == m.id, MemberSubscription.status.in_(LIVE),
                MemberSubscription.end_date >= today).limit(1)):
            continue
        days = (today - s.end_date).days
        add("lapsed", s.id, m, 2, "Win back", f"{s.plan.name} ended {days} day{'s' if days != 1 else ''} ago",
            f"Hi {_first(m.full_name)}, we miss you at {gym}! Your membership ended on {s.end_date:%d %b}. "
            f"Come back this week and pick up where you left off.", value=s.plan.price)
    # 3. overdue balances
    for s, m in db.execute(select(MemberSubscription, Member).join(Member, Member.id == MemberSubscription.member_id).where(
            MemberSubscription.org_id == org_id, MemberSubscription.status != SubscriptionStatus.cancelled,
            MemberSubscription.amount_due > 0, _in_scope(MemberSubscription.branch_id, branch_id))):
        if s.due_date >= today:
            continue
        if "dues_tracking" not in features and (today - s.start_date).days < 7:
            continue
        late = (today - s.due_date).days
        add("dues", s.id, m, 1, "Collect dues", f"{_rs(s.amount_due)} due since {s.due_date:%d %b} ({late}d)",
            f"Hi {_first(m.full_name)}, {_rs(s.amount_due)} for your {gym} membership is pending since "
            f"{s.due_date:%d %b}. Please clear it at the desk or by UPI. Thank you!", value=s.amount_due)
    # 4. members slipping away
    for d in dropoffs(db, org_id, today, branch_id)[:15]:
        m = db.get(Member, d["member_id"])
        add("dropoff", m.id, m, 2, "Check in on them", d["reason"],
            f"Hi {_first(m.full_name)}, we haven't seen you at {gym} for a while. Everything okay? "
            f"Your trainer is ready when you are. 💪")
    # 5. enquiries to follow up
    if "crm" in features:
        for lead in db.scalars(select(Lead).where(Lead.org_id == org_id, Lead.follow_up_on <= today,
                                                  Lead.status.in_(["new", "contacted", "trial"]),
                                                  _in_scope(Lead.branch_id, branch_id))):
            add("lead", lead.id, None, 2, "Follow up enquiry",
                f"{lead.interest or 'Enquiry'} · follow-up {'today' if lead.follow_up_on == today else 'was ' + f'{lead.follow_up_on:%d %b}'}",
                f"Hi {_first(lead.full_name)}, thanks for your interest in {gym}! Would you like to come for a free "
                f"trial session this week?", name=lead.full_name, phone=lead.phone, href="/app/leads")
    # 5b. members who asked to renew from the member app
    if "member_engage" in features:
        rows = db.execute(select(RenewalRequest, Member, MembershipPlan)
                          .join(Member, Member.id == RenewalRequest.member_id)
                          .join(MembershipPlan, MembershipPlan.id == RenewalRequest.plan_id)
                          .where(RenewalRequest.org_id == org_id, RenewalRequest.status == "open",
                                 _in_scope(Member.home_branch_id, branch_id)))
        for r, m, p in rows:
            add("request", r.id, m, 1, "Wants to renew", f"Asked in the app for {p.name}",
                f"Hi {_first(m.full_name)}, thanks for renewing with {gym}! Your {p.name} plan is ready. "
                f"Pay at the desk on your next visit or by UPI.", value=p.price)
    # 6. birthdays
    for m in db.scalars(select(Member).where(
            Member.org_id == org_id, func.extract("month", Member.dob) == today.month,
            func.extract("day", Member.dob) == today.day, _in_scope(Member.home_branch_id, branch_id))):
        add("birthday", m.id, m, 3, "Birthday today", "Send a wish",
            f"Happy birthday {_first(m.full_name)}! 🎉 Wishing you a strong year ahead from all of us at {gym}.")
    items.sort(key=lambda x: (x["priority"], -(float(x["value"] or 0))))
    return items


# ---------------- last week in numbers ----------------
def week_report(db: Session, org_id: int, week_start: date) -> dict:
    """Mon-Sun week starting at week_start (IST), compared with the week before."""
    tz = checkin.tz()

    def rng(start: date, days: int = 7):
        a = datetime.combine(start, datetime.min.time(), tzinfo=tz)
        return a, a + timedelta(days=days)

    a, b = rng(week_start)
    pa, pb = rng(week_start - timedelta(days=7))
    fa, _ = rng(week_start - timedelta(days=28))

    def collected(x, y):
        return Decimal(db.scalar(select(func.coalesce(func.sum(Payment.net_amount), 0)).where(
            Payment.org_id == org_id, Payment.paid_at >= x, Payment.paid_at < y)) or 0)

    this, prev = collected(a, b), collected(pa, pb)
    avg4 = collected(fa, a) / 4
    checkins = list(db.scalars(select(Attendance.check_in_at).where(
        Attendance.org_id == org_id, Attendance.member_id.is_not(None), Attendance.check_in_at >= a,
        Attendance.check_in_at < b)))
    hours = Counter(t.astimezone(tz).hour for t in checkins)
    busiest = hours.most_common(1)[0][0] if hours else None
    new_subs = list(db.scalars(select(MemberSubscription).where(
        MemberSubscription.org_id == org_id, MemberSubscription.created_at >= a, MemberSubscription.created_at < b,
        MemberSubscription.change_kind.is_(None))))
    renewals = new_members = 0
    for s in new_subs:
        earlier = db.scalar(select(MemberSubscription.id).where(
            MemberSubscription.member_id == s.member_id, MemberSubscription.id != s.id,
            MemberSubscription.created_at < s.created_at).limit(1))
        renewals += bool(earlier)
        new_members += not earlier
    top_plan = Counter(s.plan.name for s in new_subs).most_common(1)
    anomalies = []
    for uid, n in db.execute(select(AuditLog.user_id, func.count()).where(
            AuditLog.org_id == org_id, AuditLog.action.in_(["payment.void", "payment.refund"]),
            AuditLog.created_at >= a, AuditLog.created_at < b).group_by(AuditLog.user_id)):
        if n >= 3:
            u = db.get(User, uid) if uid else None
            anomalies.append(f"{n} payments cancelled or refunded by {u.full_name if u else 'someone'}")
    if avg4 > 0 and this < avg4 * Decimal("0.7"):
        anomalies.append(f"Collections were {int((1 - this / avg4) * 100)}% below your 4-week average")
    today = week_start + timedelta(days=7)
    drops = dropoffs(db, org_id, today)
    overdue = sum((s.amount_due for s in db.scalars(select(MemberSubscription).where(
        MemberSubscription.org_id == org_id, MemberSubscription.status != SubscriptionStatus.cancelled,
        MemberSubscription.amount_due > 0)) if s.due_date < today), Decimal(0))
    change = None if prev == 0 else round(float((this - prev) / prev) * 100)
    return {"week_start": week_start, "week_end": week_start + timedelta(days=6), "collected": this,
            "collected_prev": prev, "collected_change_pct": change, "checkins": len(checkins),
            "busiest_hour": busiest, "new_members": new_members, "renewals": renewals,
            "top_plan": top_plan[0][0] if top_plan else None, "dropping_off": len(drops),
            "overdue": overdue, "anomalies": anomalies}


def hour_label(h: int | None) -> str:
    if h is None:
        return ""
    def f(x): return f"{(x % 12) or 12} {'AM' if x < 12 else 'PM'}"
    return f"{f(h)}–{f((h + 1) % 24)}"


def report_text(r: dict) -> str:
    """One WhatsApp-sized paragraph."""
    ch = r["collected_change_pct"]
    trend = "" if ch is None else f" ({'▲' if ch >= 0 else '▼'}{abs(ch)}% vs the week before)"
    parts = [f"₹{int(r['collected']):,} collected{trend}", f"{r['checkins']} check-ins",
             f"{r['new_members']} new members", f"{r['renewals']} renewals"]
    text = ", ".join(parts) + "."
    if r["busiest_hour"] is not None:
        text += f" Busiest {hour_label(r['busiest_hour'])}."
    if r["dropping_off"] or r["overdue"]:
        text += f" To act on: {r['dropping_off']} members dropping off, ₹{int(r['overdue']):,} overdue."
    for a in r["anomalies"]:
        text += f" ⚠ {a}."
    return text


def last_week_start(today: date) -> date:
    return today - timedelta(days=today.weekday() + 7)

