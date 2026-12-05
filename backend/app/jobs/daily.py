"""Scheduled jobs. Run with cron (e.g. hourly) — no Redis/Celery needed for the MVP:

    python -m app.jobs.daily            # all jobs
    python -m app.jobs.daily dispatch   # only send queued notifications
    python -m app.jobs.daily quality    # only check the WhatsApp number's quality rating (also part of 'all')

All reminders use dedupe keys, so running the job many times a day is safe (idempotent).
"""
import logging
import sys
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import extract, func, select, update
from sqlalchemy.orm import Session

from app.core import checkin, growth, ratelimit
from app.core import message_safety as safety
from app.core.config import get_settings
from app.core.db import SessionLocal
from app.core.entitlements import enabled_features, org_is_operational
from app.models import (
    Attendance, CheckinAttempt, Coupon, Member, MemberStatus, MemberSubscription, Organization, OrgStatus, OrgUser, Payment, PtSubscription, StaffRole,
    SubscriptionStatus,
)
from app.modules.notify import dispatch_queued, free_text_ok, queue

log = logging.getLogger("gymos.jobs")
RENEWAL_DAYS = (7, 3, 1)
INACTIVE_DAYS = 10


def member_channels(feats: set[str]) -> list[str]:
    chans = [c for c, f in (("whatsapp", "reminders_whatsapp"), ("sms", "reminders_sms")) if f in feats]
    return chans[:1] or (["email"] if "reminders_email" in feats else [])


def _send_member(db, org, m: Member, feats, template, payload, key):
    for ch in member_channels(feats):
        to = m.email if ch == "email" else m.phone
        if to:
            queue(db, org_id=org.id, member_id=m.id, channel=ch, recipient=to, template=template,
                  payload={"name": m.full_name.split()[0], "gym": org.name, **payload}, dedupe_key=f"{key}:{ch}")


def auto_unfreeze(db: Session, today: date) -> int:
    """Frozen memberships resume by themselves once the plan's freeze allowance is used up, so a member
    nobody remembers to unfreeze doesn't stay frozen (and un-expirable) forever."""
    count = 0
    for s in db.scalars(select(MemberSubscription).where(MemberSubscription.status == SubscriptionStatus.frozen)):
        allowed = max(s.plan.max_freeze_days - s.freeze_days_used, 0)
        frozen_from = s.frozen_from or today
        if (today - frozen_from).days >= allowed:
            s.end_date += timedelta(days=allowed)
            s.freeze_days_used += allowed
            s.status, s.frozen_from = SubscriptionStatus.active, None
            count += 1
    return count


def expire_subscriptions(db: Session, today: date) -> int:
    rows = list(db.scalars(select(MemberSubscription).where(
        MemberSubscription.status == SubscriptionStatus.active, MemberSubscription.end_date < today)))
    for s in rows:
        s.status = SubscriptionStatus.expired
    # PT packages past their validity
    db.execute(update(PtSubscription).where(PtSubscription.status == "active", PtSubscription.end_date < today)
               .values(status="expired"))
    return len(rows)


class _Rules:
    """Which automatic messages go out and in what words. Without the message_automation feature every
    built-in reminder is on with the standard wording (the behaviour before the feature existed)."""

    def __init__(self, db: Session, org: Organization, feats: set[str]):
        self.db, self.org, self.feats = db, org, feats
        self.custom = "message_automation" in feats
        self.rules = growth.automation_rules(org) if self.custom else {}
        self._checked: dict[str, bool] = {}

    def on(self, rule: str) -> bool:
        if not self.custom:
            return rule not in ("win_back", "welcome")  # new rules only exist with the feature
        return bool(self.rules[rule]["on"])

    def days(self, rule: str, default):
        return self.rules[rule].get("days") or default if self.custom else default

    def _own_words_ok(self, rule: str, text: str, channel: str) -> bool:
        """Shared-number safety: the gym's wording only while it passes the filter, the gym is within its daily
        limit and nothing is paused; otherwise the standard approved wording goes out instead."""
        if channel not in safety.PAID_CHANNELS:
            return True
        if rule not in self._checked:
            problems = safety.check_text(self.db, self.org, text)
            if problems:
                safety.log_block(self.db, self.org, user_id=None, channel=channel, source=f"automation:{rule}",
                                 text=text, reasons=problems)
            self._checked[rule] = not problems
        if not self._checked[rule]:
            return False
        try:
            safety.check_send(self.db, self.org, 1, bulk=False)
        except safety.MessageRefused:
            return False
        return True

    def send(self, rule: str, m: Member, template: str, payload: dict, key: str) -> None:
        if not self.on(rule):
            return
        text = self.rules.get(rule, {}).get("text") if self.custom else ""
        chans = member_channels(self.feats)
        if text and chans and free_text_ok(chans[0]) and self._own_words_ok(rule, text, chans[0]):
            values = {"name": m.full_name.split()[0], "gym": self.org.name, **{k: str(v) for k, v in payload.items()}}
            _send_member(self.db, self.org, m, self.feats, "gym_message", {"text": growth.fill(text, values)}, key)
        else:
            _send_member(self.db, self.org, m, self.feats, template, payload, key)


