"""Excel import, UPI QR, WhatsApp click-to-chat, cash summary — all opt-in per gym."""
import io
from datetime import date, timedelta
from urllib.parse import unquote

import pytest
from conftest import Api, signup
from openpyxl import Workbook, load_workbook


def _enable(admin, owner, *keys):
    for k in keys:
        assert admin.put(f"/platform/tenants/{owner.org_id}/features/{k}", {"enabled": True}).status_code == 200


@pytest.fixture
def gym(client, admin):
    owner = signup(client, plan="plus")
    _enable(admin, owner, "member_import", "upi_qr", "whatsapp_click_to_chat", "cash_summary")
    return owner


def _xlsx(rows) -> bytes:
    wb = Workbook()
    for r in rows:
        wb.active.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_tools_are_off_by_default(client):
    owner = signup(client, plan="premium")
    feats = owner.get("/context").json()["features"]
    for k in ("member_import", "upi_qr", "whatsapp_click_to_chat", "cash_summary"):
        assert k not in feats
    assert owner.get("/reminders/whatsapp").status_code == 402
    assert owner.get("/reports/cash-summary").status_code == 402
    assert owner.get("/members/import/template.xlsx").status_code == 402


# ---------------- import ----------------
def test_import_template_and_dry_run_then_import(gym: Api):
    plan = gym.post("/membership-plans", {"name": "Monthly", "duration_days": 30, "price": 1500}).json()
    r = gym.get("/members/import/template.xlsx")
    assert r.status_code == 200
    wb = load_workbook(io.BytesIO(r.content))
    assert wb["Members"]["A1"].value == "Full name *" and "Monthly" in wb["How to fill"]["A6"].value
    gym.post("/members", {"full_name": "Old Member", "phone": "9111100000"})
    start = (date.today() - timedelta(days=5)).strftime("%d-%m-%Y")
    data = _xlsx([
        ["Full name *", "Phone *", "Email", "Gender", "Date of birth", "Branch", "Membership plan", "Membership start",
         "Amount paid", "Notes"],
        ["Sita Devi", 9111100001.0, "sita@x.in", "F", "15-08-1995", "Kukatpally", "monthly", start, 1000, "VIP"],
        ["Ravi", "+91 91111 00002", None, None, None, None, None, None, None, None],
        ["Old Member", "9111100000", None, None, None, None, None, None, None, None],
        ["Bad Phone", "12345", None, None, None, None, None, None, None, None],
        ["Bad Plan", "9111100003", None, None, None, None, "Yearly", None, None, None],
        ["Too Much", "9111100004", None, None, None, None, "Monthly", None, 5000, None],
    ])
    files = {"file": ("members.xlsx", data, "application/octet-stream")}
    r = gym.post("/members/import", files=files)
    assert r.status_code == 200, r.text
    res = r.json()
    assert res["dry_run"] and res["summary"] == {"ok": 2, "skipped": 1, "error": 3}
    assert gym.get("/members").json()["total"] == 1  # nothing written on dry run
    msgs = {row["row"]: row for row in res["rows"]}
    assert "10-digit" in msgs[5]["message"] and "Yearly" in msgs[6]["message"]

    r = gym.post("/members/import", params={"dry_run": "false"}, files=files)
    assert r.json()["summary"]["created"] == 2
    members = gym.get("/members", params={"q": "sita"}).json()["items"]
    sita = members[0]
    assert sita["gender"] == "female" and sita["subscription"]["amount_due"] == 500
    assert sita["subscription"]["start_date"] == str(date.today() - timedelta(days=5))
    assert plan["id"] == sita["subscription"]["plan_id"]
    assert gym.get("/payments").json()["total_amount"] == 1000
    # re-import is safe: everyone is now a duplicate
    again = gym.post("/members/import", params={"dry_run": "false"}, files=files).json()
    assert again["summary"]["created"] == 0 and again["summary"]["skipped"] == 3


def test_import_csv_and_member_limit(client, admin):
    owner = signup(client)  # basic: 300 members
    _enable(admin, owner, "member_import")
    admin.patch(f"/platform/tenants/{owner.org_id}", {"limit_overrides": {"max_members": 2}})
    csv_data = "Name,Mobile\nA One,9222200001\nB Two,9222200002\nC Three,9222200003\n".encode()
    r = owner.post("/members/import", params={"dry_run": "false"},
                   files={"file": ("m.csv", csv_data, "text/csv")}).json()
    assert r["summary"]["created"] == 2 and r["rows"][2]["message"] == "plan member limit reached"


def test_import_rejects_files_without_headers(gym: Api):
    r = gym.post("/members/import", files={"file": ("m.csv", b"9222200001,Someone\n", "text/csv")})
    assert r.status_code == 400 and "headers" in r.json()["detail"]


