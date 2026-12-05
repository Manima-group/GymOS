"""Gym codes, member IDs and staff IDs: identification only, never access."""
from tests.conftest import API, Api, signup


def _staff(api, phone="9000000099", role="front_desk", email=None):
    branch = api.get("/branches").json()[0]["id"]
    r = api.post("/staff", {"full_name": "Desk Person", "phone": phone, "email": email, "password": "DeskPass123",
                            "role": role, "branch_id": branch})
    assert r.status_code == 201, r.text
    return r.json()


def test_signup_gives_a_gym_code_and_owner_staff_id(client):
    a = signup(client, gym="PowerFit Gym")
    ctx = a.get("/context").json()
    assert ctx["gym_code"] == "POWERFIT"
    assert ctx["staff_id"] == "POWERFIT-S0001" and ctx["branch_name"] is None
    me = a.get("/auth/me").json()
    assert me["staff_of"][0]["gym_code"] == "POWERFIT" and me["staff_of"][0]["staff_id"] == "POWERFIT-S0001"
    # second gym with the same name gets a different code
    b = signup(client, gym="Power Fit", email="o2@pf.in", phone="9000000002", live=False)
    assert b.get("/context").json()["gym_code"] == "POWERFIT2"


def test_suggest_and_check_codes(client):
    signup(client, gym="Iron Den", live=False)
    s = client.get(API + "/public/gym-code/suggest", params={"name": "The Iron Den Fitness"}).json()
    assert s["code"] == "IRONDEN2" and s["available"]
    taken = client.get(API + "/public/gym-code/suggest", params={"name": "x y", "code": "iron-den"}).json()
    assert taken["code"] == "IRONDEN" and not taken["available"]
    bad = client.get(API + "/public/gym-code/suggest", params={"name": "x y", "code": "admin"}).json()
    assert not bad["available"]
    assert not client.get(API + "/public/gym-code/suggest", params={"name": "xy", "code": "9ABC"}).json()["available"]
    r = client.post(API + "/public/signup", json={
        "gym_name": "Muscle Hub", "owner_name": "Ravi", "email": "m@h.in", "phone": "9000000010",
        "password": "OwnerPass123", "area": "Ameerpet", "gym_code": "musclehyd"})
    assert r.status_code == 201 and r.json()["gym_code"] == "MUSCLEHYD"


def test_public_gym_lookup_shows_name_only(client):
    signup(client, gym="PowerFit Gym", live=False)
    r = client.get(API + "/public/gym/powerfit")
    assert r.status_code == 200
    g = r.json()
    assert g["name"] == "PowerFit Gym" and g["white_label"] is False
    # a normal gym shows nothing beyond its name (white-label details stay empty)
    assert all(g[k] is None for k in ("cover_url", "welcome", "tagline", "icon_url", "custom_domain", "logo_url"))
    assert client.get(API + "/public/gym/NOPE1234").status_code == 404


def test_login_with_gym_code(client):
    a = signup(client, gym="PowerFit Gym")
    desk = _staff(a, email="desk@pf.in")
    assert desk["staff_id"] == "POWERFIT-S0002"
    other = signup(client, gym="Iron Den", email="o@id.in", phone="9000000003", live=False)

    r = client.post(API + "/auth/login", json={"login": "desk@pf.in", "password": "DeskPass123", "gym_code": "powerfit"})
    assert r.status_code == 200, r.text
    assert r.json()["org_id"] == a.org_id and r.json()["branch_id"] == desk["branch_id"]
    # the right person, the wrong gym
    r = client.post(API + "/auth/login", json={"login": "desk@pf.in", "password": "DeskPass123", "gym_code": "IRONDEN"})
    assert r.status_code == 403 and r.json()["detail"]["code"] == "not_staff_of_gym"
    r = client.post(API + "/auth/login", json={"login": "desk@pf.in", "password": "DeskPass123", "gym_code": "ZZZZ99"})
    assert r.status_code == 401 and r.json()["detail"]["code"] == "gym_code_unknown"
    # a wrong password still fails the same way with a gym code
    r = client.post(API + "/auth/login", json={"login": "desk@pf.in", "password": "nope", "gym_code": "POWERFIT"})
    assert r.status_code == 401 and r.json()["detail"] == "Invalid credentials"

    # the code is identification only: a token from POWERFIT can't open Iron Den by changing X-Org-Id
    d = Api(client)
    d.token, d.org_id = client.post(API + "/auth/login", json={
        "login": "desk@pf.in", "password": "DeskPass123", "gym_code": "POWERFIT"}).json()["access_token"], other.org_id
    assert d.get("/context").status_code == 403
    assert d.get("/members").status_code == 403


def test_member_ids_include_the_gym_code(client):
    a = signup(client, gym="PowerFit Gym")
    m = a.post("/members", {"full_name": "Asha Rao", "phone": "9111111111"}).json()
    assert m["member_code"] == "M00001" and m["display_id"] == "POWERFIT-M00001"
    assert a.get(f"/members/{m['id']}").json()["display_id"] == "POWERFIT-M00001"
    found = a.get("/members", params={"q": "powerfit-m00001"}).json()
    assert found["total"] == 1 and found["items"][0]["display_id"] == "POWERFIT-M00001"
    plan = a.get("/membership-plans").json()[0]
    r = a.post(f"/members/{m['id']}/subscriptions", {"plan_id": plan["id"], "payment": {"amount": 1000, "method": "cash"}})
    assert r.status_code == 201, r.text
    pay = a.get(f"/members/{m['id']}").json()["payments"][0]
    receipt = a.get(f"/payments/{pay['id']}/receipt").text
    assert "POWERFIT-M00001" in receipt


def test_only_the_owner_changes_the_gym_code(client):
    a = signup(client, gym="PowerFit Gym")
    signup(client, gym="Iron Den", email="o@id.in", phone="9000000003", live=False)
    _staff(a, phone="9000000098", role="manager", email="mgr@pf.in")
    mgr = Api(client).login("mgr@pf.in", "DeskPass123")
    mgr.org_id = a.org_id
    assert mgr.patch("/settings", {"gym_code": "PFHYD"}).status_code == 403
    assert a.patch("/settings", {"gym_code": "IRONDEN"}).status_code == 409
    assert a.patch("/settings", {"gym_code": "SUPPORT"}).status_code == 422
    assert a.patch("/settings", {"gym_code": "ab"}).status_code == 422
    r = a.patch("/settings", {"gym_code": "pf-hyd"})
    assert r.status_code == 200 and r.json()["gym_code"] == "PFHYD"
    assert a.get("/settings").json()["gym_code"] == "PFHYD"
    assert a.get("/staff").json()[0]["staff_id"] == "PFHYD-S0001"
    # a blank code keeps the saved one
    assert a.patch("/settings", {"gym_code": "", "tax_percent": 5}).status_code == 200
    assert a.get("/settings").json()["gym_code"] == "PFHYD"


def test_admin_can_set_and_search_gym_codes(client, admin):
    a = signup(client, gym="PowerFit Gym", live=False)
    r = admin.patch(f"/platform/tenants/{a.org_id}", {"gym_code": "pfkph"})
    assert r.status_code == 200 and r.json()["gym_code"] == "PFKPH"
    assert admin.get("/platform/tenants", params={"q": "pfkph"}).json()["total"] == 1
