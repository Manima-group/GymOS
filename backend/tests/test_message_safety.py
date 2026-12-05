"""Shared WhatsApp number safety: content filter, daily limits, quality pause, Manima's per-gym switch."""
from datetime import date, timedelta

import pytest
from conftest import signup

from app.core import message_safety as safety
from app.core.db import SessionLocal, utcnow
from app.jobs.daily import member_reminders
from app.models import MemberSubscription, MessageBlock, Notification, Organization, SubscriptionStatus
from app.modules.notify import dispatch_queued


@pytest.fixture
def gym(client, admin):
    owner = signup(client, plan="premium")
    for k in ("message_automation", "bulk_messages"):
        assert admin.put(f"/platform/tenants/{owner.org_id}/features/{k}", {"enabled": True}).status_code == 200
    owner.plan = owner.get("/membership-plans").json()[0]
    with SessionLocal() as db:
        db.get(Organization, owner.org_id).message_credits = 5000
        db.commit()
    return owner


def _member(gym, name, phone, end: date | None = None):
    m = gym.post("/members", {"full_name": name, "phone": phone}).json()
    r = gym.post(f"/members/{m['id']}/subscriptions", {"plan_id": gym.plan["id"], "payment": {"amount": 1}})
    assert r.status_code == 201, r.text
    if end:
        with SessionLocal() as db:
            s = db.get(MemberSubscription, r.json()["subscription"]["id"])
            s.start_date, s.end_date = end - timedelta(days=29), end
            if end < date.today():
                s.status = SubscriptionStatus.expired
            db.commit()
    return m


BULK = {"audience": "active", "channel": "whatsapp", "text": "Hi {name}, {gym} is open on Sunday!"}


@pytest.mark.parametrize("text", [
    "You are a f.u.c.k.i.n.g idiot", "sh1t happens", "chutiya", "Madarchod", "lanja", "నీయమ్మ", "मादरचोद",
    "Vote for BJP", "Join our casino night", "Free porn", "Bitchesss", "dengutha", "లంజకొడుకు",
])
def test_filter_catches(text):
    assert safety.bad_words(text), text


@pytest.mark.parametrize("text", [
    "Hi {name}, your plan ends on {end_date}. Renew for ₹1500!", "Classes at 6 am, assess your progress",
    "Unisex gym, new class timings", "Leave it to us, chod do worries", "Good morning, sir! Session at 7.",
    "Welcome Kamini, see you tomorrow", "Rs 999 for 3 months, 50% off", "మీ జిమ్ రేపు తెరిచి ఉంటుంది",
    "आपका जिम कल खुला है",
])
def test_filter_lets_normal_messages_through(text):
    assert not safety.bad_words(text), text


def test_links_and_phone_numbers(gym):
    with SessionLocal() as db:
        org = db.get(Organization, gym.org_id)
        org.phone = "9849012345"
        db.commit()
        assert safety.check_text(db, org, "Visit https://bit.ly/abc for offers")
        assert safety.check_text(db, org, "Call 98765 43210 for loans")
        assert not safety.check_text(db, org, "Call us on 98490 12345 or see instagram.com/powerfit")
        assert not safety.check_text(db, org, "Location: https://maps.app.goo.gl/xyz. Email owner@pf.in")


def test_owner_must_accept_rules_and_bad_words_are_blocked_and_logged(gym, admin):
    _member(gym, "Ravi Teja", "9811100001")
    r = gym.post("/growth/campaigns", BULK)
    assert r.status_code == 400 and "rules" in r.json()["detail"]
    st = gym.get("/growth/safety").json()
    assert not st["rules_accepted"] and len(st["rules"]) == 5
    assert gym.post("/growth/message-rules/accept").json()["rules_accepted"]
    r = gym.post("/growth/campaigns", {**BULK, "text": "Pay up you bastards or else"})
    assert r.status_code == 400 and "abusive language" in r.json()["detail"] and "bastards" in r.json()["detail"]
    r = gym.put("/growth/automations/renewal", {"on": True, "text": "Renew now, Vote for TDP"})
    assert r.status_code == 400 and "politics" in r.json()["detail"]
    blocks = admin.get("/platform/messaging").json()["blocked"]
    assert [b["source"] for b in blocks] == ["automation:renewal", "campaign"] and blocks[0]["gym"] == "Power Fit"
    assert gym.get("/growth/safety").json()["used_today"]["blocked"] == 2
    assert gym.post("/growth/campaigns", BULK).status_code == 201  # clean text still goes


