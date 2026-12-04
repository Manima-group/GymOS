"""Owner insights: today's to-do, drop-off alerts, money forecast and the Monday report (opt-in owner_insights)."""
from datetime import datetime, timedelta, timezone

import pytest
from conftest import signup

from app.core import checkin, insights
from app.core.db import SessionLocal
from app.jobs.daily import weekly_owner_report
from app.models import Attendance, Lead, MemberSubscription, Notification, Organization


def _enable(admin, owner, *keys):
    for k in keys:
        assert admin.put(f"/platform/tenants/{owner.org_id}/features/{k}", {"enabled": True}).status_code == 200


@pytest.fixture
def gym(client, admin):
    owner = signup(client, plan="plus")
    _enable(admin, owner, "owner_insights", "dues_tracking")
    owner.plan = owner.get("/membership-plans").json()[0]
    owner.branch = owner.get("/branches").json()[0]
    return owner


def _member(gym, phone, name="Anil Reddy", paid=None, **kw):
    m = gym.post("/members", {"full_name": name, "phone": phone, **kw}).json()
    body = {"plan_id": gym.plan["id"]}
    if paid is not None:
        body["payment"] = {"amount": paid}
    s = gym.post(f"/members/{m['id']}/subscriptions", body).json()["subscription"]
    return m, s


def _visits(gym, member_id, days_ago: list[int]):
    with SessionLocal() as db:
        for d in days_ago:
            at = datetime.now(checkin.tz()).replace(hour=7) - timedelta(days=d)
            db.add(Attendance(org_id=gym.org_id, branch_id=gym.branch["id"], member_id=member_id,
                              check_in_at=at.astimezone(timezone.utc), method="qr_location"))
        db.commit()


def _sub(sub_id, **kw):
    with SessionLocal() as db:
        s = db.get(MemberSubscription, sub_id)
        for k, v in kw.items():
            setattr(s, k, v)
        db.commit()


def test_off_by_default(client):
    owner = signup(client, plan="premium")
    assert owner.get("/insights/today").status_code == 402


def test_dropoff_detects_regular_who_stopped(gym):
    regular, s1 = _member(gym, "9811100001", "Ravi Teja", paid=1000)
    steady, s2 = _member(gym, "9811100002", "Sita Devi", paid=1000)
    ghost, s3 = _member(gym, "9811100003", "Kiran Babu", paid=1000)
    today = insights.local_today()
    for sid in (s1["id"], s2["id"], s3["id"]):
        _sub(sid, start_date=today - timedelta(days=40), end_date=today + timedelta(days=50))
    _visits(gym, regular["id"], [15, 16, 18, 19, 22, 23, 25, 26, 29, 30, 32, 33, 12])  # ~3/week, then 1 in 2 weeks
    _visits(gym, steady["id"], [1, 3, 5, 8, 10, 12, 15, 17, 19, 22, 24, 26, 29, 31, 33])
    r = gym.get("/insights/dropoffs").json()
    names = [x["name"] for x in r["items"]]
    assert "Ravi Teja" in names and "Kiran Babu" in names and "Sita Devi" not in names
    ravi = next(x for x in r["items"] if x["name"] == "Ravi Teja")
    assert "Used to come" in ravi["reason"] and ravi["whatsapp_url"].startswith("https://wa.me/91")
    assert "since joining" in next(x for x in r["items"] if x["name"] == "Kiran Babu")["reason"]


