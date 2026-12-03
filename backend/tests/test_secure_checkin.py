"""Secure QR check-in: printed poster + phone location + one check-in per gap, and the owner's review."""
import io
import threading
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from conftest import API, Api, signup
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import select, text

from app.core import checkin
from app.core.db import Base, SessionLocal
from app.jobs.daily import run_all
from app.main import app
from app.models import Attendance, CheckinAttempt, Notification

IST = ZoneInfo("Asia/Kolkata")
GYM_LAT, GYM_LNG = 17.4948, 78.3996  # Kukatpally
M_PER_DEG = 111_195  # metres per degree of latitude


def north(metres: float) -> float:
    return GYM_LAT + metres / M_PER_DEG


def _member_login(client, phone) -> Api:
    otp = client.post(API + "/auth/otp/request", json={"phone": phone}).json()["dev_otp"]
    api = Api(client)
    api.token = client.post(API + "/auth/otp/verify", json={"phone": phone, "code": otp}).json()["access_token"]
    return api


def _settings(owner: Api, branch_id: int, **kw):
    body = {"latitude": GYM_LAT, "longitude": GYM_LNG, "checkin_radius_m": 150, "checkin_min_gap_hours": 4,
            "checkin_location_required": True, **kw}
    return owner.put(f"/branches/{branch_id}/checkin-settings", body)


def _add_member(owner: Api, phone: str, name: str = "Anil Reddy", subscribe=True, **kw) -> dict:
    m = owner.post("/members", {"full_name": name, "phone": phone, **kw})
    assert m.status_code == 201, m.text
    m = m.json()
    if subscribe:
        plan = owner.get("/membership-plans").json()[0]
        assert owner.post(f"/members/{m['id']}/subscriptions", {"plan_id": plan["id"]}).status_code == 201
    return m


@pytest.fixture
def gym(client):
    owner = signup(client, plan="plus")
    owner.branch = owner.get("/branches").json()[0]
    assert _settings(owner, owner.branch["id"]).status_code == 200
    return owner


@pytest.fixture
def member(client, gym):
    gym.member = _add_member(gym, "9777700001")
    return _member_login(client, "9777700001")


def scan(member: Api, gym: Api, metres=20.0, accuracy=15.0, **kw):
    body = {"branch_code": gym.branch["code"], "latitude": north(metres), "longitude": GYM_LNG, "accuracy": accuracy}
    return member.post("/me/checkin", {**body, **kw})


def attempts(org_id=None) -> list[CheckinAttempt]:
    with SessionLocal() as db:
        q = select(CheckinAttempt).order_by(CheckinAttempt.id)
        if org_id:
            q = q.where(CheckinAttempt.org_id == org_id)
        return list(db.scalars(q))


def attendance(org_id) -> list[Attendance]:
    with SessionLocal() as db:
        return list(db.scalars(select(Attendance).where(Attendance.org_id == org_id, Attendance.member_id.is_not(None))))


# ---------------- accept ----------------
def test_accept_inside_radius_active_membership_inside_hours(gym, member):
    now = datetime.now(IST)
    hours = {"slots": [[(now - timedelta(hours=1)).strftime("%H:%M"), (now + timedelta(hours=1)).strftime("%H:%M")]]}
    assert _settings(gym, gym.branch["id"], opening_hours=hours).status_code == 200
    r = scan(member, gym, metres=40)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "accepted" and body["duplicate"] is False
    assert body["message"] == "Welcome, Anil!"
    [a] = attempts(gym.org_id)
    assert (a.status, a.reason, a.source, a.flags) == ("accepted", None, "qr_location", [])
    assert 35 <= a.distance_m <= 45 and a.accuracy_m == 15 and a.member_id == gym.member["id"]
    assert a.ip and a.user_agent is not None
    [att] = attendance(gym.org_id)
    assert att.method == "qr_location" and not att.flags and a.attendance_id == att.id


# ---------------- refuse ----------------
def _refused(r, reason, status=403):
    assert r.status_code == status, r.text
    d = r.json()["detail"]
    assert d["code"] == reason and d["status"] == "refused" and d["message"]
    return d