def member_reminders(db: Session, org: Organization, today: date) -> None:
    feats = enabled_features(db, org)
    if not member_channels(feats):
        return
    rules = _Rules(db, org, feats)
    live = [SubscriptionStatus.active, SubscriptionStatus.frozen]
    # renewal due
    for days in rules.days("renewal", RENEWAL_DAYS) if rules.on("renewal") else ():
        target = today + timedelta(days=days)
        for s, m in db.execute(select(MemberSubscription, Member).join(Member).where(
                MemberSubscription.org_id == org.id, MemberSubscription.status.in_(live),
                MemberSubscription.end_date == target)):
            renewed = db.scalar(select(MemberSubscription.id).where(
                MemberSubscription.member_id == m.id, MemberSubscription.start_date > s.end_date,
                MemberSubscription.status.in_(live)))
            if not renewed:
                rules.send("renewal", m, "renewal_due", {"plan": s.plan.name, "end_date": f"{s.end_date:%d %b}"},
                           f"renew:{s.id}:{days}")
    # just expired (yesterday)
    for s, m in db.execute(select(MemberSubscription, Member).join(Member).where(
            MemberSubscription.org_id == org.id, MemberSubscription.end_date == today - timedelta(days=1))):
        rules.send("expired", m, "membership_expired", {"end_date": f"{s.end_date:%d %b}"}, f"expired:{s.id}")
    # dues pending (weekly, Mondays)
    if today.weekday() == 0:
        for s, m in db.execute(select(MemberSubscription, Member).join(Member).where(
                MemberSubscription.org_id == org.id, MemberSubscription.status.in_(live),
                MemberSubscription.amount_due > 0)):
            rules.send("dues", m, "dues_pending", {"amount": str(s.amount_due)}, f"dues:{s.id}:{today}")
    # part payments with a due date (dues_tracking): 2 days before, and the day after it is missed
    if "dues_tracking" in feats:
        for s, m in db.execute(select(MemberSubscription, Member).join(Member).where(
                MemberSubscription.org_id == org.id, MemberSubscription.status.in_(live),
                MemberSubscription.amount_due > 0,
                MemberSubscription.balance_due_on.in_([today + timedelta(days=2), today - timedelta(days=1)]))):
            when = "soon" if s.balance_due_on > today else "missed"
            rules.send("dues", m, "dues_pending", {"amount": str(s.amount_due)},
                       f"due-{when}:{s.id}:{s.balance_due_on}")
    # birthdays
    for m in db.scalars(select(Member).where(Member.org_id == org.id, extract("month", Member.dob) == today.month,
                                             extract("day", Member.dob) == today.day)):
        rules.send("birthday", m, "birthday", {}, f"bday:{m.id}:{today.year}")
    # inactive members with a live membership
    inactive_days = min(rules.days("inactive", [INACTIVE_DAYS]))
    cutoff = datetime.combine(today - timedelta(days=inactive_days), datetime.min.time())
    last_visit = select(Attendance.member_id, func.max(Attendance.check_in_at).label("last")).where(
        Attendance.org_id == org.id, Attendance.member_id.is_not(None)).group_by(Attendance.member_id).subquery()
    for m, last in db.execute(select(Member, last_visit.c.last).join(last_visit, last_visit.c.member_id == Member.id)
                              .where(last_visit.c.last < cutoff)
                              .where(Member.id.in_(select(MemberSubscription.member_id).where(
                                  MemberSubscription.org_id == org.id, MemberSubscription.status == SubscriptionStatus.active,
                                  MemberSubscription.end_date >= today)))):
        days = (today - last.date()).days
        rules.send("inactive", m, "inactive", {"days": days}, f"inactive:{m.id}:{last.date()}")
    win_back_and_welcome(db, org, rules, today)


