"""Member app pack (opt-in member_engage): streaks, milestones, crowd, nudges, today's workout, renew in app."""
from datetime import date, datetime, timedelta, timezone

import pytest
from conftest import API, Api, signup
from test_integrations import FakeHttp, _paid_event, _sign  # noqa: F401  (fixtures below reuse them)

from app.core import checkin, engage, insights
from app.core.config import get_settings
from app.core.db import SessionLocal
from app.integrations import razorpay
from app.jobs.daily import streak_nudges
from app.models import Attendance, Member, Notification, Organization


def _enable(admin, owner, *keys):
    for k in keys:
        assert admin.put(f"/platform/tenants/{owner.org_id}/features/{k}", {"enabled": True}).status_code == 200


def _login(client, phone) -> Api:
    otp = client.post(API + "/auth/otp/request", json={"phone": phone}).json()["dev_otp"]
    api = Api(client)
    api.token = client.post(API + "/auth/otp/verify", json={"phone": phone, "code": otp}).json()["access_token"]
    return api


@pytest.fixture
def gym(client, admin):
    owner = signup(client, plan="plus")
    _enable(admin, owner, "member_engage", "owner_insights")
    owner.plan = owner.get("/membership-plans").json()[0]
    owner.branch = owner.get("/branches").json()[0]
    m = owner.post("/members", {"full_name": "Ravi Teja", "phone": "9811100001"}).json()
    owner.post(f"/members/{m['id']}/subscriptions", {"plan_id": owner.plan["id"], "payment": {"amount": 1}})
    owner.member = m
    owner.app = _login(client, "9811100001")
    return owner


def _visits(gym, member_id, days: list[date], hour=7):
    with SessionLocal() as db:
        for d in days:
            at = datetime.combine(d, datetime.min.time(), tzinfo=checkin.tz()).replace(hour=hour)
            db.add(Attendance(org_id=gym.org_id, branch_id=gym.branch["id"], member_id=member_id,
                              check_in_at=at.astimezone(timezone.utc), method="qr_location"))
        db.commit()


def _weeks(today: date, weeks: int, per_week: int) -> list[date]:
    """per_week visits (Mon, Tue, ...) in each of the `weeks` full weeks before this one."""
    ws = engage.week_start(today)
    return [ws - timedelta(days=7 * w) + timedelta(days=i) for w in range(1, weeks + 1) for i in range(per_week)]


def test_off_by_default(client):
    owner = signup(client, plan="premium")
    assert owner.post("/members", {"full_name": "Asha Rani", "phone": "9811100009"}).status_code == 201
    assert _login(client, "9811100009").get("/me/boost").json() == []
    assert owner.get("/renewal-requests").status_code == 402


def test_streak_milestones_and_nudges(gym):
    today = insights.local_today()
    _visits(gym, gym.member["id"], _weeks(today, 5, 3))
    b = gym.app.get("/me/boost").json()[0]
    assert b["streak"]["current"] == 5 and b["streak"]["best"] == 5 and b["streak"]["goal"] == 3
    assert b["totals"]["visits"] == 15
    keys = {m["key"] for m in b["milestones"]}
    assert {"visits_1", "visits_10", "streak_4"} <= keys and "visits_25" not in keys
    assert any(n["kind"] == "streak" for n in b["nudges"]) or b["streak"]["this_week"] >= 3
    # a harder goal breaks the streak
    r = gym.app.put("/me/goal", {"member_id": gym.member["id"], "weekly_goal": 4})
    assert r.status_code == 200 and r.json()["current"] == 0
    assert gym.app.put("/me/goal", {"member_id": gym.member["id"], "weekly_goal": 9}).status_code == 422


def test_goal_only_for_own_membership(client, gym):
    stranger = signup(client, gym="Iron", email="i@i.in", phone="9000000009")
    assert stranger.put("/me/goal", {"member_id": gym.member["id"], "weekly_goal": 2}).status_code == 404


def test_streak_math():
    today = date(2026, 12, 10)  # Thursday
    ws = engage.week_start(today)
    per = {ws - timedelta(days=7): 3, ws - timedelta(days=14): 3, ws - timedelta(days=21): 1, ws: 3}
    from collections import Counter
    cur, best = engage._streaks(Counter(per), 3, ws)
    assert (cur, best) == (3, 3)
    per[ws] = 1  # this week still open: last week's run still counts
    cur, _ = engage._streaks(Counter(per), 3, ws)
    assert cur == 2


def test_crowd_level(gym):
    now = datetime.now(timezone.utc)
    local = now.astimezone(checkin.tz())
    past = [local.date() - timedelta(days=7 * w) for w in (1, 2, 3, 4)]
    with SessionLocal() as db:
        for d in past:
            for i in range(4):
                at = datetime.combine(d, datetime.min.time(), tzinfo=checkin.tz()).replace(hour=19, minute=i * 10)
                db.add(Attendance(org_id=gym.org_id, branch_id=gym.branch["id"], member_id=gym.member["id"],
                                  check_in_at=at.astimezone(timezone.utc), method="qr_location"))
        db.commit()
        c = engage.crowd(db, gym.branch["id"], now)
    assert c["has_history"] and c["busy_hour"] == 19 and c["inside"] == 0 and c["level"] == "quiet"
    assert next(h for h in c["hours"] if h["hour"] == 19)["avg"] == 4


