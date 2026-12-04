"""Leads board (feature leads_pro): follow-up buckets, contact history, owner, lost reasons, website form, import."""
from datetime import date, timedelta

import pytest
from conftest import API, Api, signup


def _enable(admin, owner, *keys):
    for k in keys:
        assert admin.put(f"/platform/tenants/{owner.org_id}/features/{k}", {"enabled": True}).status_code == 200


@pytest.fixture
def gym(client, admin):
    owner = signup(client, plan="plus")
    _enable(admin, owner, "crm", "leads_pro")
    owner.code = owner.get("/context").json()["gym_code"]
    return owner


def test_off_by_default(client):
    owner = signup(client, plan="premium")
    assert owner.get("/leads/board").status_code == 402
    code = owner.get("/context").json()["gym_code"]
    assert client.get(f"{API}/public/enquiry/{code}").status_code == 404
    assert client.post(f"{API}/public/enquiry/{code}", json={"full_name": "Asha K", "phone": "9811111111"}).status_code == 404


def test_board_buckets_and_contact_flow(gym):
    a = gym.post("/leads", {"full_name": "Asha K", "phone": "9811111111", "source": "walk_in"}).json()
    b = gym.post("/leads", {"full_name": "Bala M", "phone": "9811111112", "source": "instagram",
                            "follow_up_on": str(date.today() - timedelta(days=2))}).json()
    gym.post("/leads", {"full_name": "Chitra P", "phone": "9811111113",
                        "follow_up_on": str(date.today() + timedelta(days=3))})
    board = gym.get("/leads/board").json()
    assert board["counts"] == {"overdue": 1, "today": 1, "upcoming": 1, "none": 0}
    assert board["stats"]["never_contacted"] == 3

    r = gym.post(f"/leads/{a['id']}/notes", {"kind": "call", "text": "Wants evening batch"})
    assert r.status_code == 201, r.text
    out = r.json()
    assert out["status"] == "contacted" and out["contact_count"] == 1 and out["bucket"] == "upcoming"
    assert out["assigned_to"] is not None  # whoever calls first owns it
    r = gym.post(f"/leads/{b['id']}/notes", {"kind": "trial", "next_follow_up_on": str(date.today())}).json()
    assert r["status"] == "trial" and r["bucket"] == "today"
    notes = gym.get(f"/leads/{a['id']}/notes").json()
    assert notes[0]["kind"] == "call" and notes[0]["text"] == "Wants evening batch"
    assert gym.post(f"/leads/{a['id']}/notes", {"kind": "note", "text": "  "}).status_code == 400


def test_lost_needs_reason_and_source_stats(gym):
    a = gym.post("/leads", {"full_name": "Asha K", "phone": "9811111111", "source": "website"}).json()
    b = gym.post("/leads", {"full_name": "Bala M", "phone": "9811111112", "source": "website"}).json()
    assert gym.patch(f"/leads/{a['id']}/board", {"status": "lost"}).status_code == 400
    r = gym.patch(f"/leads/{a['id']}/board", {"status": "lost", "lost_reason": "Too far"})
    assert r.status_code == 200 and r.json()["lost_reason"] == "Too far"
    m = gym.post("/members", {"full_name": "Bala M", "phone": "9811111112", "lead_id": b["id"]})
    assert m.status_code == 201, m.text
    board = gym.get("/leads/board").json()
    web = next(s for s in board["by_source"] if s["source"] == "website")
    assert web == {"source": "website", "enquiries": 2, "converted": 1, "lost": 1, "conversion_pct": 50}
    assert board["lost_reasons"] == [{"reason": "Too far", "count": 1}]
    assert board["stats"]["conversion_pct"] == 50
    assert {x["id"] for x in board["closed"]} == {a["id"], b["id"]}


