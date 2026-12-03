"""Workout & diet plans, measurements, member app view. Opt-in per gym."""
from datetime import date, timedelta

import pytest
from conftest import API, Api, signup


@pytest.fixture
def gym(client, admin):
    owner = signup(client, plan="premium")
    admin.put(f"/platform/tenants/{owner.org_id}/features/workouts", {"enabled": True})
    return owner


def test_off_by_default(client):
    owner = signup(client, plan="premium")
    assert owner.get("/workout-templates").status_code == 402


def test_starter_library_assign_and_member_view(client, gym: Api):
    r = gym.post("/workout-templates/starter").json()
    assert r["added"] == 4
    assert gym.post("/workout-templates/starter").json()["added"] == 0  # idempotent
    workouts = gym.get("/workout-templates", params={"kind": "workout"}).json()
    diets = gym.get("/workout-templates", params={"kind": "diet"}).json()
    assert len(workouts) == 2 and len(diets) == 2

    m = gym.post("/members", {"full_name": "Anil Reddy", "phone": "9777700001"}).json()
    p1 = gym.post(f"/members/{m['id']}/plans", {"template_id": workouts[0]["id"], "notes": "Go slow"}).json()
    assert p1["kind"] == "workout" and p1["content"]["days"]
    # trainer tweaks the member's copy; the library stays unchanged
    tweaked = {"days": [{"title": "Day A", "items": [{"name": "Walk", "sets": 1, "reps": "20 min"}]}]}
    assert gym.patch(f"/member-plans/{p1['id']}", {"content": tweaked}).status_code == 200
    assert gym.get("/workout-templates", params={"kind": "workout"}).json()[0]["content"] != tweaked
    # a new workout plan replaces the active one
    gym.post(f"/members/{m['id']}/plans", {"template_id": workouts[1]["id"]})
    gym.post(f"/members/{m['id']}/plans", {"template_id": diets[0]["id"]})
    active = gym.get(f"/members/{m['id']}/plans").json()
    assert sorted(p["kind"] for p in active) == ["diet", "workout"]
    assert len(gym.get(f"/members/{m['id']}/plans", params={"include_old": "true"}).json()) == 3

    gym.post(f"/members/{m['id']}/measurements", {"weight_kg": 82, "height_cm": 175, "waist_cm": 92,
                                                  "measured_on": str(date.today() - timedelta(days=30))})
    gym.post(f"/members/{m['id']}/measurements", {"weight_kg": 79.5, "waist_cm": 89})
    res = gym.get(f"/members/{m['id']}/measurements").json()
    assert res["progress"]["weight_kg"]["change"] == -2.5 and res["items"][1]["bmi"] == 26.8

    otp = client.post(API + "/auth/otp/request", json={"phone": "9777700001"}).json()["dev_otp"]
    member = Api(client)
    member.token = client.post(API + "/auth/otp/verify", json={"phone": "9777700001", "code": otp}).json()["access_token"]
    mine = member.get("/me/plans").json()[0]
    assert mine["workout"]["title"] == workouts[1]["name"] and mine["diet"]["kind"] == "diet"
    assert mine["progress"]["waist_cm"]["change"] == -3


def test_validation(gym: Api):
    r = gym.post("/workout-templates", {"kind": "workout", "name": "Bad", "content": {"meals": []}})
    assert r.status_code == 400
    m = gym.post("/members", {"full_name": "Anil Reddy", "phone": "9777700001"}).json()
    assert gym.post(f"/members/{m['id']}/measurements", {"notes": "nothing"}).status_code == 400
    assert gym.post(f"/members/{m['id']}/measurements", {"weight_kg": 900}).status_code == 422
    assert gym.post(f"/members/{m['id']}/plans", {"title": "x"}).status_code == 400


def test_trainer_can_assign_front_desk_cannot(client, gym: Api):
    b = gym.get("/branches").json()[0]
    gym.post("/staff", {"full_name": "Trainer T", "phone": "9666600011", "password": "TrainPass123", "role": "trainer",
                        "branch_id": b["id"]})
    gym.post("/staff", {"full_name": "Desk D", "phone": "9666600012", "password": "DeskPass123", "role": "front_desk",
                        "branch_id": b["id"]})
    gym.post("/workout-templates/starter")
    t = gym.get("/workout-templates").json()[0]
    m = gym.post("/members", {"full_name": "Anil Reddy", "phone": "9777700001"}).json()
    trainer = Api(client).login("9666600011", "TrainPass123")
    trainer.org_id = gym.org_id
    desk = Api(client).login("9666600012", "DeskPass123")
    desk.org_id = gym.org_id
    assert trainer.post(f"/members/{m['id']}/plans", {"template_id": t["id"]}).status_code == 201
    assert desk.post(f"/members/{m['id']}/plans", {"template_id": t["id"]}).status_code == 403
