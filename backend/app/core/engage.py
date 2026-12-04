"""Member motivation (feature member_engage): weekly streaks, milestones, how busy the gym is,
smart nudges and today's workout. Everything is worked out from check-ins the gym already records."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import checkin
from app.models import Attendance, Member, MemberPlan, MemberSubscription

VISIT_MILESTONES = [1, 10, 25, 50, 100, 200, 365, 500, 1000]
STREAK_MILESTONES = [2, 4, 8, 12, 26, 52]
CROWD_WINDOW = timedelta(minutes=90)  # someone who checked in within 90 minutes is probably still training
DEFAULT_GOAL = 3


def week_start(d: date) -> date:
    return d - timedelta(days=d.weekday())


def visit_days(db: Session, member_id: int, since: date | None = None) -> list[date]:
    """Distinct local days with a check-in, oldest first."""
    q = select(Attendance.check_in_at).where(Attendance.member_id == member_id)
    if since:
        q = q.where(Attendance.check_in_at >= datetime.combine(since, datetime.min.time(), tzinfo=checkin.tz()))
    zone = checkin.tz()
    return sorted({t.astimezone(zone).date() for t in db.scalars(q)})


@dataclass
class Stats:
    goal: int
    total: int
    this_week: int
    week_days: list[bool]  # Mon..Sun of this week
    streak: int  # weeks in a row that met the goal (this week counts once it is met)
    best_streak: int
    month: int
    last_visit: date | None
    days_since: int | None
    weeks_left_days: int  # days left in this week including today
    milestones: list[dict] = field(default_factory=list)
    next_milestone: dict | None = None


def _streaks(per_week: Counter, goal: int, this_week: date) -> tuple[int, int]:
    best = run = 0
    if per_week:
        w = min(per_week)
        while w <= this_week:
            if per_week.get(w, 0) >= goal:
                run += 1
                best = max(best, run)
            elif w != this_week:
                run = 0
            w += timedelta(days=7)
    # current: count back from this week (or last week while this week is still open)
    cur, w = 0, this_week if per_week.get(this_week, 0) >= goal else this_week - timedelta(days=7)
    while per_week.get(w, 0) >= goal:
        cur += 1
        w -= timedelta(days=7)
    return cur, max(best, cur)


def stats(db: Session, member: Member, today: date) -> Stats:
    goal = member.weekly_goal or DEFAULT_GOAL
    days = visit_days(db, member.id)
    per_week = Counter(week_start(d) for d in days)
    ws = week_start(today)
    cur, best = _streaks(per_week, goal, ws)
    last = days[-1] if days else None
    s = Stats(goal=goal, total=len(days), this_week=per_week.get(ws, 0),
              week_days=[(ws + timedelta(days=i)) in set(days) for i in range(7)],
              streak=cur, best_streak=best, month=sum(1 for d in days if (d.year, d.month) == (today.year, today.month)),
              last_visit=last, days_since=(today - last).days if last else None, weeks_left_days=7 - today.weekday())
    s.milestones = milestones(s)
    s.next_milestone = next_milestone(s)
    return s


def milestones(s: Stats) -> list[dict]:
    out = [{"key": f"visits_{n}", "kind": "visits", "value": n, "title": _visit_title(n)}
           for n in VISIT_MILESTONES if s.total >= n]
    out += [{"key": f"streak_{n}", "kind": "streak", "value": n, "title": f"{n}-week streak"}
            for n in STREAK_MILESTONES if s.best_streak >= n]
    return out


def _visit_title(n: int) -> str:
    return "First workout" if n == 1 else f"{n} workouts"


def next_milestone(s: Stats) -> dict | None:
    nv = next((n for n in VISIT_MILESTONES if n > s.total), None)
    ns = next((n for n in STREAK_MILESTONES if n > s.streak), None)
    options = []
    if nv:
        options.append({"kind": "visits", "value": nv, "title": _visit_title(nv), "have": s.total,
                        "left": nv - s.total, "progress": round(s.total / nv, 3)})
    if ns:
        options.append({"kind": "streak", "value": ns, "title": f"{ns}-week streak", "have": s.streak,
                        "left": ns - s.streak, "progress": round(s.streak / ns, 3)})
    return max(options, key=lambda o: o["progress"]) if options else None


def celebration(before: Stats, after: Stats) -> str | None:
    """Shown on the check-in screen when this visit earned something."""
    new = {m["key"] for m in after.milestones} - {m["key"] for m in before.milestones}
    visit = [m for m in after.milestones if m["key"] in new and m["kind"] == "visits"]
    streak = [m for m in after.milestones if m["key"] in new and m["kind"] == "streak"]
    if visit:
        n = visit[-1]["value"]
        return "Your first workout here. Welcome to the club!" if n == 1 else f"That's {n} workouts! 🎉"
    if streak:
        return f"{streak[-1]['value']}-week streak unlocked! 🔥"
    if after.this_week == after.goal and before.this_week < after.goal:
        return f"Weekly goal done: {after.goal} workouts this week. 🔥 {after.streak}-week streak"
    return None


# ---------------- how busy is the gym ----------------
def crowd(db: Session, branch_id: int, now: datetime, weeks: int = 4) -> dict:
    zone = checkin.tz()
    local = now.astimezone(zone)
    inside = db.scalar(select(func.count()).select_from(Attendance).where(
        Attendance.branch_id == branch_id, Attendance.member_id.is_not(None),
        Attendance.check_in_at > now - CROWD_WINDOW, Attendance.check_in_at <= now)) or 0
    since = datetime.combine(local.date() - timedelta(days=7 * weeks), datetime.min.time(), tzinfo=zone)
    rows = db.scalars(select(Attendance.check_in_at).where(
        Attendance.branch_id == branch_id, Attendance.member_id.is_not(None), Attendance.check_in_at >= since,
        Attendance.check_in_at < datetime.combine(local.date(), datetime.min.time(), tzinfo=zone)))
    counts: Counter = Counter()
    for t in rows:
        lt = t.astimezone(zone)
        if lt.weekday() == local.weekday():
            counts[lt.hour] += 1
    hours = [{"hour": h, "avg": round(counts.get(h, 0) / weeks, 1)} for h in range(5, 23)]
    peak = max((x["avg"] for x in hours), default=0)
    # people inside right now vs. this weekday's busiest hour (1.5 hours of arrivals ≈ the crowd)
    ref = max(peak * 1.5, 1)
    ratio = inside / ref
    level = "quiet" if ratio < 0.35 else "moderate" if ratio < 0.7 else "busy"
    later = [x for x in hours if x["hour"] > local.hour and x["avg"] > 0]
    quiet = min(later, key=lambda x: (x["avg"], x["hour"])) if later else None
    busy = max(hours, key=lambda x: x["avg"]) if peak else None
    return {"inside": inside, "level": level, "hours": hours, "now_hour": local.hour,
            "quiet_hour": quiet["hour"] if quiet else None, "busy_hour": busy["hour"] if busy else None,
            "has_history": peak > 0}


# ---------------- nudges ----------------
def nudges(s: Stats, sub: MemberSubscription | None, today: date) -> list[dict]:
    out: list[dict] = []
    if sub and sub.amount_due > 0 and sub.due_date and sub.due_date <= today + timedelta(days=3):
        late = sub.due_date < today
        out.append({"kind": "dues", "tone": "red" if late else "amber",
                    "text": f"₹{float(sub.amount_due):,.0f} {'was due' if late else 'is due'} on {sub.due_date:%d %b}."})
    if sub and 0 <= (sub.end_date - today).days <= 7:
        d = (sub.end_date - today).days
        out.append({"kind": "renew", "tone": "amber",
                    "text": "Your membership ends today. Renew to keep going." if d == 0 else
                    f"Your membership ends in {d} day{'s' if d != 1 else ''}. Renew now so you don't miss a day."})
    need = s.goal - s.this_week
    if need > 0 and s.streak >= 1 and need <= s.weeks_left_days:
        out.append({"kind": "streak", "tone": "brand",
                    "text": f"{need} more workout{'s' if need > 1 else ''} this week keeps your {s.streak}-week streak alive."})
    elif need > 0 and need > s.weeks_left_days and s.streak >= 1:
        out.append({"kind": "streak", "tone": "slate",
                    "text": "This week's goal is out of reach. A fresh streak starts on Monday."})
    if s.days_since is not None and s.days_since >= 5:
        out.append({"kind": "comeback", "tone": "amber",
                    "text": f"It's been {s.days_since} days. Even a 20-minute session today counts."})
    nm = s.next_milestone
    if nm and nm["kind"] == "visits" and nm["left"] <= 2:
        out.append({"kind": "milestone", "tone": "green",
                    "text": f"{nm['left']} more workout{'s' if nm['left'] > 1 else ''} to reach {nm['title']}."})
    return out


# ---------------- today's workout ----------------
def todays_workout(db: Session, member: Member, today: date) -> dict | None:
    """The next day of the member's workout plan, moving on one day per gym visit since the plan started."""
    plan = db.scalar(select(MemberPlan).where(MemberPlan.member_id == member.id, MemberPlan.kind == "workout",
                                              MemberPlan.is_active.is_(True)).order_by(MemberPlan.id.desc()))
    days = (plan.content or {}).get("days") if plan else None
    if not plan or not days:
        return None
    done = [d for d in visit_days(db, member.id, plan.start_date) if d < today]
    i = len(done) % len(days)
    day = days[i]
    return {"plan_id": plan.id, "plan_title": plan.title, "day_index": i, "day_count": len(days),
            "title": day.get("title") or f"Day {i + 1}", "items": day.get("items") or []}


def utc_now() -> datetime:
    return datetime.now(timezone.utc)
