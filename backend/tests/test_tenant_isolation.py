"""Tenant isolation: nobody can see or change another gym's data by changing an id, a link or a header.

Two gyms (A and B) are filled with one of everything. Then:
- every gym-app route that takes an id is called with gym A's owner token and gym B's ids (route sweep),
- every gym-app route is called with gym B's X-Org-Id by gym A's owner,
- gym B's rows are compared before/after: nothing may change,
plus targeted tests for member-vs-member, branch staff, Manima-only routes, suspended gyms, webhooks,
tokens, rate limits and crash-resistance.
"""
import re
import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import jwt
import pytest
from conftest import API, Api, signup
from sqlalchemy import select

from app.core.config import get_settings
from app.core.db import Base, SessionLocal
from app.core.security import create_refresh_token
from app.main import app
from app.models import OnlinePaymentLink, Organization, RenewalRequest

PREFIX = API
SKIP_PREFIXES = ("/platform", "/public", "/auth", "/webhooks", "/me")
NOT_SAFE_TABLES = {"audit_logs", "rate_limit_hits", "otp_codes", "notifications"}


def _features(admin: Api) -> list[str]:
    return [f["key"] for f in admin.get("/platform/features").json()]


def _member_login(client, phone) -> Api:
    otp = client.post(API + "/auth/otp/request", json={"phone": phone}).json()["dev_otp"]
    api = Api(client)
    api.token = client.post(API + "/auth/otp/verify", json={"phone": phone, "code": otp}).json()["access_token"]
    return api


def _fill(gym: Api, tag: str) -> dict:
    """One of everything in a gym; returns the ids by kind."""
    ids: dict = {}
    branch = gym.get("/branches").json()[0]
    ids["branch"] = branch["id"]
    ids["branch2"] = gym.post("/branches", {"name": f"{tag} Annex", "area": "Ameerpet"}).json()["id"]
    plan = gym.get("/membership-plans").json()[0]
    ids["plan"] = plan["id"]
    phone = "98" + tag * 8 if len(tag) == 1 else tag
    m = gym.post("/members", {"full_name": f"Member {tag}", "phone": phone}).json()
    ids["member"], ids["member_phone"] = m["id"], phone
    sub = gym.post(f"/members/{m['id']}/subscriptions", {"plan_id": plan["id"],
                                                         "payment": {"amount": 400, "method": "cash"}}).json()
    ids["sub"], ids["payment"] = sub["subscription"]["id"], sub["payment"]["id"]
    ids["attendance"] = gym.post("/attendance/checkin", {"member_id": m["id"]}).json()["attendance_id"]
    r = gym.post("/staff", {"full_name": f"Desk {tag}", "phone": "97" + tag * 8, "password": "DeskPass123",
                            "role": "front_desk", "branch_id": branch["id"]})
    ids["staff"], ids["staff_user"] = r.json()["id"], r.json()["user_id"]
    r = gym.post("/staff", {"full_name": f"Coach {tag}", "phone": "96" + tag * 8, "password": "CoachPass123",
                            "role": "trainer", "branch_id": branch["id"]})
    ids["trainer_user"] = r.json()["user_id"]
    ids["lead"] = gym.post("/leads", {"full_name": f"Lead {tag}", "phone": "95" + tag * 8}).json()["id"]
    ids["package"] = gym.post("/pt/packages", {"name": "PT 10", "sessions": 10, "validity_days": 60,
                                               "price": 5000}).json()["id"]
    pt = gym.post(f"/members/{m['id']}/pt", {"package_id": ids["package"], "trainer_user_id": ids["trainer_user"]})
    ids["pt"] = pt.json()["pt"]["id"]
    gym.post(f"/pt/subscriptions/{ids['pt']}/sessions", {"notes": "legs"})
    starts = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()
    cls = gym.post("/classes", {"name": "Zumba", "starts_at": starts, "capacity": 5}).json()
    ids["class"] = cls["classes"][0]["id"]
    ids["booking"] = gym.post(f"/classes/{ids['class']}/bookings", {"member_id": m["id"]}).json()["id"]
    gym.post("/workout-templates/starter")
    ids["template"] = gym.get("/workout-templates").json()[0]["id"]
    ids["member_plan"] = gym.post(f"/members/{m['id']}/plans", {"template_id": ids["template"]}).json()["id"]
    ids["measurement"] = gym.post(f"/members/{m['id']}/measurements", {"weight_kg": 80}).json()["id"]
    ids["product"] = gym.post("/pos/products", {"name": "Whey", "price": 100, "opening_stock": 10}).json()["id"]
    ids["sale"] = gym.post("/pos/sales", {"items": [{"product_id": ids["product"], "qty": 1}],
                                          "member_id": m["id"]}).json()["id"]
    ids["expense"] = gym.post("/expenses", {"category": "rent", "amount": 1000}).json()["id"]
    ids["addon"] = gym.post("/plan-addons", {"name": "Locker", "price": 300}).json()["id"]
    ids["banner"] = gym.post("/branding/banners", {"title": f"Offer {tag}"}).json()["id"]
    with SessionLocal() as db:  # a payment link without calling Razorpay
        link = OnlinePaymentLink(org_id=gym.org_id, purpose="member", member_id=m["id"], subscription_id=ids["sub"],
                                 amount=Decimal(100), provider_link_id=f"plink_{tag}{time.time_ns()}")
        db.add(link)
        req = RenewalRequest(org_id=gym.org_id, member_id=m["id"], plan_id=plan["id"])
        db.add(req)
        db.commit()
        ids["link"], ids["request"] = link.id, req.id
    ids["coupon"] = gym.post("/coupons", {"code": f"OFF{tag}", "kind": "percent", "value": 10}).json()["id"]
    for k, v in ids.items():
        assert v, (k, v)
    return ids