def win_back_and_welcome(db: Session, org: Organization, rules: "_Rules", today: date) -> None:
    """Win back: N days after a member's last membership ended without a renewal (optional coupon).
    Welcome: the day after a member joins."""
    live = [SubscriptionStatus.active, SubscriptionStatus.frozen]
    if rules.on("win_back"):
        code = rules.rules["win_back"].get("coupon_code") or ""
        coupon = db.scalar(select(Coupon).where(Coupon.org_id == org.id, Coupon.code == code,
                                                Coupon.is_active.is_(True))) if code else None
        if coupon and coupon.valid_to and coupon.valid_to < today:
            coupon = None
        offer = f". Use code {coupon.code} for {growth.coupon_label(coupon)} when you renew" if coupon else ""
        for days in rules.days("win_back", [7, 30]):
            ended = today - timedelta(days=days)
            latest = select(MemberSubscription.member_id, func.max(MemberSubscription.end_date).label("end")).where(
                MemberSubscription.org_id == org.id, MemberSubscription.status != SubscriptionStatus.cancelled
            ).group_by(MemberSubscription.member_id).subquery()
            for m in db.scalars(select(Member).join(latest, latest.c.member_id == Member.id).where(
                    Member.org_id == org.id, Member.status == MemberStatus.active, latest.c.end == ended)):
                if db.scalar(select(MemberSubscription.id).where(MemberSubscription.member_id == m.id,
                                                                 MemberSubscription.status.in_(live),
                                                                 MemberSubscription.end_date >= today)):
                    continue
                rules.send("win_back", m, "win_back", {"days": days, "offer": offer,
                                                       "code": coupon.code if coupon else ""},
                           f"winback:{m.id}:{ended}:{days}")
    if rules.on("welcome"):
        for m in db.scalars(select(Member).where(Member.org_id == org.id, Member.status == MemberStatus.active,
                                                 Member.joined_on == today - timedelta(days=1))):
            rules.send("welcome", m, "welcome", {}, f"welcome:{m.id}")


def owner_summary(db: Session, org: Organization, today: date) -> None:
    start = datetime.combine(today, datetime.min.time())
    checkins = db.scalar(select(func.count()).select_from(Attendance).where(
        Attendance.org_id == org.id, Attendance.member_id.is_not(None), Attendance.check_in_at >= start)) or 0
    revenue = db.scalar(select(func.coalesce(func.sum(Payment.net_amount), 0)).where(
        Payment.org_id == org.id, Payment.paid_at >= start)) or 0
    expiring = db.scalar(select(func.count()).select_from(MemberSubscription).where(
        MemberSubscription.org_id == org.id, MemberSubscription.status == SubscriptionStatus.active,
        MemberSubscription.end_date.between(today, today + timedelta(days=7)))) or 0
    for ou in db.scalars(select(OrgUser).where(OrgUser.org_id == org.id, OrgUser.role == StaffRole.owner)):
        if ou.user.email:
            queue(db, org_id=org.id, channel="email", recipient=ou.user.email, template="owner_daily_summary",
                  payload={"gym": org.name, "checkins": checkins, "revenue": str(revenue), "expiring": expiring},
                  dedupe_key=f"owner_summary:{org.id}:{today}")


REASON_WORDS = {"too_far": "too far", "location_denied": "location denied", "location_inaccurate": "location inaccurate",
                "outside_hours": "outside hours", "membership_inactive": "membership inactive",
                "wrong_branch": "wrong branch", "not_a_member": "not a member", "qr_expired": "QR expired"}


