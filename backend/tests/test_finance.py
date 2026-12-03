"""Expenses & P&L, advanced reports, Excel exports; and the opt-in feature rules."""
import io
from datetime import date, timedelta

import pytest
from conftest import Api, signup
from openpyxl import load_workbook

from app.core.catalog import DEFAULT_PLANS, FEATURES, OPT_IN
from app.models import Attendance, MemberSubscription


def test_opt_in_features_are_off_in_every_default_plan():
    for key in OPT_IN:
        assert key in FEATURES
        for plan in DEFAULT_PLANS:
            assert key not in plan["features"], (key, plan["code"])


@pytest.fixture
def gym(client, admin):
    owner = signup(client, plan="premium")
    for k in ("expenses", "reports_advanced"):
        admin.put(f"/platform/tenants/{owner.org_id}/features/{k}", {"enabled": True})
    return owner


def _sale(api: Api, phone: str, price=2000, paid=2000, days=30, start=None, method="cash"):
    m = api.post("/members", {"full_name": f"Member {phone[-2:]}", "phone": phone}).json()
    plan = api.post("/membership-plans", {"name": f"P{days}", "duration_days": days, "price": price}).json()
    body = {"plan_id": plan["id"], "payment": {"amount": paid, "method": method}}
    if start:
        body["start_date"] = str(start)
    r = api.post(f"/members/{m['id']}/subscriptions", body).json()
    return m, r["subscription"], r["payment"]


def test_expenses_off_by_default(client):
    owner = signup(client, plan="premium")
    assert owner.get("/expenses").status_code == 402
    assert owner.get("/reports/revenue").status_code == 402


def test_expenses_crud_and_pnl(gym: Api):
    _sale(gym, "9100000001", paid=5000, price=5000)
    _, _, pay = _sale(gym, "9100000002", paid=1000, price=1000)
    gym.post(f"/payments/{pay['id']}/void", {"reason": "test entry"})
    assert gym.post("/expenses", {"category": "rent", "amount": 3000}).status_code == 201
    e = gym.post("/expenses", {"category": "electricity", "amount": 500, "vendor": "TSSPDCL"}).json()
    assert gym.post("/expenses", {"category": "party", "amount": 10}).status_code == 422
    future = str(date.today() + timedelta(days=2))
    assert gym.post("/expenses", {"category": "rent", "amount": 10, "spent_on": future}).status_code == 400
    assert gym.patch(f"/expenses/{e['id']}", {"amount": 700}).json()["amount"] == 700
    lst = gym.get("/expenses").json()
    assert lst["total"] == 3700 and len(lst["items"]) == 2
    pnl = gym.get("/reports/pnl").json()
    assert pnl["revenue"] == 5000 and pnl["expenses"] == 3700 and pnl["profit"] == 1300
    assert pnl["expenses_by_category"][0] == {"category": "rent", "amount": 3000}
    assert len(pnl["trend"]) == 6 and pnl["trend"][-1]["profit"] == 1300
    assert gym.delete(f"/expenses/{e['id']}").status_code == 200
    assert gym.get("/reports/pnl").json()["expenses"] == 3000


def test_front_desk_cannot_add_expenses(client, gym: Api):
    branch = gym.get("/branches").json()[0]
    gym.post("/staff", {"full_name": "Desk", "phone": "9666600001", "password": "DeskPass123",
                        "role": "front_desk", "branch_id": branch["id"]})
    desk = Api(client).login("9666600001", "DeskPass123")
    desk.org_id = gym.org_id
    assert desk.post("/expenses", {"category": "rent", "amount": 10}).status_code == 403
    assert desk.get("/reports/pnl").status_code == 403


def test_revenue_and_plan_reports(gym: Api):
    _sale(gym, "9100000001", paid=1000, method="upi")
    _sale(gym, "9100000002", paid=1500, price=2000)
    r = gym.get("/reports/revenue", params={"group": "month"}).json()
    assert r["total"] == 2500 and r["by_method"] == {"upi": 1000, "cash": 1500}
    assert r["series"][-1]["payments"] == 2
    plans = gym.get("/reports/plans").json()["plans"]
    assert sum(p["sold"] for p in plans) == 2 and sum(p["pending"] for p in plans) == 1500


def test_renewal_rate(gym: Api, db):
    today = date.today()
    m1, s1, _ = _sale(gym, "9100000001", days=10, start=today - timedelta(days=40))
    _sale(gym, "9100000002", days=10, start=today - timedelta(days=40))
    # member 1 renews
    plan_id = s1["plan_id"]
    gym.post(f"/members/{m1['id']}/subscriptions", {"plan_id": plan_id,
                                                     "start_date": str(today - timedelta(days=28))})
    r = gym.get("/reports/renewals", params={"months": 3}).json()
    ended = sum(x["ended"] for x in r["months"])
    renewed = sum(x["renewed"] for x in r["months"])
    assert ended == 3 and renewed == 1  # 2 original + member 1's renewal (also ended), 1 renewed


def test_attendance_report(gym: Api, db):
    m, _, _ = _sale(gym, "9100000001")
    branch = gym.get("/branches").json()[0]
    now = date.today()
    from datetime import datetime
    for d in range(3):
        db.add(Attendance(org_id=gym.org_id, branch_id=branch["id"], member_id=m["id"],
                          check_in_at=datetime.combine(now - timedelta(days=d), datetime.min.time()) + timedelta(hours=7)))
    db.commit()
    r = gym.get("/reports/attendance").json()
    assert r["visits"] == 3 and r["unique_members"] == 1 and r["avg_visits_per_member"] == 3
    assert r["by_hour"] == [{"hour": 7, "visits": 3}] and r["most_regular"][0]["visits"] == 3


def test_excel_exports(client):
    owner = signup(client, plan="plus")  # data_export is part of Plus
    _sale(owner, "9100000001", paid=500, price=2000)
    r = owner.get("/exports/members.xlsx")
    assert r.status_code == 200
    ws = load_workbook(io.BytesIO(r.content)).active
    assert ws["A1"].value == "Member ID" and ws["A2"].value.endswith("-M00001") and ws["C2"].value == "9100000001" and ws["M2"].value == 1500
    r = owner.get("/exports/payments.xlsx")
    ws = load_workbook(io.BytesIO(r.content)).active
    assert ws["G2"].value == 500 and ws["M2"].value == "Ravi Kumar"
    basic = signup(client, gym="Basic Gym", email="b@b.in", phone="9000000002")
    assert basic.get("/exports/members.xlsx").status_code == 402
