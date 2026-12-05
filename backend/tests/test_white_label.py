"""White-label (opt-in white_label): the gym's own logo, login pages, banners, member home, no Gymozo branding."""
import io
import logging
from datetime import date, timedelta

import pytest
from PIL import Image

from conftest import API, Api, signup
from app.core import brand
from app.core.catalog import DEFAULT_PLANS
from app.core.cors import clear_cache
from app.modules import notify


def _png(w=400, h=200, color=(220, 30, 60, 255)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGBA", (w, h), color).save(buf, "PNG")
    return buf.getvalue()


def _jpg(w=1200, h=600) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (w, h), (20, 80, 200)).save(buf, "JPEG")
    return buf.getvalue()


def _upload(api: Api, kind: str, data: bytes, name="x.png"):
    return api.c.post(API + "/branding/upload", params={"kind": kind}, files={"file": (name, data, "image/png")},
                      headers=api._h())


def _login_member(client, phone, gym_code=None) -> Api:
    body = {"phone": phone, **({"gym_code": gym_code} if gym_code else {})}
    otp = client.post(API + "/auth/otp/request", json=body).json()["dev_otp"]
    api = Api(client)
    api.token = client.post(API + "/auth/otp/verify", json={"phone": phone, "code": otp}).json()["access_token"]
    return api


@pytest.fixture
def gym(client, admin):
    owner = signup(client, plan="basic")
    assert admin.put(f"/platform/tenants/{owner.org_id}/features/white_label", {"enabled": True}).status_code == 200
    owner.code = owner.get("/context").json()["gym_code"]
    return owner


def test_off_by_default_in_every_plan(client, admin):
    assert all("white_label" not in p["features"] for p in DEFAULT_PLANS)
    owner = signup(client, plan="premium")
    ctx = owner.get("/context").json()
    assert ctx["white_label"] is False and ctx["brand"] is None
    view = owner.get("/branding").json()
    assert view["available"] is False
    r = owner.put("/branding", {"app_name": "Power Fit"})
    assert r.status_code == 402
    assert _upload(owner, "logo", _png()).status_code == 402
    gym = client.get(API + f"/public/gym/{ctx['gym_code']}").json()
    assert gym["white_label"] is False and gym["cover_url"] is None
    # receipts and the QR poster keep "Powered by Gymozo" for normal gyms
    assert admin.get(f"/platform/tenants/{owner.org_id}").json()["white_label"]["feature_on"] is False


def test_owner_sets_up_the_gyms_own_app(client, gym):
    r = gym.put("/branding", {
        "app_name": "Power Fit Club", "short_name": "PowerFit", "tagline": "Train hard, live strong",
        "welcome": "Welcome back, champ!", "accent": "#E11D48", "menu": "#111827",
        "hours": [{"label": "Mon to Sat", "time": "5:30 AM to 10 PM"}, {"label": "Sunday", "time": "Closed"},
                  {"label": "", "time": ""}],
        "contact": {"phone": "9000000001", "whatsapp": "919000000001", "instagram": "@powerfit.hyd",
                    "map_url": "https://maps.google.com/?q=Power+Fit"}})
    assert r.status_code == 200, r.text
    v = r.json()
    assert v["hours"] == [{"label": "Mon to Sat", "time": "5:30 AM to 10 PM"}, {"label": "Sunday", "time": "Closed"}]
    assert v["contact"]["instagram"] == "powerfit.hyd"
    # bad input is refused
    assert gym.put("/branding", {"accent": "red"}).status_code == 422
    assert gym.put("/branding", {"contact": {"map_url": "javascript:alert(1)"}}).status_code == 422

    logo = _upload(gym, "logo", _png())
    assert logo.status_code == 201, logo.text
    cover = _upload(gym, "cover", _jpg(), "c.jpg")
    assert cover.status_code == 201
    photo = _upload(gym, "photo", _jpg(800, 600), "p.jpg").json()

    # the image is served publicly with a long cache, re-encoded
    url = logo.json()["url"]
    path = url.split("/api/v1", 1)[1]
    img = client.get(API + path)
    assert img.status_code == 200 and img.headers["content-type"] == "image/png"
    assert "immutable" in img.headers["cache-control"]
    assert client.get(API + path.replace(path.split("-")[1][:16], "0" * 16)).status_code == 404

    # public login-page brand
    p = client.get(API + f"/public/gym/{gym.code}").json()
    assert p["white_label"] is True and p["app_name"] == "Power Fit Club" and p["welcome"] == "Welcome back, champ!"
    assert p["logo_url"] == url and p["cover_url"] and p["icon_url"] and p["icon192_url"]
    assert p["accent"] == "#e11d48" and p["primary_color"] == "#e11d48"
    icon = client.get(API + p["icon_url"].split("/api/v1", 1)[1])
    assert Image.open(io.BytesIO(icon.content)).size == (512, 512)

    # staff app: brand + brand colours as the theme
    ctx = gym.get("/context").json()
    assert ctx["white_label"] is True and ctx["brand"]["app_name"] == "Power Fit Club"
    assert ctx["theme"]["preset"] == "custom" and ctx["theme"]["custom"]["accent"] == "#e11d48"
    assert ctx["theme"]["custom"]["menu"] == "#111827" and ctx["logo_url"] == url

    # remove a photo, replace the logo (old file is gone)
    old_logo = path
    assert _upload(gym, "logo", _png(300, 300)).status_code == 201
    assert client.get(API + old_logo).status_code == 404
    r = gym.delete("/branding/photo", params={"asset_id": photo["asset_id"]})
    assert r.status_code == 200 and r.json()["photos"] == []
    assert gym.delete("/branding/cover").json()["profile"]["cover_url"] is None