@pytest.fixture
def gyms(client, admin):
    a = signup(client, gym="Gym A", email="a@gyma.in", phone="9000000001", plan="premium")
    b = signup(client, gym="Gym B", email="b@gymb.in", phone="9000000002", plan="premium")
    for g in (a, b):
        for key in _features(admin):
            admin.put(f"/platform/tenants/{g.org_id}/features/{key}", {"enabled": True})
    a.ids, b.ids = _fill(a, "1"), _fill(b, "2")
    return a, b


def _snapshot(org_id: int) -> dict:
    """Every tenant row of one gym (minus logs), to prove nothing changed."""
    out = {}
    with SessionLocal() as db:
        for table in Base.metadata.sorted_tables:
            if table.name in NOT_SAFE_TABLES or "org_id" not in table.c:
                continue
            rows = db.execute(select(table).where(table.c.org_id == org_id).order_by(*table.primary_key.columns)).all()
            out[table.name] = [tuple(v for k, v in r._mapping.items() if k != "updated_at") for r in rows]
        org = db.get(Organization, org_id)
        out["organization"] = (org.name, org.status, org.integrations, org.branding, org.setup_state, org.phone)
    return out


# path parameter -> which of gym B's ids to use (some names depend on the route)
def _param_value(path: str, name: str, ids: dict):
    if name == "plan_id":
        return ids["member_plan"] if path.startswith("/member-plans") else ids["plan"]
    if name == "sub_id":
        return ids["sub"]
    if name == "pt_id":
        return ids["pt"]
    if name == "staff_id":
        return ids["staff"]
    if name == "key":
        return "profile"
    if name == "kind":  # white-label image slot, not an id
        return "photo"
    return {
        "member_id": ids["member"], "branch_id": ids["branch"], "payment_id": ids["payment"],
        "attendance_id": ids["attendance"], "lead_id": ids["lead"], "package_id": ids["package"],
        "class_id": ids["class"], "booking_id": ids["booking"], "template_id": ids["template"],
        "measurement_id": ids["measurement"], "product_id": ids["product"], "sale_id": ids["sale"],
        "expense_id": ids["expense"], "link_id": ids["link"], "addon_id": ids["addon"],
        "request_id": ids["request"], "coupon_id": ids["coupon"],
        "banner_id": ids["banner"],
    }[name]


