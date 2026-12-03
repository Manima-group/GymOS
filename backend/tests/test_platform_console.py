"""Admin console: per-gym detail, attention flags, filters and readable audit log."""
from datetime import date, timedelta

from conftest import signup

from app.models import Organization


def test_tenant_detail_has_owner_branches_and_staff(client, admin):
    owner = signup(client)
    t = admin.get(f"/platform/tenants/{owner.org_id}").json()
    assert t["owner"]["name"] == "Ravi Kumar" and t["plan_name"] == "Basic"
    assert len(t["branches"]) == 1 and t["branches"][0]["area"] == "Kukatpally"
    assert t["staff"][0]["role"] == "owner"


def test_attention_flags_and_dashboard(client, admin, db):
    owner = signup(client)
    org = db.get(Organization, owner.org_id)
    org.trial_ends_at = date.today() + timedelta(days=3)
    db.commit()
    t = admin.get(f"/platform/tenants/{owner.org_id}").json()
    assert any(a["code"] == "trial_ending" for a in t["attention"])
    admin.patch(f"/platform/tenants/{owner.org_id}", {"status": "past_due"})
    dash = admin.get("/platform/dashboard").json()
    row = next(r for r in dash["needs_attention"] if r["id"] == owner.org_id)
    assert row["items"][0]["level"] == "danger"
    assert dash["recent_signups"][0]["id"] == owner.org_id


def test_tenant_list_filters_and_counts(client, admin):
    signup(client)
    signup(client, gym="Iron House", email="o2@ih.in", phone="9000000002", plan="plus")
    r = admin.get("/platform/tenants", params={"plan": "plus"}).json()
    assert r["total"] == 1 and r["items"][0]["name"] == "Iron House"
    assert r["counts"]["trial"] == 2


def test_audit_has_names(client, admin):
    owner = signup(client)
    admin.put(f"/platform/tenants/{owner.org_id}/features/crm", {"enabled": True})
    a = admin.get("/platform/audit", params={"org_id": owner.org_id}).json()
    assert a[0]["action"] == "tenant.feature_override" and a[0]["org_name"] == "Power Fit"
    assert a[0]["user_name"]


def test_support_session_is_audited(client, admin):
    owner = signup(client)
    r = admin.post(f"/platform/tenants/{owner.org_id}/support-session", {"reason": "Owner asked for help"})
    assert r.status_code == 201
    a = admin.get("/platform/audit", params={"org_id": owner.org_id}).json()
    assert a[0]["action"] == "support.open" and a[0]["data"]["reason"] == "Owner asked for help"
    assert "description" in admin.get("/platform/features").json()[0]