def test_uploads_are_checked(client, gym):
    assert _upload(gym, "logo", b"<svg onload=alert(1)>", "x.svg").status_code == 400
    assert _upload(gym, "logo", b"").status_code == 400
    assert _upload(gym, "logo", b"GIF89a" + b"0" * 100).status_code == 400
    big = b"\x89PNG" + b"0" * (brand.MAX_UPLOAD + 10)
    assert _upload(gym, "logo", big).status_code in (400, 413)
    r = gym.c.post(API + "/branding/upload", params={"kind": "avatar"}, files={"file": ("x.png", _png(), "image/png")},
                   headers=gym._h())
    assert r.status_code == 422
    for _ in range(brand.MAX_PHOTOS):
        assert _upload(gym, "photo", _jpg(300, 200)).status_code == 201
    r = _upload(gym, "photo", _jpg(300, 200))
    assert r.status_code == 400 and "up to" in r.text


def test_only_the_owner_changes_the_brand(client, gym):
    r = gym.post("/staff", {"full_name": "Desk", "email": "desk@pf.in", "phone": "9000000077", "password": "DeskPass123",
                            "role": "manager"})
    assert r.status_code == 201, r.text
    mgr = Api(client).login("desk@pf.in", "DeskPass123")
    mgr.org_id = gym.org_id
    assert mgr.get("/branding").status_code == 200
    assert mgr.put("/branding", {"app_name": "Hacked"}).status_code == 403


