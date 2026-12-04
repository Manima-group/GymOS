"""Billing basics: part payments with due dates, GST split, plan change, transfer, extra days, admission fee,
add-ons, visit-based plans and the check-in dues rule. All opt-in per gym except the GST split."""
from datetime import date, timedelta
from decimal import Decimal

import pytest
from conftest import API, Api, signup

from app.core.db import SessionLocal
from app.jobs.daily import member_reminders
from app.models import MemberSubscription, Notification, Organization


def _enable(admin, owner, *keys):
    for k in keys:
        assert admin.put(f"/platform/tenants/{owner.org_id}/features/{k}", {"enabled": True}).status_code == 200


def _member_login(client, phone) -> Api:
    otp = client.post(API + "/auth/otp/request", json={"phone": phone}).json()["dev_otp"]
    api = Api(client)
    api.token = client.post(API + "/auth/otp/verify", json={"phone": phone, "code": otp}).json()["access_token"]
    return api


def _member(owner, phone="9811100001", name="Anil Reddy", **kw):
    r = owner.post("/members", {"full_name": name, "phone": phone, **kw})
    assert r.status_code == 201, r.text
    return r.json()


def _plan(owner, **kw):
    body = {"name": "Monthly", "duration_days": 30, "price": 1000, **kw}
    r = owner.post("/membership-plans", body)
    assert r.status_code == 201, r.text
    return r.json()


def _set_sub(sub_id, **kw):
    with SessionLocal() as s:
        sub = s.get(MemberSubscription, sub_id)
        for k, v in kw.items():
            setattr(sub, k, v)
        s.commit()


@pytest.fixture
def gym(client, admin):
    owner = signup(client, plan="plus")
    _enable(admin, owner, "membership_tools", "visit_plans", "dues_tracking")
    owner.branch = owner.get("/branches").json()[0]
    return owner


# ---------------- opt-in ----------------
def test_new_features_are_off_by_default(client):
    owner = signup(client, plan="premium")
    feats = owner.get("/context").json()["features"]
    assert not {"membership_tools", "visit_plans", "dues_tracking"} & set(feats)
    assert owner.get("/dues").status_code == 402
    assert owner.get("/plan-addons").status_code == 402
    r = owner.post("/membership-plans", {"name": "20 visits", "duration_days": 60, "price": 2000, "visit_limit": 20})
    assert r.status_code == 400


# ---------------- part payments & due dates ----------------
def test_part_payment_with_due_date_and_overdue_list(gym):
    plan = _plan(gym, price=3000)
    m = _member(gym)
    due = date.today() + timedelta(days=10)
    r = gym.post(f"/members/{m['id']}/subscriptions", {"plan_id": plan["id"], "balance_due_on": str(due),
                                                       "payment": {"amount": 1000, "method": "upi"}})
    assert r.status_code == 201, r.text
    sub = r.json()["subscription"]
    assert sub["amount_due"] == 2000 and sub["due_date"] == str(due) and not sub["overdue"]
    d = gym.get("/dues", params={"kind": "upcoming"}).json()
    assert d["count"] == 1 and d["overdue_count"] == 0
    # second part payment moves the due date
    nxt = date.today() + timedelta(days=20)
    r = gym.post(f"/subscriptions/{sub['id']}/payments", {"amount": 500, "method": "cash", "next_due_on": str(nxt)})
    assert r.status_code == 201
    assert gym.get(f"/members/{m['id']}").json()["subscription"]["due_date"] == str(nxt)
    # missed due date -> overdue
    _set_sub(sub["id"], balance_due_on=date.today() - timedelta(days=3))
    d = gym.get("/dues", params={"kind": "overdue"}).json()
    assert d["overdue_count"] == 1 and d["items"][0]["days_overdue"] == 3 and d["overdue_amount"] == 1500
    # owner can move the due date
    r = gym.put(f"/subscriptions/{sub['id']}/due-date", {"balance_due_on": str(date.today() + timedelta(days=5))})
    assert r.status_code == 200 and not r.json()["overdue"]


def test_due_date_reminders_before_and_after(gym, db):
    plan = _plan(gym)
    m = _member(gym, email="anil@example.com")
    sub = gym.post(f"/members/{m['id']}/subscriptions", {"plan_id": plan["id"], "payment": {"amount": 400}}).json()
    today = date.today()
    _set_sub(sub["subscription"]["id"], balance_due_on=today + timedelta(days=2))
    org = db.get(Organization, gym.org_id)
    member_reminders(db, org, today)
    db.commit()
    _set_sub(sub["subscription"]["id"], balance_due_on=today - timedelta(days=1))
    db.expire_all()
    member_reminders(db, org, today)
    db.commit()
    keys = [n.dedupe_key for n in db.query(Notification).filter(Notification.template == "dues_pending")]
    assert any(k.startswith("due-soon:") for k in keys) and any(k.startswith("due-missed:") for k in keys)


