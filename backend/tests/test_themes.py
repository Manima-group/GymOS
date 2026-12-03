"""Paid custom themes: Plus/Premium only, switched on by Manima, owner picks within what Manima allows."""
from conftest import API, Api, signup

DEFAULT = {"preset": "ember", "motion": "glide", "custom": None}


def _ctx_theme(api: Api):
    return api.get("/context").json()["theme"]


def test_default_look_until_manima_turns_it_on(client, admin):
    owner = signup(client, plan="premium")
    assert _ctx_theme(owner) == DEFAULT
    view = owner.get("/settings/appearance").json()
    assert view["available"] is False and view["plan_ok"] is True
    r = owner.put("/settings/appearance", {"preset": "sapphire"})
    assert r.status_code == 400 and "Manima" in r.text
    # Manima can save a theme before switching the feature on; the gym still sees the default
    assert admin.put(f"/platform/tenants/{owner.org_id}/theme", {"preset": "emerald"}).status_code == 200
    assert _ctx_theme(owner) == DEFAULT
    admin.put(f"/platform/tenants/{owner.org_id}/features/custom_themes", {"enabled": True})
    assert _ctx_theme(owner) == {"preset": "emerald", "motion": "breathe", "custom": None}


def test_basic_plan_cannot_get_themes(client, admin):
    owner = signup(client, plan="basic")
    admin.put(f"/platform/tenants/{owner.org_id}/features/custom_themes", {"enabled": True})
    r = admin.put(f"/platform/tenants/{owner.org_id}/theme", {"preset": "plum"})
    assert r.status_code == 400 and "Plus and Premium" in r.text
    assert _ctx_theme(owner) == DEFAULT
    assert admin.get(f"/platform/tenants/{owner.org_id}").json()["theme"]["available"] is False


def test_admin_custom_colors_and_owner_choices(client, admin):
    owner = signup(client, plan="plus")
    admin.put(f"/platform/tenants/{owner.org_id}/features/custom_themes", {"enabled": True})
    bad = admin.put(f"/platform/tenants/{owner.org_id}/theme", {"preset": "custom", "custom": {"menu": "blue", "accent": "#ff0000", "tint": "#ffffff"}})
    assert bad.status_code == 422
    assert admin.put(f"/platform/tenants/{owner.org_id}/theme", {"preset": "custom"}).status_code == 400
    r = admin.put(f"/platform/tenants/{owner.org_id}/theme", {
        "preset": "custom", "motion": "shimmer", "custom": {"menu": "#14213D", "accent": "#FCA311", "tint": "#F5F5F5"},
        "allowed": ["custom", "ember", "sapphire"]})
    assert r.status_code == 200, r.text
    assert _ctx_theme(owner) == {"preset": "custom", "motion": "shimmer",
                                 "custom": {"menu": "#14213d", "accent": "#fca311", "tint": "#f5f5f5"}}
    # owner may switch only between allowed themes
    assert owner.put("/settings/appearance", {"preset": "plum"}).status_code == 400
    assert owner.put("/settings/appearance", {"preset": "sapphire", "motion": "shimmer"}).status_code == 200
    assert _ctx_theme(owner)["preset"] == "sapphire"
    # the theme survives a branding update from settings and shows in /auth/me
    owner.patch("/settings", {"name": "Power Fit Gym"})
    assert owner.get("/auth/me").json()["staff_of"][0]["theme"]["preset"] == "sapphire"
    # Manima can lock it
    admin.put(f"/platform/tenants/{owner.org_id}/theme", {"preset": "ember", "owner_can_change": False})
    r = owner.put("/settings/appearance", {"preset": "ember"})
    assert r.status_code == 400 and "fixed" in r.text
    # switching the add-on off brings back the default look but keeps the saved choice
    admin.put(f"/platform/tenants/{owner.org_id}/features/custom_themes", {"enabled": False})
    assert _ctx_theme(owner) == DEFAULT
    assert admin.get(f"/platform/tenants/{owner.org_id}").json()["theme"]["preset"] == "ember"


def test_only_owner_changes_theme(client, admin):
    owner = signup(client, plan="premium")
    admin.put(f"/platform/tenants/{owner.org_id}/features/custom_themes", {"enabled": True})
    branch = owner.get("/branches").json()[0]
    owner.post("/staff", {"full_name": "Desk Anu", "phone": "9666600021", "password": "DeskPass123",
                          "role": "manager", "branch_id": branch["id"]})
    mgr = Api(client).login("9666600021", "DeskPass123")
    mgr.org_id = owner.org_id
    assert mgr.put("/settings/appearance", {"preset": "plum"}).status_code == 403