def checkin_digest_counts(db: Session, org_id: int, start: datetime, end: datetime) -> dict:
    """Last week's check-in numbers for one gym (repeat scans of members already checked in are not refusals)."""
    in_week = [CheckinAttempt.org_id == org_id, CheckinAttempt.created_at >= start, CheckinAttempt.created_at < end]
    refused = [*in_week, CheckinAttempt.status == "refused", CheckinAttempt.reason != "duplicate"]
    suspicious = [*in_week, CheckinAttempt.status == "accepted", func.json_array_length(CheckinAttempt.flags) > 0]
    checkins = db.scalar(select(func.count()).select_from(Attendance).where(
        Attendance.org_id == org_id, Attendance.member_id.is_not(None),
        Attendance.check_in_at >= start, Attendance.check_in_at < end)) or 0
    by_reason = db.execute(select(CheckinAttempt.reason, func.count()).where(*refused)
                           .group_by(CheckinAttempt.reason).order_by(func.count().desc(), CheckinAttempt.reason)).all()
    n_suspicious = db.scalar(select(func.count()).select_from(CheckinAttempt).where(*suspicious)) or 0
    review = set(db.scalars(select(CheckinAttempt.member_id).where(*suspicious, CheckinAttempt.member_id.is_not(None))))
    review |= set(db.scalars(select(CheckinAttempt.member_id).where(*refused, CheckinAttempt.member_id.is_not(None))
                             .group_by(CheckinAttempt.member_id).having(func.count() >= checkin.MANY_REFUSALS)))
    return {"checkins": checkins, "refused": sum(c for _, c in by_reason), "by_reason": dict(by_reason),
            "suspicious": n_suspicious, "members_to_review": len(review)}


def weekly_checkin_digest(db: Session, org: Organization, now: datetime) -> bool:
    """Mondays from 9:00 AM IST: last week's refused and suspicious check-ins, to every owner by email (the
    channel owner summaries already use). Gyms with nothing to report get nothing. One send per owner per
    week however often the job runs (dedupe key)."""
    tz = checkin.tz()
    local = now.astimezone(tz)
    if local.weekday() != 0 or local.hour < 9:
        return False
    end = datetime.combine(local.date(), datetime.min.time(), tzinfo=tz)
    start = end - timedelta(days=7)
    c = checkin_digest_counts(db, org.id, start, end)
    if not c["refused"] and not c["suspicious"]:
        return False
    parts = ", ".join(f"{n} {REASON_WORDS.get(r, r)}" for r, n in c["by_reason"].items())
    summary = f"Last week: {c['checkins']} check-ins, {c['refused']} refused" + (f" ({parts})" if parts else "")
    if c["suspicious"]:
        summary += f", {c['suspicious']} suspicious"
    summary += f", {c['members_to_review']} member{'s' if c['members_to_review'] != 1 else ''} to review"
    week_to = (end - timedelta(days=1)).date()
    url = (f"{get_settings().public_base_url}/app/checkin-review?from={start.date()}&to={week_to}")
    sent = False
    for ou in db.scalars(select(OrgUser).where(OrgUser.org_id == org.id, OrgUser.role == StaffRole.owner,
                                              OrgUser.is_active.is_(True))):
        if ou.user.email:
            sent |= queue(db, org_id=org.id, channel="email", recipient=ou.user.email,
                          template="owner_checkin_digest",
                          payload={"gym": org.name, "summary": summary, "url": url, **c},
                          dedupe_key=f"checkin_digest:{org.id}:{start.date()}:{ou.user_id}")
    return sent


def weekly_owner_report(db: Session, org: Organization, now: datetime) -> bool:
    """Mondays from 9:00 AM IST (feature owner_insights): last week in numbers to every owner, by email, and
    by WhatsApp when the gym has WhatsApp reminders. One send per owner, channel and week (dedupe key)."""
    from app.core import insights
    local = now.astimezone(checkin.tz())
    if local.weekday() != 0 or local.hour < 9:
        return False
    feats = enabled_features(db, org)
    if "owner_insights" not in feats:
        return False
    start = insights.last_week_start(local.date())
    r = insights.week_report(db, org.id, start)
    payload = {"gym": org.name, "summary": insights.report_text(r),
               "url": f"{get_settings().public_base_url}/app/insights"}
    sent = False
    for ou in db.scalars(select(OrgUser).where(OrgUser.org_id == org.id, OrgUser.role == StaffRole.owner,
                                              OrgUser.is_active.is_(True))):
        targets = [("email", ou.user.email)]
        if "reminders_whatsapp" in feats:
            targets.append(("whatsapp", ou.user.phone))
        for ch, to in targets:
            if to:
                sent |= queue(db, org_id=org.id, channel=ch, recipient=to, template="owner_weekly_report",
                              payload=payload, dedupe_key=f"weekly_report:{org.id}:{start}:{ou.user_id}:{ch}")
    return sent