# ---------------- GST ----------------
def test_gst_split_same_state_and_other_state(gym):
    assert gym.patch("/settings", {"gstin": "36ABCDE1234F1Z5", "tax_percent": 18}).status_code == 200
    plan = _plan(gym, price=1180)
    local = _member(gym)
    r = gym.post(f"/members/{local['id']}/subscriptions", {"plan_id": plan["id"], "payment": {"amount": 1180}})
    p = r.json()["payment"]
    assert p["tax_amount"] == 180 and p["cgst"] == 90 and p["sgst"] == 90 and p["igst"] == 0
    html = gym.get(f"/payments/{p['id']}/receipt").text
    assert "Tax invoice" in html and "CGST @ 9%" in html and "SGST @ 9%" in html and "999723" in html
    # member from Karnataka (their GSTIN starts with 29) -> IGST
    other = _member(gym, phone="9811100002", name="Kiran Rao", gstin="29abcde1234f1z5")
    assert other["state_code"] == "29" and other["gstin"] == "29ABCDE1234F1Z5"
    r = gym.post(f"/members/{other['id']}/subscriptions", {"plan_id": plan["id"], "payment": {"amount": 1180}})
    p = r.json()["payment"]
    assert p["igst"] == 180 and p["cgst"] == 0
    assert "IGST @ 18%" in gym.get(f"/payments/{p['id']}/receipt").text


def test_bad_gstin_is_refused(gym):
    r = gym.post("/members", {"full_name": "X Y", "phone": "9811100009", "gstin": "12345"})
    assert r.status_code == 400


def test_tax_exclusive_plan_adds_gst(gym):
    gym.patch("/settings", {"tax_percent": 18})
    plan = _plan(gym, price=1000, tax_inclusive=False)
    m = _member(gym)
    sub = gym.post(f"/members/{m['id']}/subscriptions", {"plan_id": plan["id"]}).json()["subscription"]
    assert sub["price"] == 1180


# ---------------- admission fee & add-ons ----------------
def test_admission_fee_first_time_only_and_addons(gym):
    plan = _plan(gym, admission_fee=500)
    locker = gym.post("/plan-addons", {"name": "Locker", "price": 300}).json()
    m = _member(gym)
    s1 = gym.post(f"/members/{m['id']}/subscriptions",
                  {"plan_id": plan["id"], "addon_ids": [locker["id"]], "payment": {"amount": 1800}}).json()
    sub = s1["subscription"]
    assert sub["price"] == 1800 and sub["admission_fee"] == 500 and sub["addons"][0]["name"] == "Locker"
    html = gym.get(f"/payments/{s1['payment']['id']}/receipt").text
    assert "Admission fee" in html and "Add-on: Locker" in html
    # renewal: no admission fee again
    s2 = gym.post(f"/members/{m['id']}/subscriptions", {"plan_id": plan["id"]}).json()["subscription"]
    assert s2["price"] == 1000 and s2["admission_fee"] == 0
    # a hidden add-on can't be sold
    gym.patch(f"/plan-addons/{locker['id']}", {"is_active": False})
    r = gym.post(f"/members/{m['id']}/subscriptions", {"plan_id": plan["id"], "addon_ids": [locker["id"]]})
    assert r.status_code == 400


# ---------------- plan change ----------------
def test_change_plan_counts_what_was_paid(gym):
    monthly = _plan(gym, price=1000)
    quarterly = _plan(gym, name="Quarterly", duration_days=90, price=2700)
    m = _member(gym)
    old = gym.post(f"/members/{m['id']}/subscriptions",
                   {"plan_id": monthly["id"], "payment": {"amount": 1000}}).json()["subscription"]
    r = gym.post(f"/subscriptions/{old['id']}/change-plan", {"plan_id": quarterly["id"],
                                                             "payment": {"amount": 1000}})
    assert r.status_code == 201, r.text
    new = r.json()["subscription"]
    assert new["credit"] == 1000 and new["amount_due"] == 700
    assert new["start_date"] == old["start_date"] and new["change_kind"] == "change_plan"
    detail = gym.get(f"/members/{m['id']}").json()
    assert detail["subscription"]["id"] == new["id"]
    assert {s["id"]: s["status"] for s in detail["subscriptions"]}[old["id"]] == "cancelled"
    # downgrade below what was paid is refused
    r = gym.post(f"/subscriptions/{new['id']}/change-plan", {"plan_id": monthly["id"]})
    assert r.status_code == 400