def test_checkin_celebrates_first_workout(client, gym):
    gym.put(f"/branches/{gym.branch['id']}/checkin-settings",
            {"checkin_location_required": False, "checkin_radius_m": 150, "checkin_min_gap_hours": 4})
    r = gym.app.post("/me/checkin", {"branch_code": gym.branch["code"]})
    assert r.status_code == 200, r.text
    assert r.json()["celebrate"] and "first workout" in r.json()["celebrate"].lower()


def test_todays_workout_moves_on_with_visits(client, admin, gym):
    _enable(admin, gym, "workouts")
    gym.post("/workout-templates/starter")
    tpl = gym.get("/workout-templates", params={"kind": "workout"}).json()[0]
    assert gym.post(f"/members/{gym.member['id']}/plans", {"template_id": tpl["id"]}).status_code == 201
    w1 = gym.app.get("/me/boost").json()[0]["workout"]
    assert w1 and w1["day_index"] == 0 and w1["items"]
    with SessionLocal() as db:  # plan started last week; one visit since
        from app.models import MemberPlan
        db.query(MemberPlan).update({"start_date": insights.local_today() - timedelta(days=7)})
        db.commit()
    _visits(gym, gym.member["id"], [insights.local_today() - timedelta(days=1)])
    w2 = gym.app.get("/me/boost").json()[0]["workout"]
    assert w2["day_index"] == 1 % w2["day_count"]


def test_renew_request_without_online_payments(gym):
    b = gym.app.get("/me/boost").json()[0]
    assert b["renew"]["plans"] and b["renew"]["pay_online"] is False
    plan = b["renew"]["plans"][-1]
    r = gym.app.post("/me/renew", {"member_id": gym.member["id"], "plan_id": plan["id"]})
    assert r.status_code == 201 and r.json()["mode"] == "request"
    again = gym.app.post("/me/renew", {"member_id": gym.member["id"], "plan_id": plan["id"]}).json()
    assert again["request"]["id"] == r.json()["request"]["id"]  # one open request per member
    reqs = gym.get("/renewal-requests").json()
    assert len(reqs) == 1 and reqs[0]["name"] == "Ravi Teja"
    todo = gym.get("/insights/today").json()
    assert any(x["kind"] == "request" for x in todo["items"])
    assert gym.post(f"/renewal-requests/{reqs[0]['id']}/close", {"status": "done"}).status_code == 200
    assert gym.get("/renewal-requests").json() == []
    assert gym.app.get("/me/boost").json()[0]["renew"]["requested"] is None


@pytest.fixture
def rzp(monkeypatch):
    counter = {"n": 0}

    def respond(url, kw):
        counter["n"] += 1
        return {"id": f"plink_r{counter['n']}", "short_url": f"https://rzp.io/r/{counter['n']}", "status": "created"}
    fake = FakeHttp(respond)
    monkeypatch.setattr(razorpay, "httpx", fake)
    return fake


def test_renew_and_pay_online_creates_membership(client, admin, gym, rzp, monkeypatch):
    monkeypatch.setattr(get_settings(), "secrets_key", "test-secrets-key-0123456789")
    _enable(admin, gym, "online_payments")
    assert gym.put("/integrations/razorpay", {"key_id": "rzp_test_abcdef123", "key_secret": "secret123",
                                              "webhook_secret": "whsec1"}).status_code == 200
    b = gym.app.get("/me/boost").json()[0]
    assert b["renew"]["pay_online"] is True
    plan = b["renew"]["plans"][0]
    r = gym.app.post("/me/renew", {"member_id": gym.member["id"], "plan_id": plan["id"]})
    assert r.status_code == 201 and r.json()["mode"] == "pay", r.text
    link = r.json()["link"]
    assert gym.app.post("/me/renew", {"member_id": gym.member["id"], "plan_id": plan["id"]}).json()["link"]["id"] == link["id"]
    paise = int(round(float(plan["price"]) * 100))
    body = _paid_event("plink_r1", paise, pay_id="pay_r1")
    url = f"{API}/webhooks/razorpay/gym/{gym.org_id}"
    res = client.post(url, content=body, headers={"X-Razorpay-Signature": _sign(body, "whsec1")})
    assert res.status_code == 200 and res.json()["payment"]["method"] == "online", res.text
    upcoming = gym.app.get("/me/boost").json()[0]["renew"]["upcoming"]
    assert upcoming and upcoming["amount_due"] == 0 and upcoming["plan_id"] == plan["id"]
    # retried webhook: still one new membership
    client.post(url, content=body, headers={"X-Razorpay-Signature": _sign(body, "whsec1")})
    subs = gym.get(f"/members/{gym.member['id']}").json()["subscriptions"]
    assert len(subs) == 2


def test_saturday_streak_nudge(gym, db):
    today = insights.local_today()
    saturday = engage.week_start(today) + timedelta(days=5)
    if saturday < today:
        saturday += timedelta(days=7)
    _visits(gym, gym.member["id"], _weeks(saturday, 3, 3) + [engage.week_start(saturday)])
    org = db.get(Organization, gym.org_id)
    sat_10am = datetime.combine(saturday, datetime.min.time(), tzinfo=checkin.tz()).replace(hour=10)
    with SessionLocal() as x:
        m = x.get(Member, gym.member["id"])
        assert engage.stats(x, m, saturday).this_week == 1
    assert streak_nudges(db, org, sat_10am) == 1
    db.commit()
    assert streak_nudges(db, org, sat_10am - timedelta(days=1)) == 0  # Friday: nothing
    n = db.query(Notification).filter(Notification.template == "streak_nudge").all()
    assert n and "3-week streak" in n[0].payload["text"]
