"""SMS (MSG91), WhatsApp Cloud API and Razorpay — providers are faked at the HTTP layer."""
import hashlib
import hmac
import json
from datetime import date, timedelta
from types import SimpleNamespace

import pytest
from conftest import API, Api, signup

from app.core.config import get_settings
from app.integrations import msg91, razorpay, whatsapp
from app.jobs.daily import run_all
from app.models import Notification, Organization


class FakeHttp:
    """Stands in for the `httpx` module inside an integration module."""

    def __init__(self, response: dict | None = None, status: int = 200):
        self.calls: list[dict] = []
        self.response, self.status = response or {}, status

    def post(self, url, **kw):
        self.calls.append({"url": url, **kw})
        body = self.response(url, kw) if callable(self.response) else self.response
        return SimpleNamespace(status_code=self.status, json=lambda: body, text=json.dumps(body))


@pytest.fixture
def settings(monkeypatch):
    s = get_settings()

    def set_(**kw):
        for k, v in kw.items():
            monkeypatch.setattr(s, k, v)
    return set_


def _member_due(owner: Api, phone="9444400001", price=1500, days=8, **mkw):
    m = owner.post("/members", {"full_name": "Anil Reddy", "phone": phone, **mkw}).json()
    plan = owner.post("/membership-plans", {"name": "Plan", "duration_days": days, "price": price}).json()
    sub = owner.post(f"/members/{m['id']}/subscriptions", {"plan_id": plan["id"]}).json()["subscription"]
    return m, sub


# ---------------- SMS / WhatsApp ----------------
def test_msg91_sends_flow_with_variables(client, db, settings, monkeypatch):
    fake = FakeHttp({"type": "success", "message": "req-1"})
    monkeypatch.setattr(msg91, "httpx", fake)
    settings(sms_provider="msg91", msg91_auth_key="AUTH", msg91_templates={"renewal_due": "FLOW1"})
    owner = signup(client, plan="plus")
    _member_due(owner)
    run_all(db)
    n = db.query(Notification).filter_by(template="renewal_due").one()
    assert n.status == "sent", n.error
    call = fake.calls[0]
    assert call["url"].endswith("/flow/") and call["headers"]["authkey"] == "AUTH"
    rec = call["json"]["recipients"][0]
    assert call["json"]["template_id"] == "FLOW1" and rec["mobiles"] == "919444400001"
    assert rec["VAR1"] == "Anil" and rec["name"] == "Anil" and rec["gym"] == "Power Fit"


def test_unmapped_template_is_skipped_and_not_charged(client, db, settings, monkeypatch):
    monkeypatch.setattr(msg91, "httpx", FakeHttp({"type": "success"}))
    settings(sms_provider="msg91", msg91_auth_key="AUTH", msg91_templates={})
    owner = signup(client, plan="plus")
    _member_due(owner)
    credits = db.get(Organization, owner.org_id).message_credits
    stats = run_all(db)
    n = db.query(Notification).filter_by(template="renewal_due").one()
    assert n.status == "skipped" and "MSG91_TEMPLATES" in n.error and stats["skipped"] >= 1
    db.expire_all()
    assert db.get(Organization, owner.org_id).message_credits == credits


def test_provider_error_marks_failed(client, db, settings, monkeypatch):
    monkeypatch.setattr(msg91, "httpx", FakeHttp({"type": "error", "message": "Invalid template"}, status=400))
    settings(sms_provider="msg91", msg91_auth_key="AUTH", msg91_templates={"renewal_due": "FLOW1"})
    owner = signup(client, plan="plus")
    _member_due(owner)
    run_all(db)
    n = db.query(Notification).filter_by(template="renewal_due").one()
    assert n.status == "failed" and "Invalid template" in n.error


def test_whatsapp_template_message(client, db, settings, monkeypatch):
    fake = FakeHttp({"messages": [{"id": "wamid.1"}]})
    monkeypatch.setattr(whatsapp, "httpx", fake)
    settings(whatsapp_provider="meta", whatsapp_token="TOK", whatsapp_phone_number_id="123",
             whatsapp_templates={"renewal_due": "gym_renewal"})
    owner = signup(client, plan="premium")
    _member_due(owner)
    run_all(db)
    n = db.query(Notification).filter_by(template="renewal_due").one()
    assert n.channel == "whatsapp" and n.status == "sent", n.error
    call = fake.calls[0]
    assert call["url"].endswith("/123/messages") and call["headers"]["Authorization"] == "Bearer TOK"
    tpl = call["json"]["template"]
    assert call["json"]["to"] == "919444400001" and tpl["name"] == "gym_renewal"
    params = [p["text"] for p in tpl["components"][0]["parameters"]]
    assert params[0] == "Anil" and params[2] == "Power Fit"  # name, plan, gym, end_date order


