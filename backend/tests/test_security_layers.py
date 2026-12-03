"""Row-level security in Postgres, two-step login (authenticator app) and sign-out-everywhere."""
import pytest
from conftest import API, Api, signup
from sqlalchemy import func, select, text
from sqlalchemy.exc import ProgrammingError

from app.core import rls, totp
from app.core.config import get_settings
from app.core.db import SessionLocal, engine
from app.models import Member, User


def _gym_with_member(client, n: str):
    g = signup(client, gym=f"Gym {n}", email=f"o{n}@g.in", phone=f"900000000{n}")
    m = g.post("/members", {"full_name": f"Member {n}", "phone": f"981111111{n}"}).json()
    return g, m


# ---------------- row-level security ----------------
def test_rls_is_installed_on_every_tenant_table():
    with engine.connect() as c:
        assert rls.available(c)
        tables = rls.tenant_tables(c)
        with_policy = set(c.execute(text("SELECT tablename FROM pg_policies WHERE policyname = :p"),
                                    {"p": rls.POLICY}).scalars())
        forced = set(c.execute(text("SELECT relname FROM pg_class WHERE relrowsecurity")).scalars())
    assert len(tables) >= 20
    assert set(tables) <= with_policy, set(tables) - with_policy
    assert set(tables) <= forced


def test_database_hides_other_gyms_even_without_a_filter(client):
    a, ma = _gym_with_member(client, "1")
    b, mb = _gym_with_member(client, "2")
    with SessionLocal() as db:
        rls.enter_tenant(db, a.org_id)
        # a query that "forgot" WHERE org_id = ... still only sees gym A
        assert {m.id for m in db.scalars(select(Member))} == {ma["id"]}
        assert db.get(Member, mb["id"]) is None
        db.commit()  # still applies in the next transaction
        assert db.scalar(select(func.count()).select_from(Member)) == 1
        # writing a row for gym B from inside gym A's request is refused by the database
        db.add(Member(org_id=b.org_id, home_branch_id=1, member_code="X1", full_name="Sneaky", phone="9999999999"))
        with pytest.raises(ProgrammingError):
            db.flush()
        db.rollback()
        # updates can't reach gym B's rows either
        assert db.execute(text("UPDATE members SET notes = 'x' WHERE id = :i"), {"i": mb["id"]}).rowcount == 0
    with SessionLocal() as db:  # a fresh request (pooled connection) carries no gym setting over
        assert db.scalar(select(func.count()).select_from(Member)) == 2


# ---------------- sign out everywhere ----------------
def test_logout_all_ends_every_session(client):
    g = signup(client)
    other = Api(client).login("owner@pf.in", "OwnerPass123")
    refresh = client.post(API + "/auth/login", json={"login": "owner@pf.in", "password": "OwnerPass123"}).json()
    assert g.post("/auth/logout-all").status_code == 200
    assert other.get("/auth/me").status_code == 401
    assert g.get("/auth/me").status_code == 401
    assert client.post(API + "/auth/refresh", json={"refresh_token": refresh["refresh_token"]}).status_code == 401
    assert Api(client).login("owner@pf.in", "OwnerPass123").get("/auth/me").status_code == 200


def test_owner_can_sign_out_a_staff_member(client):
    g = signup(client)
    r = g.post("/staff", {"full_name": "Desk One", "phone": "9666600001", "password": "DeskPass123",
                          "role": "front_desk"}).json()
    desk = Api(client).login("9666600001", "DeskPass123")
    desk.org_id = g.org_id
    assert desk.get("/members").status_code == 200
    assert desk.post(f"/staff/{r['id']}/sign-out").status_code == 403  # desk can't do it
    assert g.post(f"/staff/{r['id']}/sign-out").status_code == 200
    assert desk.get("/members").status_code == 401
    other = signup(client, gym="Other", email="x@o.in", phone="9000000009")
    assert other.post(f"/staff/{r['id']}/sign-out").status_code == 404  # not their staff


# ---------------- two-step login ----------------
def _enable_2fa(api: Api, password: str) -> tuple[str, list[str]]:
    setup = api.post("/auth/2fa/setup", {"password": password}).json()
    secret = setup["secret"]
    assert setup["otpauth_uri"].startswith("otpauth://totp/")
    assert api.post("/auth/2fa/enable", {"code": "000000"}).status_code == 400
    r = api.post("/auth/2fa/enable", {"code": totp._code(secret, totp.current_step())})
    assert r.status_code == 200, r.text
    api.token = r.json()["access_token"]
    return secret, r.json()["backup_codes"]


