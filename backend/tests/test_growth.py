"""Phase 5 growth (all opt-in): message automation, bulk messages + log, coupons, invite a friend."""
from datetime import date, timedelta

import pytest
from conftest import API, Api, signup

from app.core.db import SessionLocal
from app.jobs.daily import member_reminders
from app.models import MemberSubscription, Notification, Organization, SubscriptionStatus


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
    owner = signup(client, plan="premium")  # premium has WhatsApp reminders
    _enable(admin, owner, "message_automation", "bulk_messages", "coupons", "referrals")
    owner.plan = owner.get("/membership-plans").json()[0]
    owner.code = owner.get("/context").json()["gym_code"]
    assert owner.post("/growth/message-rules/accept").status_code == 200  # shared-number rules (message_safety)
    with SessionLocal() as db:
        db.get(Organization, owner.org_id).message_credits = 100
        db.commit()
    return owner


def _member(gym, name, phone, paid=True):
    m = gym.post("/members", {"full_name": name, "phone": phone}).json()
    if paid:
        r = gym.post(f"/members/{m['id']}/subscriptions", {"plan_id": gym.plan["id"], "payment": {"amount": 1}})
        assert r.status_code == 201, r.text
        m["sub_id"] = r.json()["subscription"]["id"]
    return m


def _end(sub_id, end: date):
    with SessionLocal() as db:
        s = db.get(MemberSubscription, sub_id)
        s.start_date, s.end_date = end - timedelta(days=29), end
        if end < date.today():
            s.status = SubscriptionStatus.expired
        db.commit()


def _sent(org_id, template=None):
    with SessionLocal() as db:
        q = db.query(Notification).filter(Notification.org_id == org_id)
        if template:
            q = q.filter(Notification.template == template)
        return q.all()


def test_off_by_default(client):
    owner = signup(client, plan="premium")
    for path in ("/growth/automations", "/coupons", "/referrals", "/growth/campaigns", "/growth/log"):
        assert owner.get(path).status_code == 402, path
    plan = owner.get("/membership-plans").json()[0]
    m = owner.post("/members", {"full_name": "Asha Rani", "phone": "9811100009"}).json()
    r = owner.post(f"/members/{m['id']}/subscriptions", {"plan_id": plan["id"], "coupon_code": "ANY"})
    assert r.status_code == 400


def test_automation_rules_reword_and_switch_off(gym):
    rules = {r["key"]: r for r in gym.get("/growth/automations").json()["rules"]}
    assert rules["renewal"]["on"] and rules["renewal"]["days"] == [7, 3, 1] and not rules["welcome"]["on"]
    assert gym.put("/growth/automations/renewal", {"on": True, "days": [5],
                                                    "text": "Hey {name}! {plan} ends {end_date}. {unknown} stays"}).status_code == 200
    assert gym.put("/growth/automations/birthday", {"on": False}).status_code == 200
    a = _member(gym, "Ravi Teja", "9811100001")
    _end(a["sub_id"], date.today() + timedelta(days=5))
    b = _member(gym, "Kiran K", "9811100002")
    _end(b["sub_id"], date.today() + timedelta(days=7))  # 7 is no longer a reminder day
    with SessionLocal() as db:
        member_reminders(db, db.get(Organization, gym.org_id), date.today())
        db.commit()
    msgs = _sent(gym.org_id, "gym_message")
    assert len(msgs) == 1 and msgs[0].recipient == "9811100001"
    assert msgs[0].payload["text"].startswith("Hey Ravi! ") and "{unknown} stays" in msgs[0].payload["text"]
    assert not _sent(gym.org_id, "renewal_due")


def test_win_back_with_coupon(gym):
    assert gym.put("/growth/automations/win_back", {"on": True, "days": [7], "coupon_code": "NOPE"}).status_code == 400
    assert gym.post("/coupons", {"code": "comeback-20", "kind": "percent", "value": 20}).status_code == 201
    assert gym.put("/growth/automations/win_back", {"on": True, "days": [7], "coupon_code": "comeback20"}).status_code == 200
    a = _member(gym, "Ravi Teja", "9811100001")
    _end(a["sub_id"], date.today() - timedelta(days=7))
    b = _member(gym, "Kiran K", "9811100002")  # ended 7 days ago but renewed: no win-back
    _end(b["sub_id"], date.today() - timedelta(days=7))
    gym.post(f"/members/{b['id']}/subscriptions", {"plan_id": gym.plan["id"]})
    for _ in range(2):  # running the job twice sends once
        with SessionLocal() as db:
            member_reminders(db, db.get(Organization, gym.org_id), date.today())
            db.commit()
    msgs = _sent(gym.org_id, "win_back")
    assert len(msgs) == 1 and msgs[0].recipient == "9811100001"
    assert "COMEBACK20" in msgs[0].payload["offer"] and "20% off" in msgs[0].payload["offer"]


