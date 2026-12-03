"""Trainers & PT packages, classes with booking/waitlist. Both opt-in per gym."""
from datetime import date, datetime, timedelta

import pytest
from conftest import API, Api, signup

from app.jobs.daily import run_all
from app.models import Notification, PtSubscription


@pytest.fixture
def gym(client, admin):
    owner = signup(client, plan="plus")
    for k in ("trainers", "classes"):
        admin.put(f"/platform/tenants/{owner.org_id}/features/{k}", {"enabled": True})
    branch = owner.get("/branches").json()[0]
    r = owner.post("/staff", {"full_name": "Trainer Kiran", "phone": "9666600011", "password": "TrainPass123",
                              "role": "trainer", "branch_id": branch["id"]})
    owner.trainer_id = r.json()["user_id"]
    owner.branch = branch
    return owner


def _staff(client, gym, phone, password):
    api = Api(client).login(phone, password)
    api.org_id = gym.org_id
    return api


def _member(api: Api, phone="9888800001", membership=True):
    m = api.post("/members", {"full_name": f"Member {phone[-2:]}", "phone": phone}).json()
    if membership:
        plan = api.get("/membership-plans").json()[0]
        api.post(f"/members/{m['id']}/subscriptions", {"plan_id": plan["id"]})
    return m


def _member_login(client, phone) -> Api:
    otp = client.post(API + "/auth/otp/request", json={"phone": phone}).json()["dev_otp"]
    api = Api(client)
    api.token = client.post(API + "/auth/otp/verify", json={"phone": phone, "code": otp}).json()["access_token"]
    return api


def test_off_by_default(client):
    owner = signup(client, plan="premium")
    assert owner.get("/pt/packages").status_code == 402
    assert owner.get("/classes").status_code == 402


# ---------------- PT ----------------
def test_sell_pt_log_sessions_and_pay(client, gym: Api, db):
    pkg = gym.post("/pt/packages", {"name": "PT 3", "sessions": 3, "validity_days": 30, "price": 3000}).json()
    m = _member(gym)
    r = gym.post(f"/members/{m['id']}/pt", {"package_id": pkg["id"], "trainer_user_id": gym.trainer_id,
                                            "payment": {"amount": 2000, "method": "upi"}})
    assert r.status_code == 201, r.text
    pt = r.json()["pt"]
    assert pt["sessions_left"] == 3 and pt["amount_due"] == 1000 and pt["trainer_name"] == "Trainer Kiran"
    receipt = gym.get(f"/payments/{r.json()['payment']['id']}/receipt").text
    assert "Personal training: PT 3" in receipt

    trainer = _staff(client, gym, "9666600011", "TrainPass123")
    clients = trainer.get("/pt/subscriptions").json()
    assert len(clients) == 1 and clients[0]["member_name"] == m["full_name"]
    for _ in range(3):
        assert trainer.post(f"/pt/subscriptions/{pt['id']}/sessions", {"notes": "legs"}).status_code == 201
    done = trainer.post(f"/pt/subscriptions/{pt['id']}/sessions", {})
    assert done.status_code == 400
    assert gym.get("/pt/subscriptions", params={"status": "completed"}).json()[0]["sessions_used"] == 3

    assert gym.post(f"/pt/subscriptions/{pt['id']}/payments", {"amount": 1500}).status_code == 400
    p = gym.post(f"/pt/subscriptions/{pt['id']}/payments", {"amount": 1000, "method": "cash"}).json()
    assert gym.get("/pt/subscriptions", params={"status": "all"}).json()[0]["amount_due"] == 0
    gym.post(f"/payments/{p['id']}/void", {"reason": "wrong"})
    assert gym.get("/pt/subscriptions", params={"status": "all"}).json()[0]["amount_due"] == 1000

    rep = gym.get("/reports/trainers").json()["trainers"][0]
    assert rep["sessions_this_month"] == 3 and rep["pt_sales"] == 3000 and rep["pt_collected"] == 2000


def test_trainer_cannot_touch_other_trainers_clients(client, gym: Api):
    gym.post("/staff", {"full_name": "Trainer Two", "phone": "9666600012", "password": "TrainPass123",
                        "role": "trainer", "branch_id": gym.branch["id"]})
    pkg = gym.post("/pt/packages", {"name": "PT 5", "sessions": 5, "validity_days": 30, "price": 5000}).json()
    m = _member(gym)
    pt = gym.post(f"/members/{m['id']}/pt", {"package_id": pkg["id"], "trainer_user_id": gym.trainer_id}).json()["pt"]
    other = _staff(client, gym, "9666600012", "TrainPass123")
    assert other.get("/pt/subscriptions").json() == []
    assert other.post(f"/pt/subscriptions/{pt['id']}/sessions", {}).status_code == 403