def _body(ids: dict) -> dict:
    """A body that passes validation for most routes, so the ownership check is what answers."""
    return {"amount": 100, "reason": "testing isolation", "full_name": "Hacker Name", "phone": "9123456789",
            "name": "Hacked", "member_id": ids["member"], "plan_id": ids["plan"], "package_id": ids["package"],
            "trainer_user_id": ids["trainer_user"], "qty": 1, "notes": "x", "status": "attended",
            "kind": "workout", "weight_kg": 70, "category": "rent", "price": 10, "sessions": 5,
            "validity_days": 30, "duration_days": 30, "area": "Somewhere", "send": False,
            "content": {"days": [{"title": "Day", "items": []}]}, "is_active": False, "days": 3,
            "to_member_id": ids["member"], "balance_due_on": "2030-01-01"}


def _all_routes():
    """(METHOD, path without /api/v1) for every documented API route."""
    for path, ops in app.openapi()["paths"].items():
        if path.startswith(PREFIX):
            for method in ops:
                yield method.upper(), path[len(PREFIX):]


def _gym_routes():
    for method, rel in _all_routes():
        if not rel.startswith(SKIP_PREFIXES):
            yield method, rel


BODY_OVERRIDES = {  # routes whose fields clash with the shared test body
    "/leads/": {"status": "contacted", "kind": "call"},
    "/pos/products/": {"category": "other", "reason": "purchase"},
    "/renewal-requests/": {"status": "done"},
    "/coupons/": {"code": "HACK1", "kind": "percent", "value": 5},
}


def _call(api: Api, method: str, path: str, ids: dict):
    if method == "GET":
        return api.get(path)
    if method == "DELETE":
        return api.delete(path)
    if path.endswith("/members/import"):
        return api.post(path, files={"file": ("m.csv", b"Full name,Phone\nX Y,9123456780\n")},
                        params={"dry_run": False})
    if path.startswith("/branding/banners"):  # strict body (unknown fields refused)
        return getattr(api, method.lower())(path, {"title": "Swept banner"})
    body = _body(ids)
    for prefix, extra in BODY_OVERRIDES.items():
        if path.startswith(prefix):
            body = {**body, **extra}
    return getattr(api, method.lower())(path, body)


def test_route_sweep_with_other_gyms_ids(gyms):
    """Gym A's owner (all permissions, all features) tries every route with gym B's ids."""
    a, b = gyms
    before = _snapshot(b.org_id)
    tried, answers, unvalidated = 0, {}, []
    for method, rel in _gym_routes():
        params = re.findall(r"{(\w+)}", rel)
        if not params or params == ["key"]:  # setup step names are not ids
            continue
        path = rel
        for p in params:
            path = path.replace("{" + p + "}", str(_param_value(rel, p, b.ids)))
        r = _call(a, method, path, b.ids)
        tried += 1
        answers[f"{method} {rel}"] = r.status_code
        assert r.status_code < 500, f"{method} {path} crashed: {r.text[:200]}"
        assert r.status_code >= 400, f"LEAK: {method} {path} answered {r.status_code} with gym B's ids: {r.text[:300]}"
        if r.status_code == 422:
            unvalidated.append(f"{method} {rel}: {r.text[:250]}")
        assert "Member 2" not in r.text and "9822222222" not in r.text, f"{method} {path} leaked gym B data"
    assert tried >= 30, tried
    # a 422 means the test body failed validation before the ownership check ran: fix the test body
    assert not unvalidated, "\n".join(unvalidated)
    assert _snapshot(b.org_id) == before, "gym B's data changed"


def test_route_sweep_with_other_gyms_header(gyms):
    """Gym A's owner sends gym B's X-Org-Id on every gym route (and A's ids): always refused."""
    a, b = gyms
    before = _snapshot(b.org_id)
    spoof = Api(a.c)
    spoof.token, spoof.org_id = a.token, b.org_id
    for method, rel in _gym_routes():
        path = rel
        for p in re.findall(r"{(\w+)}", rel):
            path = path.replace("{" + p + "}", str(_param_value(rel, p, a.ids)))
        r = _call(spoof, method, path, a.ids)
        assert r.status_code in (403, 422), f"{method} {path} with gym B's X-Org-Id answered {r.status_code}"
    assert _snapshot(b.org_id) == before