def test_assign_only_to_own_staff(gym, client, admin):
    lead = gym.post("/leads", {"full_name": "Asha K", "phone": "9811111111"}).json()
    other = signup(client, gym="Iron Den", email="o@iron.in", phone="9000000077", plan="plus")
    other_user = other.get("/staff").json()[0]["user_id"]
    assert gym.patch(f"/leads/{lead['id']}/board", {"assigned_to": other_user}).status_code == 404
    me = gym.get("/staff").json()[0]["user_id"]
    r = gym.patch(f"/leads/{lead['id']}/board", {"assigned_to": me})
    assert r.status_code == 200 and r.json()["assigned_name"] == "Ravi Kumar"
    assert len(gym.get("/leads/board", params={"mine": True}).json()["open"]) == 1


def test_website_form(gym, client):
    info = client.get(f"{API}/public/enquiry/{gym.code.lower()}")
    assert info.status_code == 200 and info.json()["gym_name"] == "Power Fit"
    body = {"full_name": "Deepa R", "phone": "+91 98111 11114", "interest": "Zumba", "preferred_time": "Evening"}
    r = client.post(f"{API}/public/enquiry/{gym.code}", json=body)
    assert r.status_code == 201 and "Power Fit" in r.json()["message"]
    # asking again doesn't make a duplicate card; it adds a note and puts it on today's list
    assert client.post(f"{API}/public/enquiry/{gym.code}", json={**body, "source": "instagram"}).status_code == 201
    leads = gym.get("/leads").json()
    assert len(leads) == 1 and leads[0]["source"] == "website" and leads[0]["phone"] == "9811111114"
    assert "Evening" in leads[0]["interest"]
    assert "instagram" in gym.get(f"/leads/{leads[0]['id']}/notes").json()[0]["text"]
    # bots that fill the hidden field are dropped quietly
    assert client.post(f"{API}/public/enquiry/{gym.code}",
                       json={"full_name": "Bot", "phone": "9811111115", "company": "spam"}).status_code == 201
    assert len(gym.get("/leads").json()) == 1
    assert client.get(f"{API}/public/enquiry/NOPE99").status_code == 404


def test_import_and_export(gym):
    gym.post("/leads", {"full_name": "Asha K", "phone": "9811111111"})
    csv = ("Full name,Phone,Interested in,Source,Enquiry date,Follow up on\n"
           "Asha K,9811111111,PT,walk-in,,\n"
           "Kiran S,9811111120,Weight loss,Insta,01-11-2026,10-12-2026\n"
           "X,12,,,,\n").encode()
    r = gym.post("/leads/import", files={"file": ("e.csv", csv)})
    assert r.status_code == 200, r.text
    assert r.json()["summary"] == {"ok": 1, "skipped": 1, "error": 1}
    assert len(gym.get("/leads").json()) == 1  # dry run adds nothing
    r = gym.post("/leads/import", files={"file": ("e.csv", csv)}, params={"dry_run": False}).json()
    assert r["summary"]["created"] == 1
    kiran = next(x for x in gym.get("/leads").json() if x["full_name"] == "Kiran S")
    assert kiran["source"] == "instagram" and kiran["follow_up_on"] == "2026-12-10"
    x = gym.get("/exports/leads.xlsx")
    assert x.status_code == 200 and x.content[:2] == b"PK"
    assert gym.get("/leads/import/template.xlsx").status_code == 200


def test_front_desk_cannot_export(gym, client):
    branch = gym.get("/branches").json()[0]
    gym.post("/staff", {"full_name": "Desk D", "phone": "9700000001", "password": "DeskPass123",
                        "role": "front_desk", "branch_id": branch["id"]})
    desk = Api(client)
    desk.login("9700000001", "DeskPass123")
    desk.org_id = gym.org_id
    assert desk.get("/leads/board").status_code == 200
    assert desk.get("/exports/leads.xlsx").status_code == 403


def test_joining_counts_as_converted_on_scorecard(gym, admin):
    _enable(admin, gym, "staff_scorecard")
    lead = gym.post("/leads", {"full_name": "Asha K", "phone": "9811111111"}).json()
    gym.post(f"/leads/{lead['id']}/notes", {"kind": "call"})
    assert gym.post("/members", {"full_name": "Asha K", "phone": "9811111111", "lead_id": lead["id"]}).status_code == 201
    me = gym.get("/staff/scorecard").json()["staff"][0]
    assert me["leads_converted"] == 1 and me["leads_contacted"] == 1 and me["members_added"] == 1