def test_banners_rotate_on_member_home(client, gym):
    img = _upload(gym, "banner", _jpg()).json()
    today = date.today()
    ok = gym.post("/branding/banners", {"kind": "offer", "title": "Diwali offer: 20% off", "body": "Till Sunday",
                                       "asset_id": img["asset_id"], "sort_order": 1})
    assert ok.status_code == 201, ok.text
    gym.post("/branding/banners", {"kind": "event", "title": "Zumba Saturday", "sort_order": 0})
    gym.post("/branding/banners", {"kind": "announcement", "title": "Old news", "ends_on": str(today - timedelta(days=1))})
    gym.post("/branding/banners", {"kind": "announcement", "title": "Paused", "is_active": False})
    bad = gym.post("/branding/banners", {"title": "Wrong dates", "starts_on": str(today), "ends_on": str(today - timedelta(days=2))})
    assert bad.status_code == 400
    assert gym.post("/branding/banners", {"title": "Bad link", "link_url": "http://x.in"}).status_code == 422
    assert len(gym.get("/branding/banners").json()) == 4

    m = gym.post("/members", {"full_name": "Priya", "phone": "9811100001"}).json()
    plan = gym.get("/membership-plans").json()[0]
    gym.post(f"/members/{m['id']}/subscriptions", {"plan_id": plan["id"], "payment": {"amount": 1}})
    gym.put("/branding", {"app_name": "Power Fit Club", "hours": [{"label": "Daily", "time": "6 AM to 10 PM"}],
                          "contact": {"whatsapp": "919000000001"}})
    _upload(gym, "photo", _jpg(800, 600))
    member = _login_member(client, "9811100001", gym.code)
    g = member.get("/me/gyms").json()[0]
    b = g["brand"]
    assert [x["title"] for x in b["banners"]] == ["Zumba Saturday", "Diwali offer: 20% off"]
    assert b["banners"][1]["image_url"] == img["url"]
    assert b["app_name"] == "Power Fit Club" and b["hours"][0]["label"] == "Daily" and len(b["photos"]) == 1
    assert b["contact"]["whatsapp"] == "919000000001"

    # editing a banner's image deletes the old image; deleting a banner deletes its image
    banner = ok.json()
    img2 = _upload(gym, "banner", _jpg()).json()
    r = gym.put(f"/branding/banners/{banner['id']}", {"title": "Diwali offer", "asset_id": img2["asset_id"]})
    assert r.status_code == 200 and r.json()["image_url"] == img2["url"]
    assert client.get(API + img["url"].split("/api/v1", 1)[1]).status_code == 404
    assert gym.delete(f"/branding/banners/{banner['id']}").status_code == 204
    assert client.get(API + img2["url"].split("/api/v1", 1)[1]).status_code == 404


def test_banner_images_and_banners_stay_in_their_gym(client, admin, gym):
    other = signup(client, gym="Iron Den", email="o2@id.in", phone="9000000002")
    admin.put(f"/platform/tenants/{other.org_id}/features/white_label", {"enabled": True})
    img = _upload(gym, "banner", _jpg()).json()
    banner = gym.post("/branding/banners", {"title": "Ours"}).json()
    r = other.post("/branding/banners", {"title": "Steal", "asset_id": img["asset_id"]})
    assert r.status_code == 400
    assert other.put(f"/branding/banners/{banner['id']}", {"title": "Mine now"}).status_code == 404
    assert other.delete(f"/branding/banners/{banner['id']}").status_code == 404
    assert other.get("/branding/banners").json() == []


def test_member_home_is_plain_for_normal_gyms(client, admin):
    owner = signup(client, plan="basic")
    m = owner.post("/members", {"full_name": "Asha", "phone": "9811100002"}).json()
    assert m["id"]
    member = _login_member(client, "9811100002")
    assert member.get("/me/gyms").json()[0]["brand"] is None


def test_no_gym_os_branding_on_receipts_posters_and_messages(client, gym, caplog):
    gym.put("/branding", {"accent": "#0f766e"})
    _upload(gym, "logo", _png())
    m = gym.post("/members", {"full_name": "Priya", "phone": "9811100003"}).json()
    plan = gym.get("/membership-plans").json()[0]
    sub = gym.post(f"/members/{m['id']}/subscriptions", {"plan_id": plan["id"], "payment": {"amount": 1000}}).json()
    pay = gym.get("/payments").json()["items"][0]
    html = gym.get(f"/payments/{pay['id']}/receipt").text
    assert "Gymozo" not in html and "Manima" not in html and 'src="data:image/png;base64,' in html
    assert sub

    branch = gym.get("/branches").json()[0]
    poster = gym.get(f"/branches/{branch['id']}/qr-poster.png")
    assert poster.status_code == 200

    # OTP for a member of a white-label gym carries the gym's name, not Gymozo
    with caplog.at_level(logging.INFO, logger="gymos.notify"):
        client.post(API + "/auth/otp/request", json={"phone": "9811100003", "gym_code": gym.code})
    assert "Your Power Fit login OTP" in caplog.text
    # someone who isn't a member of that gym gets the neutral text
    assert notify.render("otp", {"code": "123456"}).startswith("Your Gymozo login OTP")