def test_otp_falls_back_to_whatsapp_when_sms_not_ready(client, settings, monkeypatch):
    fake = FakeHttp({"messages": [{"id": "wamid.2"}]})
    monkeypatch.setattr(whatsapp, "httpx", fake)
    settings(whatsapp_provider="meta", whatsapp_token="TOK", whatsapp_phone_number_id="123",
             whatsapp_templates={"otp": "gym_login_code"})
    owner = signup(client)
    owner.post("/members", {"full_name": "Anil Reddy", "phone": "9777700001"})
    r = client.post(API + "/auth/otp/request", json={"phone": "9777700001"})
    assert r.status_code == 200
    comps = fake.calls[0]["json"]["template"]["components"]
    assert comps[0]["parameters"][0]["text"] == r.json()["dev_otp"] and comps[1]["type"] == "button"


def test_prod_without_provider_never_fakes_delivery(client, db, settings):
    owner = signup(client, plan="plus")
    _member_due(owner)
    settings(environment="prod")
    run_all(db)
    n = db.query(Notification).filter_by(template="renewal_due").one()
    assert n.status == "skipped"


def test_admin_integration_status(admin, settings):
    settings(sms_provider="msg91", msg91_auth_key="A", msg91_templates={"otp": "F"})
    r = admin.get("/platform/integrations").json()
    assert r["sms"]["ready"] and r["sms"]["otp_ready"] and "renewal_due" in r["sms"]["templates_missing"]
    assert not r["razorpay_saas"]["ready"] and not r["gym_secrets"]["ready"]


# ---------------- Razorpay: member payments ----------------
def _sign(body: bytes, secret: str) -> str:
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def _paid_event(link_id: str, amount_paise: int, pay_id="pay_1") -> bytes:
    return json.dumps({"event": "payment_link.paid", "payload": {
        "payment_link": {"entity": {"id": link_id, "amount_paid": amount_paise, "status": "paid"}},
        "payment": {"entity": {"id": pay_id, "amount": amount_paise}}}}).encode()


@pytest.fixture
def rzp(monkeypatch):
    counter = {"n": 0}

    def respond(url, kw):
        counter["n"] += 1
        return {"id": f"plink_{counter['n']}", "short_url": f"https://rzp.io/i/{counter['n']}", "status": "created"}
    fake = FakeHttp(respond)
    monkeypatch.setattr(razorpay, "httpx", fake)
    return fake


def test_online_payments_off_by_default(client):
    owner = signup(client, plan="premium")
    assert "online_payments" not in owner.get("/context").json()["features"]
    r = owner.put("/integrations/razorpay", {"key_id": "rzp_test_abcdef123", "key_secret": "secret123",
                                             "webhook_secret": "whsec1"})
    assert r.status_code == 402


def test_member_online_payment_end_to_end(client, admin, settings, rzp):
    settings(secrets_key="test-secrets-key-0123456789")
    owner = signup(client, plan="plus")
    admin.put(f"/platform/tenants/{owner.org_id}/features/online_payments", {"enabled": True})
    m, sub = _member_due(owner, price=1500)
    # not connected yet
    assert owner.post(f"/subscriptions/{sub['id']}/payment-link", {}).status_code == 400
    r = owner.put("/integrations/razorpay", {"key_id": "rzp_test_abcdef123", "key_secret": "secret123",
                                             "webhook_secret": "whsec1"})
    assert r.status_code == 200 and "secret123" not in r.text
    info = owner.get("/integrations").json()["razorpay"]
    assert info["connected"] and info["mode"] == "test" and info["webhook_url"].endswith(f"/gym/{owner.org_id}")

    r = owner.post(f"/subscriptions/{sub['id']}/payment-link", {"amount": 2000})
    assert r.status_code == 400  # more than due
    r = owner.post(f"/subscriptions/{sub['id']}/payment-link", {})
    assert r.status_code == 201, r.text
    link = r.json()
    assert link["amount"] == 1500 and link["short_url"].startswith("https://rzp.io")
    sent = rzp.calls[0]
    assert sent["auth"] == ("rzp_test_abcdef123", "secret123") and sent["json"]["amount"] == 150000

    body = _paid_event("plink_1", 150000)
    url = f"{API}/webhooks/razorpay/gym/{owner.org_id}"
    assert client.post(url, content=body, headers={"X-Razorpay-Signature": "bad"}).status_code == 401
    r = client.post(url, content=body, headers={"X-Razorpay-Signature": _sign(body, "whsec1")})
    assert r.status_code == 200 and r.json()["payment"]["method"] == "online"
    # Razorpay retries: recorded once
    r = client.post(url, content=body, headers={"X-Razorpay-Signature": _sign(body, "whsec1")})
    assert r.json().get("duplicate") is True
    detail = owner.get(f"/members/{m['id']}").json()
    assert detail["subscription"]["amount_due"] == 0 and len(detail["payments"]) == 1
    assert owner.get("/payment-links", params={"status": "paid"}).json()[0]["payment_id"]