def test_new_gym_daily_limits_and_reachable_members(gym, admin):
    gym.post("/growth/message-rules/accept")
    _member(gym, "Ravi Teja", "9811100001")
    _member(gym, "Long Gone", "9811100002", end=date.today() - timedelta(days=90))
    pv = gym.post("/growth/audience", {"audience": "all"}).json()
    assert pv["count"] == 2 and pv["reachable"] == 1
    r = gym.post("/growth/campaigns", {**BULK, "audience": "all"})
    assert r.status_code == 201 and r.json()["campaign"]["recipients"] == 1  # members gone for months are left out
    r = gym.post("/growth/campaigns", BULK)
    assert r.status_code == 400 and "1 group message a day" in r.json()["detail"]
    # Manima raises the limit for everyone; the message cap still applies
    admin.put("/platform/messaging", {"new_bulk_per_day": 5, "new_messages_per_day": 1})
    r = gym.post("/growth/campaigns", BULK)
    assert r.status_code == 400 and "0 left today" in r.json()["detail"]
    st = gym.get("/growth/safety").json()
    assert not st["established"] and st["bulk_per_day"] == 5 and st["used_today"]["bulk"] == 1


def test_limits_rise_after_two_clean_weeks(gym):
    with SessionLocal() as db:
        lim = safety.limits(db)
        db.add(Notification(org_id=gym.org_id, channel="whatsapp", recipient="9811100001", template="gym_message",
                            payload={"text": "hi"}, status="sent", created_at=utcnow() - timedelta(days=15)))
        db.commit()
        assert safety.established(db, gym.org_id, lim)[0]
        db.add(MessageBlock(org_id=gym.org_id, channel="whatsapp", source="campaign", text="x", reason="y",
                            created_at=utcnow() - timedelta(days=3)))
        db.commit()
        est, since = safety.established(db, gym.org_id, lim)
        assert not est and since.date() == (utcnow() + timedelta(days=11)).date()  # a block restarts the 2 weeks
    assert gym.get("/growth/safety").json()["bulk_per_day"] == 1


def test_too_many_blocked_tries_hold_the_gym_and_alert_manima(gym, admin):
    gym.post("/growth/message-rules/accept")
    _member(gym, "Ravi Teja", "9811100001")
    admin.put("/platform/messaging", {"blocked_tries_per_day": 2})
    for _ in range(2):
        assert gym.post("/growth/campaigns", {**BULK, "text": "you idiot, renew"}).status_code == 400
    r = gym.post("/growth/campaigns", BULK)
    assert r.status_code == 400 and "on hold until tomorrow" in r.json()["detail"]
    with SessionLocal() as db:
        alerts = db.query(Notification).filter(Notification.template == "platform_alert").all()
        assert len(alerts) == 1 and alerts[0].recipient == "admin@manima.co.in" and "Power Fit" in alerts[0].payload["text"]


def test_quality_drop_pauses_gym_wording_but_not_reminders(gym, admin, monkeypatch):
    gym.post("/growth/message-rules/accept")
    _member(gym, "Ravi Teja", "9811100001")
    assert gym.post("/growth/campaigns", BULK).status_code == 201  # queued before the drop
    assert gym.put("/growth/automations/renewal", {"on": True, "text": "Hey {name}, renew {plan} soon"}).status_code == 200
    _member(gym, "Kiran K", "9811100002", end=date.today() + timedelta(days=3))
    with SessionLocal() as db:
        safety.record_quality(db, {"quality_rating": "YELLOW", "messaging_limit_tier": "TIER_1K", "status": "CONNECTED"})
        db.commit()
        assert dispatch_queued(db)["skipped"] >= 1
        held = db.query(Notification).filter(Notification.template == "gym_message").all()
        assert held and all(n.status == "skipped" and "paused" in n.error for n in held)
        member_reminders(db, db.get(Organization, gym.org_id), date.today())  # falls back to approved wording
        db.commit()
        assert db.query(Notification).filter(Notification.template == "renewal_due").count() == 1
        assert db.query(Notification).filter(Notification.template == "platform_alert").count() == 1
    r = gym.post("/growth/campaigns", BULK)
    assert r.status_code == 400 and "quality" in r.json()["detail"]
    ov = admin.get("/platform/messaging").json()
    assert ov["paused"] and ov["quality"]["rating"] == "YELLOW" and ov["quality"]["tier"] == "TIER_1K"
    with SessionLocal() as db:  # back to green: resumes by itself
        safety.record_quality(db, {"quality_rating": "GREEN", "messaging_limit_tier": "TIER_1K"})
        db.commit()
    assert admin.get("/platform/messaging").json()["paused"] is None