def test_two_step_login(client, monkeypatch):
    g = signup(client)
    secret, backups = _enable_2fa(g, "OwnerPass123")
    assert len(backups) == 8
    # password alone now gives a challenge, not a session
    r = client.post(API + "/auth/login", json={"login": "owner@pf.in", "password": "OwnerPass123"}).json()
    assert r["mfa_required"] and "access_token" not in r
    challenge = r["mfa_token"]
    # the challenge is not a login token
    assert client.get(API + "/auth/me", headers={"Authorization": f"Bearer {challenge}"}).status_code == 401
    assert client.post(API + "/auth/2fa/verify", json={"mfa_token": challenge, "code": "123456"}).status_code == 401
    # the code already used to switch it on can't be replayed
    used = totp._code(secret, totp.current_step())
    assert client.post(API + "/auth/2fa/verify", json={"mfa_token": challenge, "code": used}).status_code == 401
    # next step's code works once
    nxt = totp._code(secret, totp.current_step() + 1)
    r = client.post(API + "/auth/2fa/verify", json={"mfa_token": challenge, "code": nxt})
    assert r.status_code == 200 and r.json()["access_token"]
    assert client.post(API + "/auth/2fa/verify", json={"mfa_token": challenge, "code": nxt}).status_code == 401
    # a backup code works once
    r = client.post(API + "/auth/login", json={"login": "owner@pf.in", "password": "OwnerPass123"}).json()
    assert client.post(API + "/auth/2fa/verify",
                       json={"mfa_token": r["mfa_token"], "code": backups[0]}).status_code == 200
    r = client.post(API + "/auth/login", json={"login": "owner@pf.in", "password": "OwnerPass123"}).json()
    assert client.post(API + "/auth/2fa/verify",
                       json={"mfa_token": r["mfa_token"], "code": backups[0]}).status_code == 401
    # a password reset doesn't skip the code
    code = client.post(API + "/auth/password/forgot", json={"login": "owner@pf.in"}).json()["dev_code"]
    r = client.post(API + "/auth/password/reset", json={"login": "owner@pf.in", "code": code,
                                                        "new_password": "BrandNewPass1"}).json()
    assert r.get("mfa_required") and "access_token" not in r
    # an SMS code doesn't skip it either
    otp = client.post(API + "/auth/otp/request", json={"phone": "9000000001"}).json()["dev_otp"]
    r = client.post(API + "/auth/otp/verify", json={"phone": "9000000001", "code": otp}).json()
    assert r.get("mfa_required") and "access_token" not in r


def test_admins_must_use_two_step_login_when_required(client, admin, monkeypatch):
    g = signup(client)
    monkeypatch.setattr(get_settings(), "require_admin_2fa", True)
    r = admin.get("/platform/tenants")
    assert r.status_code == 403 and r.json()["detail"]["code"] == "mfa_setup_required"
    admin.org_id = g.org_id
    assert admin.get("/members").status_code == 403  # support access too
    admin.org_id = None
    secret, _ = _enable_2fa(admin, "AdminPass123")
    assert admin.get("/platform/tenants").status_code == 200  # token from enabling carries the second factor
    # a password-only token (e.g. issued before 2FA) is not enough
    with SessionLocal() as db:
        u = db.scalar(select(User).where(User.is_platform_admin.is_(True)))
        from app.core.security import create_access_token, session_claims
        weak = create_access_token(u.id, session_claims(u))
    r = client.get(API + "/platform/tenants", headers={"Authorization": f"Bearer {weak}"})
    assert r.status_code == 401 and r.json()["detail"]["code"] == "mfa_required"
    # full login: password, then code
    r = client.post(API + "/auth/login", json={"login": "admin@manima.co.in", "password": "AdminPass123"}).json()
    r = client.post(API + "/auth/2fa/verify", json={"mfa_token": r["mfa_token"],
                                                    "code": totp._code(secret, totp.current_step() + 1)}).json()
    tok = r["access_token"]
    assert client.get(API + "/platform/tenants", headers={"Authorization": f"Bearer {tok}"}).status_code == 200
    # refreshing keeps the second factor
    r = client.post(API + "/auth/refresh", json={"refresh_token": r["refresh_token"]}).json()
    assert client.get(API + "/platform/tenants",
                      headers={"Authorization": f"Bearer {r['access_token']}"}).status_code == 200


def test_disable_two_step_needs_password_and_code(client):
    g = signup(client)
    secret, backups = _enable_2fa(g, "OwnerPass123")
    assert g.post("/auth/2fa/disable", {"password": "wrong-pass", "code": backups[1]}).status_code == 400
    assert g.post("/auth/2fa/disable", {"password": "OwnerPass123", "code": "000000"}).status_code == 400
    assert g.post("/auth/2fa/disable", {"password": "OwnerPass123", "code": backups[1]}).status_code == 200
    assert g.get("/auth/2fa").json()["enabled"] is False
    r = client.post(API + "/auth/login", json={"login": "owner@pf.in", "password": "OwnerPass123"}).json()
    assert "access_token" in r


def test_totp_matches_the_rfc_example():
    # RFC 6238 test secret "12345678901234567890" at t=59 -> 94287082 (8 digits); last 6 = 287082
    secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
    assert totp._code(secret, 59 // 30) == "287082"


def test_login_always_returns_tokens_or_a_challenge(client, admin):
    """The login page stores access_token/refresh_token unless mfa_required is set; any other shape
    would leave "undefined" in the browser and every request would fail with "Invalid or expired token"."""
    def ok(r):
        assert r.status_code == 200, r.text
        j = r.json()
        if j.get("mfa_required"):
            assert j["mfa_token"] and "access_token" not in j
        else:
            assert j["access_token"] and j["refresh_token"]
            assert client.get(API + "/auth/me", headers={"Authorization": f"Bearer {j['access_token']}"}).status_code == 200
        return j
    ok(client.post(API + "/auth/login", json={"login": "admin@manima.co.in", "password": "AdminPass123"}))
    g = signup(client)
    code = g.get("/auth/me").json()["staff_of"][0]["gym_code"]
    ok(client.post(API + "/auth/login", json={"login": "owner@pf.in", "password": "OwnerPass123", "gym_code": code}))
    _enable_2fa(admin, "AdminPass123")
    assert ok(client.post(API + "/auth/login", json={"login": "admin@manima.co.in", "password": "AdminPass123"}))["mfa_required"]
    # a junk bearer header never blocks logging in
    r = client.post(API + "/auth/login", json={"login": "owner@pf.in", "password": "OwnerPass123"},
                    headers={"Authorization": "Bearer undefined"})
    ok(r)