# ---------------- UPI ----------------
def test_upi_qr_and_receipt(gym: Api):
    assert gym.get("/upi-qr.png").status_code == 400  # not set up
    assert gym.put("/settings/upi", {"vpa": "not a vpa", "payee_name": "Power Fit"}).status_code == 400
    assert gym.put("/settings/upi", {"vpa": "powerfit@okhdfcbank", "payee_name": "Power Fit"}).status_code == 200
    m = gym.post("/members", {"full_name": "Anil Reddy", "phone": "9888800001"}).json()
    plan = gym.post("/membership-plans", {"name": "Monthly", "duration_days": 30, "price": 1500}).json()
    r = gym.post(f"/members/{m['id']}/subscriptions", {"plan_id": plan["id"],
                                                       "payment": {"amount": 1000, "method": "cash"}}).json()
    qr = gym.get("/upi-qr.png", params={"subscription_id": r["subscription"]["id"]})
    assert qr.status_code == 200 and qr.headers["content-type"] == "image/png"
    receipt = gym.get(f"/payments/{r['payment']['id']}/receipt").text
    assert "Balance due ₹500" in receipt and "data:image/png;base64" in receipt
    from app.modules.desk_tools import upi_uri
    uri = upi_uri({"vpa": "powerfit@okhdfcbank", "payee_name": "Power Fit"}, 500, "M00001 Monthly")
    assert uri.startswith("upi://pay?pa=powerfit%40okhdfcbank&pn=Power%20Fit&cu=INR") and "am=500.00" in uri


# ---------------- WhatsApp click-to-chat ----------------
def test_whatsapp_reminder_lists(gym: Api):
    plan = gym.post("/membership-plans", {"name": "Short", "duration_days": 4, "price": 1000}).json()
    m1 = gym.post("/members", {"full_name": "Anil Reddy", "phone": "9888800001"}).json()
    gym.post(f"/members/{m1['id']}/subscriptions", {"plan_id": plan["id"], "payment": {"amount": 400}})
    m2 = gym.post("/members", {"full_name": "Bala Krishna", "phone": "9888800002",
                               "dob": str(date.today().replace(year=1990))}).json()
    gym.post(f"/members/{m2['id']}/subscriptions",
             {"plan_id": plan["id"], "start_date": str(date.today() - timedelta(days=10))})

    exp = gym.get("/reminders/whatsapp", params={"kind": "expiring"}).json()
    assert exp["count"] == 1 and exp["items"][0]["days_left"] == 3
    link = exp["items"][0]["whatsapp_url"]
    assert link.startswith("https://wa.me/919888800001?text=") and "Anil" in unquote(link)
    assert gym.get("/reminders/whatsapp", params={"kind": "expired", "days": 30}).json()["items"][0]["name"] == "Bala Krishna"
    dues = gym.get("/reminders/whatsapp", params={"kind": "dues"}).json()["items"]
    assert {d["name"] for d in dues} == {"Anil Reddy", "Bala Krishna"}
    assert gym.get("/reminders/whatsapp", params={"kind": "birthday"}).json()["count"] == 1
    one = gym.get(f"/members/{m1['id']}/whatsapp").json()
    assert "₹600" in one["message"]


# ---------------- cash summary ----------------
def test_cash_summary_per_staff(client, gym: Api):
    branch = gym.get("/branches").json()[0]
    gym.post("/staff", {"full_name": "Desk Priya", "phone": "9666600001", "password": "DeskPass123",
                        "role": "front_desk", "branch_id": branch["id"]})
    desk = Api(client).login("9666600001", "DeskPass123")
    desk.org_id = gym.org_id
    plan = gym.post("/membership-plans", {"name": "Monthly", "duration_days": 30, "price": 3000}).json()
    m = gym.post("/members", {"full_name": "Anil Reddy", "phone": "9888800001"}).json()
    sub = gym.post(f"/members/{m['id']}/subscriptions", {"plan_id": plan["id"]}).json()["subscription"]
    p1 = desk.post(f"/subscriptions/{sub['id']}/payments", {"amount": 1000, "method": "cash"}).json()
    desk.post(f"/subscriptions/{sub['id']}/payments", {"amount": 500, "method": "upi"})
    gym.post(f"/subscriptions/{sub['id']}/payments", {"amount": 700, "method": "cash"})
    p4 = gym.post(f"/subscriptions/{sub['id']}/payments", {"amount": 300, "method": "cash"}).json()
    gym.post(f"/payments/{p4['id']}/void", {"reason": "Duplicate entry"})
    gym.post(f"/payments/{p1['id']}/refund", {"amount": 200, "reason": "Change"})

    s = gym.get("/reports/cash-summary").json()
    assert s["scope"] == "all_staff" and s["cash_in_hand"] == 1500 and s["total"] == 2000
    by_name = {x["name"]: x for x in s["staff"]}
    assert by_name["Desk Priya"]["by_method"]["cash"] == 800 and by_name["Desk Priya"]["refunded_amount"] == 200
    assert by_name["Ravi Kumar"]["voided"] == 1 and by_name["Ravi Kumar"]["total"] == 700
    mine = desk.get("/reports/cash-summary").json()
    assert mine["scope"] == "mine" and [x["name"] for x in mine["staff"]] == ["Desk Priya"]
    assert gym.get("/reports/cash-summary", params={"day": str(date.today() - timedelta(days=1))}).json()["total"] == 0