def test_ids_in_body_and_query_are_checked(gyms):
    a, b = gyms
    before = _snapshot(b.org_id)
    B = b.ids
    assert a.post("/attendance/checkin", {"member_id": B["member"]}).status_code == 404
    assert a.post("/members", {"full_name": "X Y", "phone": "9111111111", "home_branch_id": B["branch"]}).status_code == 404
    assert a.post("/members", {"full_name": "X Y", "phone": "9111111112", "lead_id": B["lead"]}).status_code == 404
    assert a.patch(f"/members/{a.ids['member']}", {"home_branch_id": B["branch"]}).status_code == 404
    assert a.post(f"/members/{a.ids['member']}/subscriptions", {"plan_id": B["plan"]}).status_code == 404
    assert a.post(f"/members/{a.ids['member']}/pt", {"package_id": B["package"],
                                                     "trainer_user_id": a.ids["trainer_user"]}).status_code == 404
    assert a.post(f"/members/{a.ids['member']}/pt", {"package_id": a.ids["package"],
                                                     "trainer_user_id": B["trainer_user"]}).status_code == 400
    assert a.post(f"/classes/{a.ids['class']}/bookings", {"member_id": B["member"]}).status_code == 404
    assert a.post(f"/members/{a.ids['member']}/plans", {"template_id": B["template"]}).status_code == 404
    assert a.post("/pos/sales", {"items": [{"product_id": B["product"], "qty": 1}]}).status_code == 400
    assert a.post("/pos/sales", {"items": [{"product_id": a.ids["product"], "qty": 1}],
                                 "member_id": B["member"]}).status_code == 404
    assert a.post("/pos/products", {"name": "XX", "price": 1, "branch_id": B["branch"]}).status_code == 404
    assert a.post("/expenses", {"category": "rent", "amount": 1, "branch_id": B["branch"]}).status_code == 404
    assert a.post("/leads", {"full_name": "X Y", "phone": "9111111113", "branch_id": B["branch"]}).status_code == 404
    assert a.post("/classes", {"name": "XX", "starts_at": "2030-01-01T07:00:00", "branch_id": B["branch"]}).status_code == 404
    assert a.post("/staff", {"full_name": "X Y", "phone": "9111111114", "password": "Passw0rd!!", "role": "front_desk",
                             "branch_id": B["branch"]}).status_code == 404
    assert a.get("/upi-qr.png", params={"subscription_id": B["sub"]}).status_code in (400, 404)
    for q in ("/members", "/payments", "/attendance", "/pos/sales", "/classes", "/expenses"):
        r = a.get(q, params={"branch_id": B["branch"]})
        assert r.status_code in (200, 404) and "Member 2" not in r.text, q
    for q in ("/payments", "/payment-links", "/pt/subscriptions"):
        r = a.get(q, params={"member_id": B["member"]})
        assert r.status_code == 200 and B["member"] not in [i.get("member_id") for i in
                                                            (r.json()["items"] if isinstance(r.json(), dict) else r.json())]
    for q in ("/reports/pnl", "/reports/revenue", "/reports/attendance", "/reports/renewals", "/reports/plans",
              "/dashboard", "/reports/cash-summary", "/reminders/whatsapp", "/pos/summary"):
        assert a.get(q, params={"branch_id": B["branch"]}).status_code == 404, q
    assert _snapshot(b.org_id) == before


def test_member_cannot_reach_other_members(client, gyms):
    a, b = gyms
    ma = _member_login(client, a.ids["member_phone"])
    mine = ma.get("/me/gyms").json()
    assert [g["org_id"] for g in mine] == [a.org_id]
    assert "Gym B" not in ma.get("/me/gyms").text and "Gym B" not in ma.get("/me/plans").text
    assert all(c["gym"] == "Gym A" for c in ma.get("/me/classes").json())
    assert ma.post(f"/me/subscriptions/{b.ids['sub']}/pay").status_code == 404
    assert ma.post(f"/me/classes/{b.ids['class']}/book").status_code == 404
    assert ma.post(f"/me/classes/{b.ids['class']}/cancel").status_code == 404
    # a second member of the same gym can't touch the first member's membership either
    other = a.post("/members", {"full_name": "Second Member", "phone": "9333333333"}).json()
    a.post(f"/members/{other['id']}/subscriptions", {"plan_id": a.ids["plan"]})
    m2 = _member_login(client, "9333333333")
    assert m2.post(f"/me/subscriptions/{a.ids['sub']}/pay").status_code == 404
    # members are not staff: the gym app refuses them even with the right X-Org-Id
    ma.org_id = a.org_id
    for path in ("/members", "/payments", "/dashboard", "/staff", "/context"):
        assert ma.get(path).status_code == 403, path