def test_member_pays_from_app(client, admin, settings, rzp):
    settings(secrets_key="test-secrets-key-0123456789")
    owner = signup(client, plan="plus")
    admin.put(f"/platform/tenants/{owner.org_id}/features/online_payments", {"enabled": True})
    owner.put("/integrations/razorpay", {"key_id": "rzp_live_abcdef123", "key_secret": "secret123",
                                         "webhook_secret": "whsec1"})
    m, sub = _member_due(owner, phone="9777700005")
    otp = client.post(API + "/auth/otp/request", json={"phone": "9777700005"}).json()["dev_otp"]
    member = Api(client)
    member.token = client.post(API + "/auth/otp/verify", json={"phone": "9777700005", "code": otp}).json()["access_token"]
    r1 = member.post(f"/me/subscriptions/{sub['id']}/pay")
    assert r1.status_code == 201, r1.text
    r2 = member.post(f"/me/subscriptions/{sub['id']}/pay")
    assert r2.json()["id"] == r1.json()["id"]  # reuses the open link
    stranger = signup(client, gym="Iron", email="i@i.in", phone="9000000009")
    assert stranger.post(f"/me/subscriptions/{sub['id']}/pay").status_code == 404


# ---------------- Razorpay: gyms paying Gymozo ----------------
def test_suspended_gym_pays_online_and_reactivates(client, db, settings, rzp):
    owner = signup(client, plan="plus")
    org = db.get(Organization, owner.org_id)
    org.trial_ends_at = date.today() - timedelta(days=1)
    db.commit()
    run_all(db)
    assert owner.get("/members").status_code == 402
    assert owner.get("/billing/saas").json()["pay_online_available"] is False
    assert owner.post("/billing/saas/pay-link", {"periods": 1}).status_code == 400
    settings(razorpay_key_id="rzp_live_manima", razorpay_key_secret="msecret", razorpay_webhook_secret="mwh")
    r = owner.post("/billing/saas/pay-link", {"periods": 2})
    assert r.status_code == 201 and r.json()["amount"] == 4998
    body = _paid_event("plink_1", 499800, "pay_saas")
    r = client.post(f"{API}/webhooks/razorpay/platform", content=body,
                    headers={"X-Razorpay-Signature": _sign(body, "mwh")})
    assert r.status_code == 200, r.text
    assert owner.get("/members").status_code == 200
    s = owner.get("/billing/saas").json()
    assert s["status"] == "active" and s["invoices"][0]["method"] == "razorpay"


def test_only_owner_manages_saas_billing(client):
    owner = signup(client, plan="plus")
    branch = owner.get("/branches").json()[0]
    owner.post("/staff", {"full_name": "Mgr", "phone": "9666600002", "password": "MgrPass1234", "role": "manager",
                          "branch_id": branch["id"]})
    mgr = Api(client).login("9666600002", "MgrPass1234")
    mgr.org_id = owner.org_id
    assert mgr.get("/billing/saas").status_code == 403


def test_password_reset_whatsapp_sends_only_the_code(client, settings, monkeypatch):
    """Authentication templates take the code as their only variable; extra body params are rejected by Meta."""
    fake = FakeHttp({"messages": [{"id": "wamid.3"}]})
    monkeypatch.setattr(whatsapp, "httpx", fake)
    settings(whatsapp_provider="meta", whatsapp_token="TOK", whatsapp_phone_number_id="123",
             whatsapp_templates={"password_reset": "gym_reset_code"})
    whatsapp.send_template("9777700002", "password_reset", {"code": "123456", "minutes": 15})
    comps = fake.calls[0]["json"]["template"]["components"]
    assert [p["text"] for p in comps[0]["parameters"]] == ["123456"]
    assert comps[1]["parameters"][0]["text"] == "123456"


def test_whatsapp_params_have_no_line_breaks(settings, monkeypatch):
    fake = FakeHttp({"messages": [{"id": "wamid.4"}]})
    monkeypatch.setattr(whatsapp, "httpx", fake)
    settings(whatsapp_provider="meta", whatsapp_token="TOK", whatsapp_phone_number_id="123",
             whatsapp_templates={"gym_message": "gym_message"})
    whatsapp.send_template("9777700003", "gym_message", {"text": "Gym closed Sunday.\n\nOpen Monday     6 AM\t!"})
    params = fake.calls[0]["json"]["template"]["components"][0]["parameters"]
    assert params[0]["text"] == "Gym closed Sunday. Open Monday 6 AM !"