def test_refuse_too_far_with_rough_distance(gym, member):
    d = _refused(scan(member, gym, metres=4200), "too_far")
    assert "4.2 km" in d["message"]
    [a] = attempts(gym.org_id)
    assert (a.status, a.reason) == ("refused", "too_far") and 4150 <= a.distance_m <= 4250
    assert attendance(gym.org_id) == []


def test_refuse_location_denied(gym, member):
    _refused(member.post("/me/checkin", {"branch_code": gym.branch["code"]}), "location_denied")
    assert attempts(gym.org_id)[0].reason == "location_denied" and attendance(gym.org_id) == []


def test_refuse_inaccurate_location(gym, member):
    d = _refused(scan(member, gym, metres=10, accuracy=800), "location_inaccurate")
    assert d["message"] == "Turn on GPS / precise location and try again."
    # accuracy is added to the radius but capped at 100 m: 230 m away with 400 m accuracy is still too far
    _refused(scan(member, gym, metres=260, accuracy=400), "too_far")
    assert scan(member, gym, metres=240, accuracy=400).status_code == 200  # 150 + 100 = 250 m allowance


def test_refuse_outside_hours(gym, member):
    now = datetime.now(IST)
    hours = {"slots": [[(now + timedelta(hours=2)).strftime("%H:%M"), (now + timedelta(hours=3)).strftime("%H:%M")]]}
    assert _settings(gym, gym.branch["id"], opening_hours=hours).status_code == 200
    d = _refused(scan(member, gym), "outside_hours")
    assert "opening hours" in d["message"]
    # 20 minutes before opening is fine (30 minute grace)
    hours = {"slots": [[(now + timedelta(minutes=20)).strftime("%H:%M"), (now + timedelta(hours=3)).strftime("%H:%M")]]}
    assert _settings(gym, gym.branch["id"], opening_hours=hours).status_code == 200
    assert scan(member, gym).status_code == 200


def test_refuse_inactive_membership(client, gym):
    _add_member(gym, "9777700002", subscribe=False)
    m = _member_login(client, "9777700002")
    _refused(scan(m, gym), "membership_inactive", status=402)
    assert attempts(gym.org_id)[0].reason == "membership_inactive" and attendance(gym.org_id) == []


def test_refuse_not_a_member_of_this_gym(client, gym):
    other = signup(client, gym="Iron House", email="o@iron.in", phone="9000000009", plan="plus")
    _add_member(other, "9777700003", name="Other Gym Member")
    m = _member_login(client, "9777700003")
    _refused(scan(m, gym), "not_a_member")
    [a] = attempts(gym.org_id)
    assert a.member_id is None and a.user_id is not None
    assert attendance(gym.org_id) == [] and attendance(other.org_id) == [] and attempts(other.org_id) == []


def test_refuse_wrong_branch(client, gym):
    annex = gym.post("/branches", {"name": "Annex", "area": "Ameerpet"})
    assert annex.status_code == 201
    m_home = _add_member(gym, "9777700004")  # home branch = main
    m = _member_login(client, "9777700004")
    gym.branch = annex.json()  # scan the annex poster
    _refused(scan(m, gym), "wrong_branch")
    # an all-branch membership is fine anywhere in the gym (annex has no coordinates yet)
    gym.patch(f"/members/{m_home['id']}", {"all_branch_access": True})
    r = scan(m, gym)
    assert r.status_code == 200 and attempts(gym.org_id)[-1].flags == ["no_branch_location"]


def test_unknown_branch_code_is_404(member):
    r = member.post("/me/checkin", {"branch_code": "ZZZZZZ", "latitude": GYM_LAT, "longitude": GYM_LNG})
    assert r.status_code == 404 and attempts() == []