def test_branch_staff_stay_in_their_branch(client, gyms):
    a, _ = gyms
    other = a.post("/members", {"full_name": "Annex Member", "phone": "9444444444",
                                "home_branch_id": a.ids["branch2"]}).json()
    a.post(f"/members/{other['id']}/subscriptions", {"plan_id": a.ids["plan"]})
    desk = Api(client).login("9711111111", "DeskPass123")
    desk.org_id = a.org_id
    assert desk.get(f"/members/{other['id']}").status_code == 404
    assert other["id"] not in [m["id"] for m in desk.get("/members").json()["items"]]
    assert desk.get("/members", params={"branch_id": a.ids["branch2"]}).json()["total"] == 0
    r = desk.post("/attendance/checkin", {"member_id": other["id"]})
    assert r.status_code == 404 and "Annex Member" not in r.text
    assert desk.get("/branches").json()[0]["id"] == a.ids["branch"] and len(desk.get("/branches").json()) == 1
    assert desk.get(f"/branches/{a.ids['branch2']}/live-qr").status_code == 404
    # desk staff can't do owner-only things
    for method, path, body in (("post", "/staff", {}), ("post", "/branches", {"name": "X", "area": "Y"}),
                               ("patch", "/settings", {"name": "Hacked"}), ("get", "/reports/pnl", None),
                               ("post", f"/payments/{a.ids['payment']}/void", {"reason": "steal it"}),
                               ("get", "/exports/members.xlsx", None), ("get", "/checkins/review", None),
                               ("put", f"/branches/{a.ids['branch']}/checkin-settings", {"latitude": 1, "longitude": 1})):
        r = getattr(desk, method)(path, body) if body is not None else getattr(desk, method)(path)
        assert r.status_code in (403, 422), (path, r.status_code)


def test_secure_checkin_stays_in_its_gym(client, gyms):
    """Check-in attempts, the review report and branch locations never cross gyms."""
    from app.models import Attendance, Branch, CheckinAttempt
    a, b = gyms
    with SessionLocal() as db:
        code_b = db.get(Branch, b.ids["branch"]).code
        att_before = {o: db.query(Attendance).filter(Attendance.org_id == o).count() for o in (a.org_id, b.org_id)}
    # gym A's member uses gym B's poster: refused, and nothing is checked in anywhere
    ma = _member_login(client, a.ids["member_phone"])
    r = ma.post("/me/checkin", {"branch_code": code_b, "latitude": 17.49, "longitude": 78.39, "accuracy": 10})
    assert r.status_code == 403 and r.json()["detail"]["code"] == "not_a_member"
    assert "Member 2" not in r.text and "Gym B" not in r.text
    with SessionLocal() as db:
        assert {o: db.query(Attendance).filter(Attendance.org_id == o).count()
                for o in (a.org_id, b.org_id)} == att_before
        tries = db.query(CheckinAttempt).filter(CheckinAttempt.reason == "not_a_member").all()
        assert [(t.org_id, t.member_id) for t in tries] == [(b.org_id, None)]  # B's log, no A member id in it
    # gym A's owner can't read gym B's attempts, report or export, or move gym B's branch
    data = a.get("/checkins/review").json()
    with SessionLocal() as db:
        a_branches = {x.id for x in db.query(Branch).filter(Branch.org_id == a.org_id)}
    assert data["items"] and {i["branch_id"] for i in data["items"]} <= a_branches
    assert "not_a_member" not in [i["reason"] for i in data["items"]] and "Member 2" not in str(data)
    assert a.get("/checkins/review", params={"branch_id": b.ids["branch"]}).status_code == 404
    assert a.get("/exports/checkin-review.xlsx", params={"branch_id": b.ids["branch"]}).status_code == 404
    before = _snapshot(b.org_id)
    r = a.put(f"/branches/{b.ids['branch']}/checkin-settings", {"latitude": 1.5, "longitude": 1.5})
    assert r.status_code == 404
    spoof = Api(a.c)
    spoof.token, spoof.org_id = a.token, b.org_id
    assert spoof.get("/checkins/review").status_code == 403
    assert spoof.get("/exports/checkin-review.xlsx").status_code == 403
    assert spoof.put(f"/branches/{b.ids['branch']}/checkin-settings", {"latitude": 1.5, "longitude": 1.5}).status_code == 403
    assert _snapshot(b.org_id) == before
    # and gym B's owner does see the stranger's refused attempt, without learning who they are
    rb = b.get("/checkins/review", params={"reason": "not_a_member"}).json()
    assert rb["total"] == 1 and rb["items"][0]["member_name"] == "Not a member" and rb["items"][0]["phone"] is None