def test_void_on_old_plan_reduces_credit_on_new(gym):
    monthly = _plan(gym, price=1000)
    yearly = _plan(gym, name="Yearly", duration_days=365, price=9000)
    m = _member(gym)
    s = gym.post(f"/members/{m['id']}/subscriptions", {"plan_id": monthly["id"], "payment": {"amount": 1000}}).json()
    new = gym.post(f"/subscriptions/{s['subscription']['id']}/change-plan", {"plan_id": yearly["id"]}).json()
    assert gym.post(f"/payments/{s['payment']['id']}/void", {"reason": "wrong member"}).status_code == 200
    cur = gym.get(f"/members/{m['id']}").json()["subscription"]
    assert cur["id"] == new["subscription"]["id"] and cur["credit"] == 0 and cur["amount_due"] == 9000


# ---------------- transfer ----------------
def test_transfer_gives_remaining_days_to_another_member(gym):
    plan = _plan(gym, duration_days=60)
    a = _member(gym)
    b = _member(gym, phone="9811100002", name="Bhavana")
    old = gym.post(f"/members/{a['id']}/subscriptions", {"plan_id": plan["id"]}).json()["subscription"]
    r = gym.post(f"/subscriptions/{old['id']}/transfer", {"to_member_id": b["id"], "fee": 200,
                                                          "payment": {"amount": 200}, "reason": "moving to Pune"})
    assert r.status_code == 201, r.text
    new = r.json()["subscription"]
    assert new["end_date"] == old["end_date"] and new["start_date"] == str(date.today())
    assert new["price"] == 200 and new["amount_due"] == 0 and r.json()["payment"]
    assert gym.get(f"/members/{a['id']}").json()["subscription"] is None
    assert gym.get(f"/members/{b['id']}").json()["subscription"]["id"] == new["id"]
    # can't transfer to someone with a running membership
    c = _member(gym, phone="9811100003", name="Chandu")
    gym.post(f"/members/{c['id']}/subscriptions", {"plan_id": plan["id"]})
    r = gym.post(f"/subscriptions/{new['id']}/transfer", {"to_member_id": c["id"]})
    assert r.status_code == 400


# ---------------- extra days ----------------
def test_extend_one_and_everyone(gym):
    plan = _plan(gym)
    a = _member(gym)
    b = _member(gym, phone="9811100002", name="Bhavana")
    sa = gym.post(f"/members/{a['id']}/subscriptions", {"plan_id": plan["id"]}).json()["subscription"]
    gym.post(f"/members/{b['id']}/subscriptions", {"plan_id": plan["id"]})
    r = gym.post(f"/subscriptions/{sa['id']}/extend", {"days": 5, "reason": "AC broken for a week"})
    assert r.status_code == 200
    assert r.json()["end_date"] == str(date.fromisoformat(sa["end_date"]) + timedelta(days=5))
    r = gym.post("/subscriptions/extend-all", {"days": 3, "reason": "Closed for Diwali"})
    assert r.status_code == 200 and r.json()["extended"] == 2
    assert gym.get(f"/members/{a['id']}").json()["subscription"]["end_date"] == \
        str(date.fromisoformat(sa["end_date"]) + timedelta(days=8))


def test_front_desk_cannot_extend_everyone(client, gym):
    r = gym.post("/staff", {"full_name": "Desk", "phone": "9000000077", "role": "front_desk", "password": "DeskPass123"})
    assert r.status_code == 201, r.text
    desk = Api(client).login("9000000077", "DeskPass123")
    desk.org_id = gym.org_id
    assert desk.post("/subscriptions/extend-all", {"days": 3, "reason": "x y z"}).status_code == 403