def test_hourly_check_reads_meta(monkeypatch):
    from app.core.config import get_settings
    from app.integrations import whatsapp
    s = get_settings()
    monkeypatch.setattr(s, "whatsapp_provider", "meta")
    monkeypatch.setattr(s, "whatsapp_token", "t")
    monkeypatch.setattr(s, "whatsapp_phone_number_id", "123")
    monkeypatch.setattr(whatsapp, "number_health", lambda: {"quality_rating": "RED", "messaging_limit_tier": "TIER_250",
                                                            "status": "FLAGGED", "display_phone_number": "+91 90000"})
    with SessionLocal() as db:
        q = safety.check_whatsapp_quality(db)
        db.commit()
        assert q["rating"] == "RED" and q["status"] == "FLAGGED" and safety.paused(db)

    def boom():
        raise RuntimeError("meta down")
    monkeypatch.setattr(whatsapp, "number_health", boom)
    with SessionLocal() as db:  # a failed check keeps the last known rating
        q = safety.check_whatsapp_quality(db)
        assert q["rating"] == "RED" and "meta down" in q["error"]


def test_manima_switch_per_gym(gym, admin, client):
    gym.post("/growth/message-rules/accept")
    _member(gym, "Ravi Teja", "9811100001")
    r = admin.put(f"/platform/tenants/{gym.org_id}/messaging", {"off": "free_text", "reason": "Spam complaints"})
    assert r.status_code == 200 and r.json()["off"] == "free_text"
    assert admin.get(f"/platform/tenants/{gym.org_id}").json()["messaging"]["off_reason"] == "Spam complaints"
    r = gym.post("/growth/campaigns", BULK)
    assert r.status_code == 400 and "switched off" in r.json()["detail"]
    assert gym.get("/growth/safety").json()["off"]
    assert gym.post("/growth/campaigns", {**BULK, "channel": "phone"}).status_code == 201  # desk phone is their own
    # 'all' also holds receipts/reminders already queued
    admin.put(f"/platform/tenants/{gym.org_id}/messaging", {"off": "all"})
    with SessionLocal() as db:
        db.add(Notification(org_id=gym.org_id, channel="whatsapp", recipient="9811100001", template="renewal_due",
                            payload={"name": "Ravi"}))
        db.commit()
        dispatch_queued(db)
        n = db.query(Notification).filter(Notification.template == "renewal_due").one()
        assert n.status == "skipped" and "switched off" in n.error
    assert admin.put(f"/platform/tenants/{gym.org_id}/messaging", {"off": None}).json()["off"] is None
    assert gym.post("/growth/campaigns", BULK).status_code == 201
    other = signup(client, gym="Iron Den", email="o2@id.in", phone="9000000002")
    assert other.put(f"/platform/tenants/{gym.org_id}/messaging", {"off": None}).status_code == 403


def test_number_share_of_metas_daily_limit(gym):
    gym.post("/growth/message-rules/accept")
    _member(gym, "Ravi Teja", "9811100001")
    with SessionLocal() as db:
        safety.record_quality(db, {"quality_rating": "GREEN", "messaging_limit_tier": "TIER_250"})
        for i in range(125):  # half of 250 already used by gyms today
            db.add(Notification(org_id=gym.org_id, channel="whatsapp", recipient=f"98111{i:05d}", template="gym_message",
                                payload={"text": "x"}, status="sent"))
        db.commit()
    admin_limits = {"new_messages_per_day": 1000}
    with SessionLocal() as db:
        safety.set_value(db, "messaging", admin_limits)
        db.commit()
    r = gym.post("/growth/campaigns", BULK)
    assert r.status_code == 400 and "today's limit" in r.json()["detail"]