def test_manima_admin_routes_are_admin_only(gyms):
    a, _ = gyms
    tried = 0
    for method, path in _all_routes():
        if not path.startswith("/platform"):
            continue
        rel = path.replace("{org_id}", str(a.org_id)).replace("{key}", "pos").replace("{plan_id}", "1")
        resp = a.get(rel) if method == "GET" else a.delete(rel) if method == "DELETE" else \
            getattr(a, method.lower())(rel, {})
        assert resp.status_code == 403, (method, rel, resp.status_code)
        tried += 1
    assert tried >= 15, tried


def test_suspended_gym_is_locked_but_can_pay(client, admin, gyms):
    a, _ = gyms
    admin.patch(f"/platform/tenants/{a.org_id}", {"status": "suspended"})
    for path in ("/members", "/payments", "/dashboard", f"/members/{a.ids['member']}"):
        assert a.get(path).status_code == 402, path
    assert a.post("/members", {"full_name": "X Y", "phone": "9555555555"}).status_code == 402
    assert a.get("/billing/saas").status_code == 200  # owner can still pay to reactivate
    with SessionLocal() as db:
        from app.models import Branch
        code = db.get(Branch, a.ids["branch"]).code
    assert client.get(API + f"/public/branches/{code}").status_code == 404  # QR page goes dark
    ma = _member_login(client, a.ids["member_phone"])
    assert ma.post(f"/me/subscriptions/{a.ids['sub']}/pay").status_code == 404
    assert ma.get("/me/classes").json() == []


def test_support_access_is_audited(admin, gyms):
    a, _ = gyms
    admin.org_id = a.org_id
    assert admin.get("/members").status_code == 200
    admin.patch(f"/members/{a.ids['member']}", {"notes": "support fixed phone"})
    logs = admin.get("/platform/audit", params={"org_id": a.org_id}).json()
    assert any(l["action"] == "support.write" for l in (logs["items"] if isinstance(logs, dict) else logs))


def test_webhooks_need_a_valid_signature_and_stay_in_their_gym(client, gyms):
    a, b = gyms
    for path in (f"/webhooks/razorpay/gym/{b.org_id}", "/webhooks/razorpay/platform"):
        r = client.post(API + path, content=b'{"event":"payment_link.paid"}',
                        headers={"X-Razorpay-Signature": "forged"})
        assert r.status_code == 401


def test_tokens_cannot_be_forged_or_swapped(client, gyms):
    a, b = gyms
    s = get_settings()
    me = a.get("/auth/me").json()
    bad = [
        jwt.encode({"sub": str(me["id"]), "type": "access"}, "wrong-secret-wrong-secret-wrong-secret", "HS256"),
        jwt.encode({"sub": str(me["id"]), "type": "access"}, None, algorithm="none"),
        create_refresh_token(me["id"]),  # a refresh token is not an access token
        jwt.encode({"sub": str(me["id"]), "type": "access", "exp": datetime.now(timezone.utc) - timedelta(minutes=1)},
                   s.jwt_secret, s.jwt_algorithm),
        a.token[:-3] + ("aaa" if not a.token.endswith("aaa") else "bbb"),
    ]
    for tok in bad:
        r = client.get(API + "/auth/me", headers={"Authorization": f"Bearer {tok}"})
        assert r.status_code == 401, tok


