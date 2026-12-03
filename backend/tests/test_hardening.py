"""Production fixes: password change/reset, rate limiting, payment void/refund, frozen auto-resume."""
from datetime import date, timedelta

from conftest import API, Api, signup

from app.jobs.daily import run_all
from app.models import MemberSubscription


def _member_with_paid_sub(owner: Api, price=2000, paid=2000, **plan_kw):
    m = owner.post("/members", {"full_name": "Anil Reddy", "phone": "9888800001"}).json()
    plan = owner.post("/membership-plans", {"name": "Monthly", "duration_days": 30, "price": price, **plan_kw}).json()
    r = owner.post(f"/members/{m['id']}/subscriptions",
                   {"plan_id": plan["id"], "payment": {"amount": paid, "method": "cash"}})
    assert r.status_code == 201, r.text
    return m, r.json()["subscription"], r.json()["payment"]


# ---------------- passwords ----------------
def test_change_password_signs_out_other_sessions(client):
    owner = signup(client)
    other_device = Api(client).login("owner@pf.in", "OwnerPass123")
    r = owner.post("/auth/password/change", {"current_password": "wrong", "new_password": "NewPass1234"})
    assert r.status_code == 400
    r = owner.post("/auth/password/change", {"current_password": "OwnerPass123", "new_password": "NewPass1234"})
    assert r.status_code == 200, r.text
    owner.token = r.json()["access_token"]
    assert owner.get("/auth/me").status_code == 200  # this device continues with the fresh token
    assert other_device.get("/auth/me").status_code == 401  # other device signed out
    assert client.post(API + "/auth/login", json={"login": "owner@pf.in", "password": "OwnerPass123"}).status_code == 401
    Api(client).login("owner@pf.in", "NewPass1234")


def test_forgot_and_reset_password(client):
    signup(client)
    # unknown accounts get the same answer (no account probing)
    r = client.post(API + "/auth/password/forgot", json={"login": "nobody@x.in"})
    assert r.status_code == 200 and "dev_code" not in r.json()
    r = client.post(API + "/auth/password/forgot", json={"login": "OWNER@pf.in"})
    assert r.status_code == 200 and r.json()["channel"] == "email"
    code = r.json()["dev_code"]
    bad = client.post(API + "/auth/password/reset", json={"login": "owner@pf.in", "code": "000000" if code != "000000"
                                                          else "111111", "new_password": "Reset12345"})
    assert bad.status_code == 400
    r = client.post(API + "/auth/password/reset", json={"login": "owner@pf.in", "code": code, "new_password": "Reset12345"})
    assert r.status_code == 200 and r.json()["access_token"]
    # code is single-use
    again = client.post(API + "/auth/password/reset", json={"login": "owner@pf.in", "code": code, "new_password": "X1234567"})
    assert again.status_code == 400
    Api(client).login("owner@pf.in", "Reset12345")
    # reset by phone works too
    r = client.post(API + "/auth/password/forgot", json={"login": "+91 90000 00001"})
    assert r.json()["dev_code"]


# ---------------- rate limiting ----------------
def test_login_lockout_after_failed_attempts(client):
    signup(client)
    for _ in range(10):
        r = client.post(API + "/auth/login", json={"login": "owner@pf.in", "password": "bad-password"})
        assert r.status_code == 401
    r = client.post(API + "/auth/login", json={"login": "owner@pf.in", "password": "OwnerPass123"})
    assert r.status_code == 429 and r.json()["detail"]["code"] == "rate_limited"


def test_successful_logins_are_not_counted_as_failures(client):
    signup(client)
    for _ in range(12):
        Api(client).login("owner@pf.in", "OwnerPass123")


def test_otp_request_limited_per_phone(client):
    owner = signup(client)
    owner.post("/members", {"full_name": "Anil Reddy", "phone": "9777700001"})
    from app.core.db import engine
    from sqlalchemy import text
    codes = []
    for i in range(6):
        with engine.begin() as c:  # skip the 30-second resend wait
            c.execute(text("UPDATE otp_codes SET created_at = created_at - interval '1 minute'"))
        codes.append(client.post(API + "/auth/otp/request", json={"phone": "9777700001"}).status_code)
    assert codes[:5] == [200] * 5 and codes[5] == 429