def test_bulk_preview_send_and_log(gym, client, admin):
    a = _member(gym, "Ravi Teja", "9811100001")
    _end(a["sub_id"], date.today() + timedelta(days=3))
    _member(gym, "Kiran K", "9811100002")
    _member(gym, "Old Timer", "9811100003", paid=False)
    pv = gym.post("/growth/audience", {"audience": "expiring", "days": 7}).json()
    assert pv["count"] == 1 and pv["sample"][0]["name"] == "Ravi Teja" and "whatsapp" in pv["channels"]
    assert gym.post("/growth/audience", {"audience": "active"}).json()["count"] == 2
    assert gym.post("/growth/audience", {"audience": "all"}).json()["count"] == 3
    body = {"audience": "active", "channel": "whatsapp", "text": "Hi {name}, {gym} is open on Sunday!"}
    r = gym.post("/growth/campaigns", body)
    assert r.status_code == 201, r.text
    assert r.json()["campaign"]["recipients"] == 2 and r.json()["campaign"]["stats"]["queued"] == 2
    msgs = _sent(gym.org_id, "gym_message")
    assert {m.payload["text"] for m in msgs} == {"Hi Ravi, Power Fit is open on Sunday!", "Hi Kiran, Power Fit is open on Sunday!"}
    assert all(m.campaign_id == r.json()["campaign"]["id"] for m in msgs)
    log = gym.get("/growth/log").json()
    assert log["items"][0]["kind"] == "Message" and log["items"][0]["recipient"].startswith("••••••")
    assert log["items"][0]["text"].startswith("Hi ") and log["last_30_days"]["queued"] >= 2
    # desk-phone links send nothing and cost nothing
    links = gym.post("/growth/campaigns", {**body, "channel": "phone"}).json()
    assert links["mode"] == "phone" and links["links"][0]["url"].startswith("https://wa.me/91")
    # not enough credits
    with SessionLocal() as db:
        db.get(Organization, gym.org_id).message_credits = 1
        db.commit()
    assert "credits" in gym.post("/growth/campaigns", body).json()["detail"]


def test_coupons_at_the_desk(gym):
    assert gym.post("/coupons", {"code": "NEW500", "kind": "flat", "value": 500, "max_uses": 1}).status_code == 201
    assert gym.post("/coupons", {"code": "new500", "kind": "flat", "value": 100}).status_code == 400  # duplicate
    assert gym.post("/coupons", {"code": "BAD", "kind": "percent", "value": 150}).status_code == 400
    a = _member(gym, "Ravi Teja", "9811100001", paid=False)
    b = _member(gym, "Kiran K", "9811100002", paid=False)
    chk = gym.post("/coupons/check", {"code": "new500", "plan_id": gym.plan["id"], "member_id": a["id"]}).json()
    price = float(chk["price"])
    assert float(chk["discount"]) == min(500, price)
    r = gym.post(f"/members/{a['id']}/subscriptions", {"plan_id": gym.plan["id"], "coupon_code": "NEW500"})
    assert r.status_code == 201, r.text
    assert float(r.json()["subscription"]["discount"]) == min(500, price)
    r = gym.post(f"/members/{b['id']}/subscriptions", {"plan_id": gym.plan["id"], "coupon_code": "NEW500"})
    assert r.status_code == 400 and "used up" in r.json()["detail"]
    c = gym.get("/coupons").json()[0]
    assert c["used_count"] == 1 and float(c["discount_given"]) == min(500, price)
    # plan restriction and dates
    other = gym.post("/membership-plans", {"name": "Annual", "duration_days": 365, "price": 9000}).json()
    gym.post("/coupons", {"code": "ANNUAL10", "kind": "percent", "value": 10, "plan_ids": [other["id"]],
                          "valid_to": str(date.today() - timedelta(days=1))})
    r = gym.post("/coupons/check", {"code": "ANNUAL10", "plan_id": other["id"]})
    assert r.status_code == 400 and "expired" in r.json()["detail"]


def test_invite_a_friend(gym, client, admin):
    _enable(admin, gym, "crm", "member_app")
    gym.put("/referrals/settings", {"reward_days": 10, "friend_offer": "First week free"})
    ravi = _member(gym, "Ravi Teja", "9811100001")
    app = _login(client, "9811100001")
    inv = app.get("/me/invite").json()
    assert len(inv) == 1 and inv[0]["invite"]["reward_days"] == 10
    url = inv[0]["invite"]["url"]
    ref = url.split("ref=")[1]
    info = client.get(f"{API}/public/enquiry/{gym.code}", params={"ref": ref}).json()
    assert info["invited_by"] == "Ravi" and info["friend_offer"] == "First week free"
    # the member's own number doesn't count as a referral
    client.post(f"{API}/public/enquiry/{gym.code}", json={"full_name": "Ravi Teja", "phone": "9811100001", "ref": ref})
    assert client.post(f"{API}/public/enquiry/{gym.code}",
                       json={"full_name": "Sita Devi", "phone": "9811100005", "ref": ref}).status_code == 201
    leads = {l["full_name"]: l for l in gym.get("/leads").json()}
    assert leads["Sita Devi"]["source"] == "referral"
    with SessionLocal() as db:
        before = db.get(MemberSubscription, ravi["sub_id"]).end_date
    r = gym.post("/members", {"full_name": "Sita Devi", "phone": "9811100005", "lead_id": leads["Sita Devi"]["id"]})
    assert r.status_code == 201
    with SessionLocal() as db:
        assert db.get(MemberSubscription, ravi["sub_id"]).end_date == before + timedelta(days=10)
    assert _sent(gym.org_id, "referral_reward")[0].payload["friend"] == "Sita"
    ref_list = gym.get("/referrals").json()
    assert ref_list["joined"] == 1 and ref_list["days_given"] == 10 and ref_list["top"][0]["name"] == "Ravi Teja"
    inv = app.get("/me/invite").json()[0]["invite"]
    assert inv["joined"] == 1 and inv["days_earned"] == 10 and inv["invited"] >= 1


def test_offers_in_member_app(gym, client, admin):
    _enable(admin, gym, "member_app")
    _member(gym, "Ravi Teja", "9811100001")
    gym.post("/coupons", {"code": "SUMMER", "kind": "percent", "value": 15, "show_in_app": True, "description": "Summer offer"})
    gym.post("/coupons", {"code": "HIDDEN", "kind": "percent", "value": 50})
    offers = _login(client, "9811100001").get("/me/invite").json()[0]["offers"]
    assert [o["code"] for o in offers] == ["SUMMER"] and offers[0]["label"] == "15% off"