def test_pt_expires_after_validity(gym: Api, db):
    pkg = gym.post("/pt/packages", {"name": "PT", "sessions": 5, "validity_days": 10, "price": 1}).json()
    m = _member(gym)
    pt = gym.post(f"/members/{m['id']}/pt", {"package_id": pkg["id"], "trainer_user_id": gym.trainer_id,
                                             "start_date": str(date.today() - timedelta(days=20))}).json()["pt"]
    run_all(db)
    db.expire_all()
    assert db.get(PtSubscription, pt["id"]).status == "expired"


# ---------------- classes ----------------
def _tomorrow_7am():
    return (datetime.combine(date.today() + timedelta(days=1), datetime.min.time()) + timedelta(hours=7)).isoformat()


def test_weekly_classes_booking_waitlist_and_cancel(client, gym: Api, db):
    r = gym.post("/classes", {"name": "Zumba", "trainer_user_id": gym.trainer_id, "starts_at": _tomorrow_7am(),
                              "capacity": 1, "repeat_weekly_until": str(date.today() + timedelta(days=21))})
    assert r.status_code == 201, r.text
    assert r.json()["created"] == 3 and r.json()["series_id"]
    cls = r.json()["classes"][0]
    assert cls["trainer_name"] == "Trainer Kiran" and cls["spots_left"] == 1

    a = _member(gym, "9777700001")
    _member(gym, "9777700002")
    no_plan = _member(gym, "9777700003", membership=False)
    ma, mb = _member_login(client, "9777700001"), _member_login(client, "9777700002")
    upcoming = ma.get("/me/classes").json()
    assert upcoming[0]["name"] == "Zumba" and upcoming[0]["my_booking"] is None
    assert ma.post(f"/me/classes/{cls['id']}/book").json()["status"] == "booked"
    assert mb.post(f"/me/classes/{cls['id']}/book").json()["status"] == "waitlisted"
    assert gym.post(f"/classes/{cls['id']}/bookings", {"member_id": no_plan["id"]}).status_code == 402
    detail = gym.get(f"/classes/{cls['id']}").json()
    assert detail["booked"] == 1 and detail["waitlisted"] == 1 and detail["spots_left"] == 0
    # A cancels -> B gets the seat
    assert ma.post(f"/me/classes/{cls['id']}/cancel").json()["status"] == "cancelled"
    detail = gym.get(f"/classes/{cls['id']}").json()
    b_booking = [b for b in detail["bookings"] if b["status"] == "booked"]
    assert len(b_booking) == 1 and b_booking[0]["phone"] == "9777700002"
    assert gym.post(f"/classes/{cls['id']}/bookings/{b_booking[0]['id']}/mark",
                    {"status": "attended"}).json()["status"] == "attended"

    # move the series to 6 PM; each repeat keeps its own day
    later = gym.patch(f"/classes/{cls['id']}", {"starts_at": _tomorrow_7am().replace("T07", "T18")},
                      params={"apply_to_series": "true"}).json()
    assert later["updated"] == 3
    times = {c["starts_at"][11:16] for c in gym.get("/classes", params={"date_to": str(date.today() + timedelta(days=30))}).json()}
    assert len(times) == 1

    # cancelling the second class messages its bookers
    second = gym.get("/classes", params={"date_to": str(date.today() + timedelta(days=30))}).json()[1]
    mb.post(f"/me/classes/{second['id']}/book")
    r = gym.post(f"/classes/{second['id']}/cancel").json()
    assert r == {"cancelled": 1, "members_notified": 1}
    assert db.query(Notification).filter_by(template="class_cancelled").count() == 1
    assert len(gym.get("/classes", params={"date_to": str(date.today() + timedelta(days=30))}).json()) == 2
    assert a["id"]


def test_front_desk_cannot_schedule_classes(client, gym: Api):
    gym.post("/staff", {"full_name": "Desk", "phone": "9666600001", "password": "DeskPass123",
                        "role": "front_desk", "branch_id": gym.branch["id"]})
    desk = _staff(client, gym, "9666600001", "DeskPass123")
    assert desk.post("/classes", {"name": "Yoga", "starts_at": _tomorrow_7am()}).status_code == 403
    assert desk.get("/classes").status_code == 200