def test_plain_gym_receipt_keeps_powered_by(client):
    owner = signup(client, plan="basic", email="o3@x.in", phone="9000000003", gym="Basic Gym")
    m = owner.post("/members", {"full_name": "Kiran", "phone": "9811100004"}).json()
    plan = owner.get("/membership-plans").json()[0]
    owner.post(f"/members/{m['id']}/subscriptions", {"plan_id": plan["id"], "payment": {"amount": 1000}})
    pay = owner.get("/payments").json()["items"][0]
    assert "Powered by Gymozo" in owner.get(f"/payments/{pay['id']}/receipt").text


def test_email_comes_from_the_gym(monkeypatch, gym):
    sent = {}
    monkeypatch.setattr(notify, "_send_email", lambda to, text, subject, sender_name=None, reply_to=None:
                        sent.update(to=to, name=sender_name, reply=reply_to))
    from app.core.config import get_settings
    monkeypatch.setattr(get_settings(), "email_provider", "smtp")
    from app.core.db import SessionLocal
    with SessionLocal() as db:
        notify.queue(db, org_id=gym.org_id, channel="email", recipient="m@x.in", template="renewal_due",
                     payload={"name": "Priya", "plan": "Monthly", "gym": "Power Fit", "end_date": "1 Jan"})
        db.commit()
        notify.dispatch_queued(db)
    assert sent["name"] == "Power Fit" and sent["reply"] == "owner@pf.in"


def test_custom_domain_set_by_manima(client, admin, gym):
    url = f"/platform/tenants/{gym.org_id}/white-label"
    assert admin.put(url, {"custom_domain": "not a domain"}).status_code == 400
    assert admin.put(url, {"custom_domain": "gym.manima.co.in"}).status_code == 400
    r = admin.put(url, {"custom_domain": "https://App.PowerFitGym.in/"})
    assert r.status_code == 200 and r.json()["custom_domain"] == "app.powerfitgym.in"
    other = signup(client, gym="Iron Den", email="o2@id.in", phone="9000000002")
    assert admin.put(f"/platform/tenants/{other.org_id}/white-label", {"custom_domain": "app.powerfitgym.in"}).status_code == 400

    assert client.get(API + "/public/domain/app.powerfitgym.in").json()["gym_code"] == gym.code
    assert client.get(API + "/public/domain-check", params={"domain": "app.powerfitgym.in"}).status_code == 200
    assert client.get(API + "/public/domain-check", params={"domain": "evil.example.com"}).status_code == 404

    # the gym's own address may call the API from a browser (CORS); others may not
    clear_cache()
    pre = {"Access-Control-Request-Method": "GET"}
    ok = client.options(API + "/public/plans", headers={"Origin": "https://app.powerfitgym.in", **pre})
    assert ok.headers.get("access-control-allow-origin") == "https://app.powerfitgym.in"
    bad = client.options(API + "/public/plans", headers={"Origin": "https://evil.example.com", **pre})
    assert "access-control-allow-origin" not in bad.headers
    http = client.options(API + "/public/plans", headers={"Origin": "http://app.powerfitgym.in", **pre})
    assert "access-control-allow-origin" not in http.headers

    # switching white-label off stops the domain at once
    admin.put(f"/platform/tenants/{gym.org_id}/features/white_label", {"enabled": False})
    assert client.get(API + "/public/domain/app.powerfitgym.in").status_code == 404
    assert client.get(API + "/public/domain-check", params={"domain": "app.powerfitgym.in"}).status_code == 404
    gone = client.options(API + "/public/plans", headers={"Origin": "https://app.powerfitgym.in", **pre})
    assert "access-control-allow-origin" not in gone.headers
    assert admin.put(url, {"custom_domain": ""}).json()["custom_domain"] is None


def test_settings_update_keeps_the_brand(client, gym):
    gym.put("/branding", {"app_name": "Power Fit Club", "accent": "#e11d48"})
    _upload(gym, "logo", _png())
    assert gym.patch("/settings", {"name": "Power Fit Gym", "branding": {"primary_color": "#E11D48", "logo_url": ""}}).status_code == 200
    ctx = gym.get("/context").json()
    assert ctx["brand"]["app_name"] == "Power Fit Club" and ctx["brand"]["logo_url"]