def test_password_change_signs_out_old_tokens(client, gyms):
    a, _ = gyms
    old = a.token
    r = a.post("/auth/password/change", {"current_password": "OwnerPass123", "new_password": "NewOwnerPass456"})
    assert r.status_code == 200
    assert client.get(API + "/auth/me", headers={"Authorization": f"Bearer {old}"}).status_code == 401


def test_manima_admin_cannot_sign_in_with_sms_code(client, db):
    from app.models import User
    admin_user = db.scalar(select(User).where(User.is_platform_admin.is_(True)))
    admin_user.phone = "9876500000"
    db.commit()
    r = client.post(API + "/auth/otp/request", json={"phone": "9876500000"})
    code = r.json()["dev_otp"]
    r = client.post(API + "/auth/otp/verify", json={"phone": "9876500000", "code": code})
    assert r.status_code == 401 and "access_token" not in r.text


def test_rate_limits_cant_be_dodged(client, monkeypatch, gyms):
    a, _ = gyms
    # 1) changing the phone format doesn't reset the per-account wrong-password counter
    variants = ["9000000001", "+919000000001", "09000000001", "+91 90000 00001", "91-9000000001"]
    codes = []
    for i in range(12):
        codes.append(client.post(API + "/auth/login", json={"login": variants[i % len(variants)],
                                                             "password": "wrong-password"}).status_code)
    assert codes[-1] == 429, codes
    # 2) behind a proxy, a fake X-Forwarded-For doesn't give a fresh IP limit
    monkeypatch.setattr(get_settings(), "trust_proxy", True)
    codes = [client.post(API + "/public/signup", headers={"X-Forwarded-For": f"10.0.0.{i}, 203.0.113.9"},
                         json={"gym_name": "Spam"}).status_code for i in range(8)]
    assert 429 in codes, codes


def test_crash_resistance(client, gyms):
    a, _ = gyms
    assert a.get("/members/99999999999999").status_code == 400
    r = a.c.get(API + "/context", headers={"Authorization": f"Bearer {a.token}", "X-Org-Id": "99999999999999"})
    assert r.status_code == 422
    assert a.get("/notifications", params={"limit": -5}).status_code == 422
    assert client.post(API + "/auth/login", json={"login": "a@gyma.in", "password": "é" * 100}).status_code == 401
    big = "x" * 2_000_000
    assert a.patch(f"/members/{a.ids['member']}", {"notes": big}).status_code == 413
    r = a.get("/health")
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert client.get("/health/ready").json() == {"status": "ok"}


def test_exports_cant_carry_formulas(gyms):
    a, _ = gyms
    a.patch(f"/members/{a.ids['member']}", {"full_name": "=HYPERLINK(\"http://evil\",\"x\")"})
    import io

    from openpyxl import load_workbook
    r = a.get("/exports/members.xlsx")
    ws = load_workbook(io.BytesIO(r.content)).active
    names = [row[1].value for row in ws.iter_rows(min_row=2)]
    assert any(str(n).startswith("'=") for n in names), names
    assert all(row[1].data_type != "f" for row in ws.iter_rows(min_row=2))


def test_branding_is_validated(gyms):
    a, _ = gyms
    bad = [{"primary_color": "red;background:url(x)"}, {"logo_url": "javascript:alert(1)"},
           {"logo_url": "https://x.in/a.png", "script": "<script>"}]
    for branding in bad:
        assert a.patch("/settings", {"branding": branding}).status_code == 422, branding
    assert a.patch("/settings", {"branding": {"primary_color": "#ff6600", "logo_url": "https://x.in/a.png"}}).status_code == 200
    assert a.patch("/settings", {"email": "", "phone": ""}).status_code == 200
    assert a.get("/settings").json()["email"] == "a@gyma.in"
