"""Staff and data tools: per-staff permissions, scorecard, activity log (all opt-in)."""
import pytest
from conftest import Api, signup


def _enable(admin, owner, *keys):
    for k in keys:
        assert admin.put(f"/platform/tenants/{owner.org_id}/features/{k}", {"enabled": True}).status_code == 200


@pytest.fixture
def gym(client, admin):
    owner = signup(client, plan="plus")
    _enable(admin, owner, "staff_permissions", "staff_scorecard", "activity_log")
    owner.branch = owner.get("/branches").json()[0]
    owner.plan = owner.get("/membership-plans").json()[0]
    r = owner.post("/staff", {"full_name": "Desk Divya", "phone": "9700000001", "password": "DeskPass123",
                              "role": "front_desk", "branch_id": owner.branch["id"]})
    assert r.status_code == 201, r.text
    owner.desk_id = r.json()["id"]
    desk = Api(client)
    desk.login("9700000001", "DeskPass123")
    desk.org_id = owner.org_id
    owner.desk = desk
    return owner


def _sale(api: Api, plan_id: int, phone: str, name="Ravi Teja", paid=1000):
    m = api.post("/members", {"full_name": name, "phone": phone}).json()
    r = api.post(f"/members/{m['id']}/subscriptions", {"plan_id": plan_id, "payment": {"amount": paid, "method": "cash"}})
    assert r.status_code == 201, r.text
    return m, r.json()


def test_off_by_default(client):
    owner = signup(client, plan="premium")
    assert owner.get("/staff/permissions").status_code == 402
    assert owner.get("/staff/scorecard").status_code == 402
    assert owner.get("/activity").status_code == 402


def test_grant_and_revoke_for_one_person(gym):
    _, sale = _sale(gym.desk, gym.plan["id"], "9811100001")
    pay = sale["payment"]["id"]
    # front desk can't cancel payments by default
    assert gym.desk.post(f"/payments/{pay}/void", {"reason": "typed wrong amount"}).status_code == 403
    cat = gym.get("/staff/permissions").json()
    assert "payments.void" in {p["key"] for p in cat["permissions"]}
    assert "payments.void" not in cat["roles"]["front_desk"]
    r = gym.put(f"/staff/{gym.desk_id}/permissions", {"grants": ["payments.void"], "revokes": ["leads.write"]})
    assert r.status_code == 200 and r.json()["grants"] == ["payments.void"] and r.json()["revokes"] == ["leads.write"]
    assert gym.desk.post(f"/payments/{pay}/void", {"reason": "typed wrong amount"}).status_code == 200
    assert gym.desk.post("/leads", {"full_name": "Lalitha", "phone": "9811100099"}).status_code in (402, 403)
    ctx = gym.desk.get("/context").json()
    assert "payments.void" in ctx["permissions"] and "leads.write" not in ctx["permissions"]
    # owner-only powers and unknown keys can't be granted; the desk can't edit permissions
    assert gym.put(f"/staff/{gym.desk_id}/permissions", {"grants": ["staff.write"]}).status_code == 400
    assert gym.desk.put(f"/staff/{gym.desk_id}/permissions", {"grants": ["reports.read"]}).status_code == 403


def test_grants_ignored_when_feature_switched_off(client, admin, gym):
    gym.put(f"/staff/{gym.desk_id}/permissions", {"grants": ["reports.read"]})
    assert gym.desk.get("/staff/scorecard").status_code == 200
    admin.put(f"/platform/tenants/{gym.org_id}/features/staff_permissions", {"enabled": False})
    assert gym.desk.get("/staff/scorecard").status_code == 403


def test_scorecard_counts_what_each_person_did(gym):
    _sale(gym.desk, gym.plan["id"], "9811100001", paid=1000)
    _sale(gym.desk, gym.plan["id"], "9811100002", "Sita Devi", paid=500)
    _sale(gym, gym.plan["id"], "9811100003", "Kiran Babu", paid=700)
    r = gym.get("/staff/scorecard", params={"days": 7}).json()
    desk = next(x for x in r["staff"] if x["name"] == "Desk Divya")
    assert desk["payments"] == 2 and desk["collected"] == 1500 and desk["members_added"] == 2
    assert desk["memberships_sold"] == 2 and r["totals"]["collected"] == 2200


def test_activity_log_owner_only_and_filters(gym):
    m, _ = _sale(gym.desk, gym.plan["id"], "9811100001")
    gym.desk.patch(f"/members/{m['id']}", {"full_name": "Ravi Teja K"})
    r = gym.get("/activity").json()
    actions = [x["action"] for x in r["items"]]
    assert "member.create" in actions and "subscription.create" in actions and "member.update" in actions
    assert all(x["who"] for x in r["items"])
    only = gym.get("/activity", params={"area": "member"}).json()["items"]
    assert only and all(x["action"].startswith("member.") for x in only)
    assert gym.desk.get("/activity").status_code == 403