def test_signup_limited_per_ip(client):
    for i in range(5):
        r = client.post(API + "/public/signup", json={
            "gym_name": f"Gym {i}", "owner_name": "Owner", "email": f"o{i}@g.in", "phone": f"900000010{i}",
            "password": "OwnerPass123", "area": "Ameerpet"})
        assert r.status_code == 201, r.text
    r = client.post(API + "/public/signup", json={
        "gym_name": "Gym 6", "owner_name": "Owner", "email": "o6@g.in", "phone": "9000000106",
        "password": "OwnerPass123", "area": "Ameerpet"})
    assert r.status_code == 429 and "Retry-After" in r.headers


def test_forwarded_ip_only_trusted_when_configured(client, monkeypatch):
    from app.core.config import get_settings
    from app.core.ratelimit import client_ip

    class Req:
        # the caller typed 1.2.3.4; our proxy (127.0.0.1) appended the address it really saw, 203.0.113.7
        headers = {"x-forwarded-for": "1.2.3.4, 203.0.113.7"}
        client = type("C", (), {"host": "127.0.0.1"})()

    assert client_ip(Req()) == "127.0.0.1"
    monkeypatch.setattr(get_settings(), "trust_proxy", True)
    assert client_ip(Req()) == "203.0.113.7"  # right-most entry: the part the caller can't fake


# ---------------- payment void / refund ----------------
def test_void_payment_restores_due_and_revenue(client):
    owner = signup(client)
    m, sub, pay = _member_with_paid_sub(owner)
    assert owner.get("/payments").json()["total_amount"] == 2000
    r = owner.post(f"/payments/{pay['id']}/void", {"reason": "Wrong member"})
    assert r.status_code == 200 and r.json()["status"] == "void" and r.json()["net_amount"] == 0
    assert owner.post(f"/payments/{pay['id']}/void", {"reason": "again"}).status_code == 400
    assert owner.get("/payments").json()["total_amount"] == 0
    assert owner.get("/dashboard").json()["revenue_today"] == 0
    detail = owner.get(f"/members/{m['id']}").json()
    assert detail["subscription"]["amount_due"] == 2000
    receipt = owner.get(f"/payments/{pay['id']}/receipt").text
    assert "VOID" in receipt and "Wrong member" in receipt
    assert owner.get("/payments", params={"status": "void"}).json()["count"] == 1


def test_partial_and_full_refund(client):
    owner = signup(client)
    m, sub, pay = _member_with_paid_sub(owner)
    r = owner.post(f"/payments/{pay['id']}/refund", {"amount": 500, "reason": "Discount promised"})
    assert r.status_code == 200 and r.json()["status"] == "paid" and r.json()["net_amount"] == 1500
    assert owner.post(f"/payments/{pay['id']}/refund", {"amount": 1600, "reason": "too much"}).status_code == 400
    assert owner.post(f"/payments/{pay['id']}/void", {"reason": "nope"}).status_code == 400
    r = owner.post(f"/payments/{pay['id']}/refund", {"amount": 1500, "reason": "Member left"})
    assert r.json()["status"] == "refunded" and r.json()["net_amount"] == 0
    assert owner.get("/payments").json()["total_amount"] == 0


def test_front_desk_cannot_void(client):
    owner = signup(client, plan="plus")
    branch = owner.get("/branches").json()[0]
    owner.post("/staff", {"full_name": "Desk", "phone": "9666600001", "password": "DeskPass123",
                          "role": "front_desk", "branch_id": branch["id"]})
    m, sub, pay = _member_with_paid_sub(owner)
    desk = Api(client).login("9666600001", "DeskPass123")
    desk.org_id = owner.org_id
    assert desk.post(f"/payments/{pay['id']}/void", {"reason": "oops"}).status_code == 403


# ---------------- freeze ----------------
def test_frozen_membership_auto_resumes_when_allowance_used(client, db):
    owner = signup(client, plan="plus")
    m, sub, _ = _member_with_paid_sub(owner, max_freeze_days=10)
    owner.post(f"/subscriptions/{sub['id']}/freeze")
    s = db.get(MemberSubscription, sub["id"])
    s.frozen_from = date.today() - timedelta(days=5)
    db.commit()
    assert run_all(db)["auto_unfrozen"] == 0  # still inside the allowance
    s.frozen_from = date.today() - timedelta(days=12)
    db.commit()
    assert run_all(db)["auto_unfrozen"] == 1
    db.refresh(s)
    assert s.status.value == "active" and s.freeze_days_used == 10
    assert s.end_date == date.fromisoformat(sub["end_date"]) + timedelta(days=10)