# ---------------- duplicates ----------------
def test_duplicate_within_gap_returns_existing(gym, member):
    first = scan(member, gym).json()
    r = scan(member, gym)
    assert r.status_code == 200
    body = r.json()
    assert body["duplicate"] is True and body["attendance_id"] == first["attendance_id"]
    assert body["message"].startswith("You already checked in at ") and ("AM" in body["message"] or "PM" in body["message"])
    assert len(attendance(gym.org_id)) == 1
    assert [(a.status, a.reason) for a in attempts(gym.org_id)] == [("accepted", None), ("refused", "duplicate")]
    # once the gap has passed, a new check-in is allowed
    with SessionLocal() as db:
        db.execute(text("UPDATE attendance SET check_in_at = check_in_at - interval '5 hours'"))
        db.commit()
    assert scan(member, gym).json()["duplicate"] is False and len(attendance(gym.org_id)) == 2


def test_concurrent_double_tap_creates_one_checkin(gym, member):
    barrier = threading.Barrier(4)
    results = []

    def tap():
        c = Api(TestClient(app))
        c.token = member.token
        barrier.wait()
        results.append(scan(c, gym))

    threads = [threading.Thread(target=tap) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert all(r.status_code == 200 for r in results), [r.text for r in results]
    assert sum(not r.json()["duplicate"] for r in results) == 1
    assert len(attendance(gym.org_id)) == 1
    assert len([a for a in attempts(gym.org_id) if a.status == "accepted"]) == 1


def test_desk_checkin_counts_for_the_gap_and_is_recorded_as_manual(gym, member):
    r = gym.post("/attendance/checkin", {"member_id": gym.member["id"]})
    assert r.status_code == 200
    [att] = attendance(gym.org_id)
    assert att.method == "manual" and att.recorded_by is not None
    [a] = attempts(gym.org_id)
    assert (a.source, a.status, a.user_id) == ("manual", "accepted", att.recorded_by)
    assert scan(member, gym).json()["duplicate"] is True


# ---------------- flags ----------------
def test_branch_without_coordinates_accepts_with_flag(client):
    owner = signup(client, plan="plus")
    _add_member(owner, "9777700005")
    m = _member_login(client, "9777700005")
    code = owner.get("/branches").json()[0]["code"]
    assert client.get(API + f"/public/branches/{code}").json()["location_check"] is False
    r = m.post("/me/checkin", {"branch_code": code})  # no location needed
    assert r.status_code == 200
    assert attempts(owner.org_id)[0].flags == ["no_branch_location"]
    assert attendance(owner.org_id)[0].flags == ["no_branch_location"]


def test_flag_near_edge(gym, member):
    assert scan(member, gym, metres=130, accuracy=10).status_code == 200  # > 80% of 150 m
    assert attempts(gym.org_id)[0].flags == ["near_edge"]


def test_flag_low_accuracy(gym, member):
    assert scan(member, gym, metres=20, accuracy=300).status_code == 200
    assert attempts(gym.org_id)[0].flags == ["low_accuracy"]


def test_flag_many_refusals(gym, member):
    for _ in range(3):
        _refused(scan(member, gym, metres=3000), "too_far")
    assert scan(member, gym, metres=20).status_code == 200
    assert attempts(gym.org_id)[-1].flags == ["many_refusals"]
    assert attendance(gym.org_id)[0].flags == ["many_refusals"]


def test_location_not_required_switch(gym, member):
    assert _settings(gym, gym.branch["id"], checkin_location_required=False).status_code == 200
    assert member.post("/me/checkin", {"branch_code": gym.branch["code"]}).status_code == 200


# ---------------- privacy ----------------
def test_raw_coordinates_are_never_stored(gym, member):
    lat, lng = 17.49512345, 78.39967891
    scan(member, gym, latitude=lat, longitude=lng, accuracy=12.5)  # accepted
    with SessionLocal() as db:
        db.execute(text("UPDATE attendance SET check_in_at = check_in_at - interval '5 hours'"))
        db.commit()
    scan(member, gym, latitude=lat + 0.05, longitude=lng, accuracy=12.5)  # refused, too far
    assert len(attempts(gym.org_id)) == 2
    cols = {c.name for c in CheckinAttempt.__table__.columns}
    assert not cols & {"latitude", "longitude", "lat", "lng"}
    with SessionLocal() as db:
        for table in Base.metadata.sorted_tables:
            for row in db.execute(select(table)).all():
                dump = repr(tuple(row))
                for needle in ("17.4951", "17.5451", "78.39967"):
                    assert needle not in dump, (table.name, dump[:200])


# ---------------- rate limit ----------------
def test_checkin_is_rate_limited_per_user(gym, member):
    codes = [scan(member, gym, metres=5000).status_code for _ in range(11)]
    assert codes[:10] == [403] * 10 and codes[10] == 429


# ---------------- settings: who and what ----------------
def test_settings_validation_is_422(gym):
    bid = gym.branch["id"]
    bad = [{"latitude": 91}, {"latitude": -91}, {"longitude": 181}, {"longitude": -180.5},
           {"checkin_radius_m": 49}, {"checkin_radius_m": 1001}, {"checkin_min_gap_hours": 0},
           {"checkin_min_gap_hours": 25}, {"latitude": None}, {"latitude": 0, "longitude": 0},
           {"opening_hours": {"slots": [["25:00", "22:00"]]}}, {"opening_hours": {"slots": [["05:00", "05:00"]]}},
           {"opening_hours": {"slots": []}}, {"opening_hours": {"slots": [["05:00", "22:00"]], "closed_days": [7]}},
           {"checkin_radius_m": "lots"}]
    for b in bad:
        r = _settings(gym, bid, **b)
        assert r.status_code == 422, (b, r.status_code, r.text)
    for b in ({"latitude": 95}, {"longitude": 200}, {"checkin_radius_m": 20}):
        assert gym.patch(f"/branches/{bid}", b).status_code == 422, b
    assert gym.post("/me/checkin", {"branch_code": gym.branch["code"], "latitude": 120}).status_code == 422
    ok = _settings(gym, bid, checkin_radius_m=200, checkin_min_gap_hours=6,
                   opening_hours={"slots": [["05:00", "11:00"], ["16:00", "22:00"]], "closed_days": [6]})
    assert ok.status_code == 200, ok.text
    b = ok.json()
    assert b["checkin_radius_m"] == 200 and b["checkin_min_gap_hours"] == 6 and b["has_location"]
    assert b["opening_hours_text"] == "5:00 AM to 11:00 AM, 4:00 PM to 10:00 PM (closed Sunday)"


def _staff(client, owner: Api, role: str, phone: str, branch_id=None) -> Api:
    r = owner.post("/staff", {"full_name": f"{role} person", "phone": phone, "password": "StaffPass123",
                              "role": role, "branch_id": branch_id})
    assert r.status_code == 201, r.text
    api = Api(client).login(phone, "StaffPass123")
    api.org_id = owner.org_id
    return api


def test_only_owner_and_manager_change_settings_and_see_review(client, gym, member):
    bid = gym.branch["id"]
    scan(member, gym, metres=4000)
    manager = _staff(client, gym, "manager", "9666600001")
    assert _settings(manager, bid, checkin_radius_m=300).status_code == 200
    assert manager.get("/checkins/review").status_code == 200
    for role, phone in (("front_desk", "9666600002"), ("trainer", "9666600003"), ("accountant", "9666600004")):
        s = _staff(client, gym, role, phone, branch_id=bid)
        assert _settings(s, bid).status_code == 403, role
        assert s.get("/checkins/review").status_code == 403, role
        assert s.get("/exports/checkin-review.xlsx").status_code == 403, role


def test_review_summary_table_and_masking(client, gym, member):
    for _ in range(3):
        scan(member, gym, metres=4000)
    member.post("/me/checkin", {"branch_code": gym.branch["code"]})  # location denied
    scan(member, gym, metres=20)  # accepted, many_refusals
    scan(member, gym, metres=20)  # duplicate
    r = gym.get("/checkins/review")
    assert r.status_code == 200
    data = r.json()
    s = data["summary"]
    assert (s["accepted"], s["refused"], s["repeat_scans"], s["suspicious"]) == (1, 4, 1, 1)
    assert {x["reason"]: x["count"] for x in s["refused_by_reason"]} == {"too_far": 3, "location_denied": 1}
    assert s["top_refused_members"][0]["count"] == 4 and s["top_refused_members"][0]["phone"] == "9777700001"
    assert s["top_suspicious_members"][0]["name"] == "Anil Reddy"
    assert data["total"] == 6 and data["items"][0]["phone"] == "9777700001" and not data["phones_masked"]
    assert gym.get("/checkins/review", params={"status": "refused"}).json()["total"] == 5
    assert gym.get("/checkins/review", params={"status": "suspicious"}).json()["total"] == 1
    assert gym.get("/checkins/review", params={"reason": "too_far"}).json()["total"] == 3
    assert gym.get("/checkins/review", params={"reason": "many_refusals"}).json()["total"] == 1
    assert gym.get("/checkins/review", params={"status": "bogus"}).status_code == 422
    assert gym.get("/checkins/review", params={"date_from": "2026-01-01", "date_to": "2026-12-31"}).status_code == 400
    # managers see the last 4 digits only
    manager = _staff(client, gym, "manager", "9666600001")
    m = manager.get("/checkins/review").json()
    assert m["phones_masked"] and m["items"][0]["phone"] == "••••••0001"
    assert "9777700001" not in manager.get("/checkins/review").text


def test_branch_manager_sees_only_their_branch(client, gym, member):
    annex = gym.post("/branches", {"name": "Annex", "area": "Ameerpet"}).json()
    _add_member(gym, "9777700006", name="Annex Person", home_branch_id=annex["id"])
    am = _member_login(client, "9777700006")
    am.post("/me/checkin", {"branch_code": annex["code"]})  # accepted, no_branch_location
    scan(member, gym, metres=4000)  # main branch refusal
    manager = _staff(client, gym, "manager", "9666600001", branch_id=annex["id"])
    data = manager.get("/checkins/review").json()
    assert [i["branch_id"] for i in data["items"]] == [annex["id"]]
    assert data["summary"]["refused"] == 0 and "Anil" not in manager.get("/checkins/review").text
    assert manager.get("/checkins/review", params={"branch_id": gym.branch["id"]}).status_code == 404
    assert _settings(manager, gym.branch["id"]).status_code == 404  # can't move the main branch either
    assert gym.get("/checkins/review").json()["total"] == 2  # owner sees both


def test_export_is_safe_and_follows_export_rules(client, gym):
    _add_member(gym, "9777700007", name="=HYPERLINK(\"http://evil\",\"x\")")
    m = _member_login(client, "9777700007")
    scan(m, gym, metres=4000)
    r = gym.get("/exports/checkin-review.xlsx")
    assert r.status_code == 200
    ws = load_workbook(io.BytesIO(r.content)).active
    rows = list(ws.iter_rows(min_row=2, values_only=True))
    assert len(rows) == 1 and str(rows[0][2]).startswith("'=") and rows[0][7] == "too_far"
    basic = signup(client, gym="Basic Gym", email="b@basic.in", phone="9000000008", plan="basic")
    assert basic.get("/exports/checkin-review.xlsx").status_code == 402  # Excel export isn't on Basic


# ---------------- weekly digest ----------------
def _attempt(db, org_id, branch_id, member_id, when, status, reason=None, flags=None):
    db.add(CheckinAttempt(org_id=org_id, branch_id=branch_id, member_id=member_id, status=status, reason=reason,
                          flags=flags or [], created_at=when))


def test_weekly_digest_counts_sends_once_and_skips_quiet_gyms(client, gym, member):
    quiet = signup(client, gym="Quiet Gym", email="q@quiet.in", phone="9000000007", plan="plus")
    monday = datetime(2026, 12, 7, 9, 30, tzinfo=IST)  # a Monday
    last_week = monday - timedelta(days=3)
    bid, mid = gym.branch["id"], gym.member["id"]
    with SessionLocal() as db:
        for _ in range(6):
            _attempt(db, gym.org_id, bid, mid, last_week, "refused", "too_far")
        for _ in range(3):
            _attempt(db, gym.org_id, bid, mid, last_week, "refused", "location_denied")
        _attempt(db, gym.org_id, bid, mid, last_week, "refused", "duplicate")  # not a refusal
        _attempt(db, gym.org_id, bid, mid, last_week, "accepted", flags=["near_edge"])
        _attempt(db, gym.org_id, bid, mid, monday - timedelta(days=9), "refused", "too_far")  # week before
        for i in range(4):
            db.add(Attendance(org_id=gym.org_id, branch_id=bid, member_id=mid, method="qr_location",
                              check_in_at=last_week - timedelta(hours=i)))
        qb = db.execute(text("SELECT id FROM branches WHERE org_id = :o"), {"o": quiet.org_id}).scalar()
        _attempt(db, quiet.org_id, qb, None, last_week, "accepted")  # accepted, nothing suspicious
        db.commit()

    def digests():
        with SessionLocal() as db:
            return list(db.scalars(select(Notification).where(Notification.template == "owner_checkin_digest")))

    with SessionLocal() as db:
        run_all(db, today=monday.date(), send_summary=False, now=monday - timedelta(hours=1))  # 8:30 AM: too early
    assert digests() == []
    for _ in range(2):  # the hourly job runs twice
        with SessionLocal() as db:
            run_all(db, today=monday.date(), send_summary=False, now=monday)
    [n] = digests()
    assert n.org_id == gym.org_id and n.recipient == "owner@pf.in"
    p = n.payload
    assert (p["checkins"], p["refused"], p["suspicious"], p["members_to_review"]) == (4, 9, 1, 1)
    assert p["summary"] == ("Last week: 4 check-ins, 9 refused (6 too far, 3 location denied), 1 suspicious, "
                            "1 member to review")
    assert "/app/checkin-review?from=2026-11-30&to=2026-12-06" in p["url"]
    with SessionLocal() as db:  # Tuesday: nothing new
        run_all(db, today=monday.date() + timedelta(days=1), send_summary=False, now=monday + timedelta(days=1))
    assert len(digests()) == 1


# ---------------- rules (unit) ----------------
def test_opening_hours_rules():
    hours = {"slots": [["05:00", "11:00"], ["16:00", "22:00"]], "closed_days": [6]}
    at = lambda d, h, m=0: datetime(2026, 12, d, h, m, tzinfo=IST)  # 7 Dec 2026 = Monday  # noqa: E731
    assert checkin.is_open(hours, at(7, 6))
    assert checkin.is_open(hours, at(7, 4, 35)) and not checkin.is_open(hours, at(7, 4, 25))
    assert checkin.is_open(hours, at(7, 22, 25)) and not checkin.is_open(hours, at(7, 22, 35))
    assert not checkin.is_open(hours, at(7, 13))
    assert not checkin.is_open(hours, at(13, 6))  # Sunday closed
    late = {"slots": [["18:00", "02:00"]], "closed_days": []}
    assert checkin.is_open(late, at(8, 1)) and not checkin.is_open(late, at(8, 3))
    assert checkin.is_open(None, at(7, 3)) and checkin.is_open({"slots": []}, at(7, 3))
    assert checkin.is_open(hours, datetime(2026, 12, 7, 0, 30, tzinfo=timezone.utc))  # 6:00 AM IST


def test_location_rules():
    d = checkin.distance_m(GYM_LAT, GYM_LNG, north(1000), GYM_LNG)
    assert 995 < d < 1005
    loc = lambda m, acc: checkin.check_location(branch_lat=GYM_LAT, branch_lng=GYM_LNG, radius_m=150,  # noqa: E731
                                                required=True, lat=north(m), lng=GYM_LNG, accuracy=acc)
    assert loc(100, 20).reason is None and loc(100, 20).flags == []
    assert loc(125, 20).flags == ["near_edge"]
    assert loc(160, 20).reason is None  # within 150 + 20
    assert loc(180, 20).reason == "too_far"
    assert loc(10, 501).reason == "location_inaccurate"
    assert loc(10, 500).flags == ["low_accuracy"]
    assert checkin.rough_distance(4180) == "4.2 km" and checkin.rough_distance(643) == "640 m"
    assert checkin.mask_phone("9876543210") == "••••••3210"