def streak_nudges(db: Session, org: Organization, now: datetime) -> int:
    """Saturdays from 9 AM (feature member_engage): members one or two workouts short of keeping their weekly
    streak get a friendly reminder. Once per member per week."""
    from app.core import engage
    local = now.astimezone(checkin.tz())
    if local.weekday() != 5 or local.hour < 9:
        return 0
    feats = enabled_features(db, org)
    if "member_engage" not in feats:
        return 0
    today, week = local.date(), engage.week_start(local.date())
    live = select(MemberSubscription.member_id).where(
        MemberSubscription.org_id == org.id, MemberSubscription.status == SubscriptionStatus.active,
        MemberSubscription.start_date <= today, MemberSubscription.end_date >= today)
    count = 0
    for m in db.scalars(select(Member).where(Member.org_id == org.id, Member.id.in_(live))):
        s = engage.stats(db, m, today)
        need = s.goal - s.this_week
        if s.streak < 2 or need < 1 or need > s.weeks_left_days:
            continue
        text = (f"{need} more workout{'s' if need > 1 else ''} this weekend keeps your {s.streak}-week streak "
                f"going. See you at the gym! 🔥")
        _send_member(db, org, m, feats, "streak_nudge", {"text": text}, f"streak:{m.id}:{week}")
        count += 1
    return count


def saas_lifecycle(db: Session, org: Organization, today: date) -> None:
    """Manima's recurring revenue engine: trial end, renewal reminders, grace period, suspension."""
    grace = get_settings().grace_days
    owner_email = org.email
    p = org.plan
    amount = p.price_yearly if org.billing_cycle == "yearly" else p.price_monthly
    if org.status == OrgStatus.trial and org.trial_ends_at:
        if org.trial_ends_at < today:
            org.status = OrgStatus.suspended
        elif (org.trial_ends_at - today).days in (3, 1) and owner_email:
            queue(db, org_id=None, channel="email", recipient=owner_email, template="saas_renewal_due",
                  payload={"plan": p.name, "gym": org.name, "date": f"{org.trial_ends_at:%d %b}", "amount": str(amount)},
                  dedupe_key=f"saas_trial:{org.id}:{org.trial_ends_at}:{(org.trial_ends_at - today).days}")
    elif org.status in (OrgStatus.active, OrgStatus.past_due) and org.subscription_ends_at:
        end = org.subscription_ends_at
        if end < today - timedelta(days=grace):
            org.status = OrgStatus.suspended
            if owner_email:
                queue(db, org_id=None, channel="email", recipient=owner_email, template="saas_suspended",
                      payload={"gym": org.name}, dedupe_key=f"saas_susp:{org.id}:{end}")
        elif end < today:
            org.status = OrgStatus.past_due
        elif (end - today).days in (7, 3, 1) and owner_email:
            queue(db, org_id=None, channel="email", recipient=owner_email, template="saas_renewal_due",
                  payload={"plan": p.name, "gym": org.name, "date": f"{end:%d %b}", "amount": str(amount)},
                  dedupe_key=f"saas_renew:{org.id}:{end}:{(end - today).days}")


def run_all(db: Session, today: date | None = None, send_summary: bool | None = None,
            now: datetime | None = None) -> dict:
    today = today or date.today()
    now = now or datetime.now(timezone.utc)
    if send_summary is None:  # owners get the summary once, in the evening (IST)
        send_summary = datetime.now(ZoneInfo("Asia/Kolkata")).hour >= 21
    safety.check_whatsapp_quality(db)  # before sending, so a bad rating pauses gym-written messages first
    unfrozen = auto_unfreeze(db, today)
    expired = expire_subscriptions(db, today)
    orgs = list(db.scalars(select(Organization)))
    for org in orgs:
        saas_lifecycle(db, org, today)
        if org_is_operational(org):
            member_reminders(db, org, today)
            if send_summary:
                owner_summary(db, org, today)
            weekly_checkin_digest(db, org, now)
            weekly_owner_report(db, org, now)
            streak_nudges(db, org, now)
    db.commit()
    sent = dispatch_queued(db)
    ratelimit.cleanup()
    return {"expired_subscriptions": expired, "auto_unfrozen": unfrozen, "orgs": len(orgs), **sent}


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    with SessionLocal() as session:
        if len(sys.argv) > 1 and sys.argv[1] == "dispatch":
            print(dispatch_queued(session))
        elif len(sys.argv) > 1 and sys.argv[1] == "quality":
            print(safety.check_whatsapp_quality(session))
            session.commit()
        else:
            print(run_all(session))