def test_today_list_has_renewals_dues_leads_and_mark_done(gym):
    today = insights.local_today()
    a, sa = _member(gym, "9811100001", "Anil Reddy", paid=1000)
    _sub(sa["id"], end_date=today + timedelta(days=2))
    b, sb = _member(gym, "9811100002", "Bhavana Rao", paid=200)
    _sub(sb["id"], balance_due_on=today - timedelta(days=4))
    c, sc = _member(gym, "9811100003", "Chandu", paid=1000)
    _sub(sc["id"], start_date=today - timedelta(days=40), end_date=today - timedelta(days=3), status="expired")
    with SessionLocal() as db:
        db.add(Lead(org_id=gym.org_id, branch_id=gym.branch["id"], full_name="Lalitha", phone="9811100099",
                    follow_up_on=today, interest="Weight loss"))
        db.commit()
    r = gym.get("/insights/today").json()
    kinds = {(x["kind"], x["name"]) for x in r["items"]}
    assert ("renew", "Anil Reddy") in kinds and ("dues", "Bhavana Rao") in kinds
    assert ("lapsed", "Chandu") in kinds and ("lead", "Lalitha") in kinds
    first = r["items"][0]
    assert first["whatsapp_url"] and first["message"]
    dues = next(x for x in r["items"] if x["kind"] == "dues")
    assert "₹800" in dues["why"]
    assert gym.post("/insights/today/done", {"kind": "dues", "ref_id": dues["ref_id"]}).status_code == 200
    r2 = gym.get("/insights/today").json()
    assert all(x["kind"] != "dues" for x in r2["items"]) and r2["done_today"] == 1
    gym.delete("/insights/today/done", params={"kind": "dues", "ref_id": dues["ref_id"]})
    assert any(x["kind"] == "dues" for x in gym.get("/insights/today").json()["items"])


def test_forecast_buckets_by_recent_visits(gym):
    today = insights.local_today()
    a, sa = _member(gym, "9811100001", "Active Anil", paid=1000)
    b, sb = _member(gym, "9811100002", "Busy Bhavana", paid=1000)
    _sub(sa["id"], end_date=today + timedelta(days=5))
    _sub(sb["id"], end_date=today + timedelta(days=12))
    _visits(gym, a["id"], [1, 3])
    f = gym.get("/insights/forecast").json()
    assert f["buckets"]["likely"]["count"] == 1 and f["buckets"]["at_risk"]["count"] == 1
    assert f["renewals_possible"] == 2000 and 0 < f["expected_renewals"] < 2000
    assert {r["chance"] for r in f["renewals"]} == {"likely", "at_risk"}
    assert len(f["weeks"]) == 5


def test_weekly_report_and_monday_send(gym, db):
    m, s = _member(gym, "9811100001", paid=1000)
    today = insights.local_today()
    week = insights.last_week_start(today)
    with SessionLocal() as x:  # move the payment and a check-in into last week
        from app.models import Payment
        p = x.query(Payment).first()
        p.paid_at = datetime.combine(week + timedelta(days=2), datetime.min.time(), tzinfo=checkin.tz()) + timedelta(hours=10)
        x.commit()
    _visits(gym, m["id"], [(today - week).days - 1])
    r = gym.get("/insights/weekly").json()
    assert r["collected"] == 1000 and r["checkins"] == 1 and "₹1,000 collected" in r["text"]
    monday = datetime.combine(today + timedelta(days=(7 - today.weekday()) % 7), datetime.min.time(),
                              tzinfo=checkin.tz()).replace(hour=9, minute=30)
    org = db.get(Organization, gym.org_id)
    assert weekly_owner_report(db, org, monday)
    db.commit()
    assert not weekly_owner_report(db, org, monday)  # once per week
    n = db.query(Notification).filter(Notification.template == "owner_weekly_report").all()
    assert len(n) == 1 and n[0].channel == "email"
    assert not weekly_owner_report(db, org, monday - timedelta(days=1))  # Sunday: nothing


def test_report_text_flags_anomalies():
    r = {"collected": 5000, "collected_change_pct": -40, "checkins": 50, "new_members": 1, "renewals": 2,
         "busiest_hour": 18, "dropping_off": 3, "overdue": 1200, "anomalies": ["4 payments cancelled or refunded by Desk"]}
    t = insights.report_text(r)
    assert "▼40%" in t and "6 PM–7 PM" in t and "3 members dropping off" in t and "⚠" in t