# ---------------- visit-based plans ----------------
def test_visit_plan_counts_checkins_and_stops_at_zero(client, gym):
    plan = _plan(gym, name="3 visits", duration_days=30, price=300, visit_limit=3)
    m = _member(gym)
    sub = gym.post(f"/members/{m['id']}/subscriptions", {"plan_id": plan["id"]}).json()["subscription"]
    assert sub["visits_allowed"] == 3 and sub["visits_left"] == 3
    gym.put(f"/branches/{gym.branch['id']}/checkin-settings", {"checkin_location_required": False,
                                                              "checkin_radius_m": 150, "checkin_min_gap_hours": 1})
    phone = _member_login(client, "9811100001")
    r = phone.post("/me/checkin", {"branch_code": gym.branch["code"]})
    assert r.status_code == 200 and r.json()["subscription"]["visits_left"] == 2
    # a repeat scan inside the gap doesn't use another visit
    phone.post("/me/checkin", {"branch_code": gym.branch["code"]})
    _set_sub(sub["id"], visits_used=3)
    with SessionLocal() as s:  # clear the gap so the next scan is a new visit
        from app.models import Attendance
        s.query(Attendance).delete()
        s.commit()
    r = phone.post("/me/checkin", {"branch_code": gym.branch["code"]})
    assert r.status_code == 402 and r.json()["detail"]["code"] == "no_visits_left"
    # desk sees the same, a manager can override
    r = gym.post("/attendance/checkin", {"member_id": m["id"]})
    assert r.status_code == 402 and r.json()["detail"]["code"] == "no_visits_left"
    assert gym.post("/attendance/checkin", {"member_id": m["id"], "force": True}).status_code == 200


# ---------------- dues rule at check-in ----------------
def _overdue_member(client, gym):
    plan = _plan(gym, price=2000)
    m = _member(gym)
    sub = gym.post(f"/members/{m['id']}/subscriptions", {"plan_id": plan["id"], "payment": {"amount": 500}}).json()
    _set_sub(sub["subscription"]["id"], balance_due_on=date.today() - timedelta(days=2))
    gym.put(f"/branches/{gym.branch['id']}/checkin-settings", {"checkin_location_required": False,
                                                              "checkin_radius_m": 150, "checkin_min_gap_hours": 4})
    return m, _member_login(client, "9811100001")


def test_dues_rule_off_lets_member_in(client, gym):
    _, phone = _overdue_member(client, gym)
    r = phone.post("/me/checkin", {"branch_code": gym.branch["code"]})
    assert r.status_code == 200 and r.json()["warning"] is None


def test_dues_rule_warn(client, gym):
    _, phone = _overdue_member(client, gym)
    assert gym.put("/settings/billing", {"dues_rule": "warn", "dues_grace_days": 0}).status_code == 200
    r = phone.post("/me/checkin", {"branch_code": gym.branch["code"]})
    assert r.status_code == 200 and "₹1500" in r.json()["warning"]


def test_dues_rule_block_with_grace_and_manager_override(client, gym):
    m, phone = _overdue_member(client, gym)
    gym.put("/settings/billing", {"dues_rule": "block", "dues_grace_days": 5})
    assert phone.post("/me/checkin", {"branch_code": gym.branch["code"]}).status_code == 200  # inside grace
    with SessionLocal() as s:
        from app.models import Attendance
        s.query(Attendance).delete()
        s.commit()
    gym.put("/settings/billing", {"dues_rule": "block", "dues_grace_days": 0})
    r = phone.post("/me/checkin", {"branch_code": gym.branch["code"]})
    assert r.status_code == 402 and r.json()["detail"]["code"] == "dues_overdue"
    assert gym.post("/attendance/checkin", {"member_id": m["id"]}).status_code == 402
    r = gym.post("/attendance/checkin", {"member_id": m["id"], "force": True})
    assert r.status_code == 200 and r.json()["warning"]


def test_billing_settings_state(gym):
    s = gym.get("/settings/billing").json()
    assert s["dues_rule"] == "off" and s["states"]["36"] == "Telangana"
    gym.put("/settings/billing", {"dues_rule": "off", "state_code": "37"})
    assert gym.get("/settings/billing").json()["state_code"] == "37"
    gym.patch("/settings", {"gstin": "36ABCDE1234F1Z5"})
    s = gym.get("/settings/billing").json()
    assert s["state_code"] == "36" and s["state_from_gstin"]


def test_dues_amount_in_dashboard_includes_credit(gym):
    monthly = _plan(gym, price=1000)
    quarterly = _plan(gym, name="Quarterly", duration_days=90, price=2700)
    m = _member(gym)
    old = gym.post(f"/members/{m['id']}/subscriptions",
                   {"plan_id": monthly["id"], "payment": {"amount": 1000}}).json()["subscription"]
    gym.post(f"/subscriptions/{old['id']}/change-plan", {"plan_id": quarterly["id"]})
    assert Decimal(str(gym.get("/dashboard").json()["dues_pending"])) == Decimal("1700")
