"""White-label: the gym's own app (feature `white_label`, OFF by default; Manima switches it on per gym).

With it on, members and staff see the gym's brand instead of Gymozo: its logo, cover photo, colours and name on the
login pages, the member home and the staff menu; rotating banners for offers and events; the gym's photos, opening
hours and contact buttons; an installable phone app with the gym's icon and name; and no "Powered by Gymozo" on
receipts, invoices, QR posters, emails or messages. Manima can also point the gym's own web address at the app
(custom_domain, see docs/WHITE_LABEL.md).

Stored in organizations.branding["brand"]: text fields, two colours, hours, contact and image references
({"id", "sha", "ext"} of a BrandAsset row). Images are re-encoded on upload (PNG for logos, JPEG for photos) and
served publicly by /public/brand/{id}-{sha}.{ext}, so a changed image always gets a new link.
"""
import hashlib
import io
import re
import warnings
from datetime import date

from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.entitlements import enabled_features
from app.core.errors import bad_request
from app.models import BrandAsset, GymBanner, Organization

FEATURE = "white_label"
PLATFORM = "Gymozo"
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
MAX_UPLOAD = 5 * 1024 * 1024
MAX_PIXELS = 40_000_000
MAX_PHOTOS = 8
MAX_BANNERS = 12
# kind: (longest side in px, format)
SPECS = {"logo": (1024, "PNG"), "cover": (1920, "JPEG"), "photo": (1600, "JPEG"), "banner": (1600, "JPEG")}
ICON_SIZES = (192, 512)
DOMAIN = re.compile(r"^(?=.{4,253}$)([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")
RESERVED_DOMAINS = ("manima.co.in", "localhost")


# ---------------- what the owner edits ----------------
class HoursRow(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: str = Field(max_length=40, description="e.g. Mon to Sat")
    time: str = Field(max_length=40, description="e.g. 5:30 AM to 10:00 PM, or Closed")


class Contact(BaseModel):
    model_config = ConfigDict(extra="forbid")
    phone: str = Field("", max_length=15, pattern=r"^[0-9+ ]*$")
    whatsapp: str = Field("", max_length=15, pattern=r"^[0-9+ ]*$")
    email: str = Field("", max_length=160)
    address: str = Field("", max_length=240)
    map_url: str = Field("", max_length=400, pattern=r"^(https://[^\s\"'<>]+)?$")
    instagram: str = Field("", max_length=60, pattern=r"^[A-Za-z0-9._]*$", description="handle without @")
    website: str = Field("", max_length=300, pattern=r"^(https://[^\s\"'<>]+)?$")

    @field_validator("instagram", mode="before")
    @classmethod
    def strip_at(cls, v):
        return v.strip().lstrip("@") if isinstance(v, str) else v


class BrandIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    app_name: str = Field("", max_length=40, description="name on the app and the phone home screen; gym name if blank")
    short_name: str = Field("", max_length=14, description="name under the home-screen icon")
    tagline: str = Field("", max_length=80)
    welcome: str = Field("", max_length=160, description="welcome line on the login pages")
    accent: str = Field("", description="brand colour for buttons and highlights, e.g. #e11d48")
    menu: str = Field("", description="dark colour for the staff menu, e.g. #111827")
    hours: list[HoursRow] = Field(default_factory=list, max_length=7)
    contact: Contact = Field(default_factory=Contact)

    @field_validator("accent", "menu")
    @classmethod
    def hex_or_blank(cls, v: str) -> str:
        if v and not HEX.match(v):
            raise ValueError("use a colour like #e11d48")
        return v.lower()


class BannerIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: str = Field("offer", pattern="^(offer|event|announcement)$")
    title: str = Field(min_length=2, max_length=80)
    body: str = Field("", max_length=200)
    asset_id: int | None = None
    link_url: str = Field("", max_length=300, pattern=r"^(https://[^\s\"'<>]+)?$")
    starts_on: date | None = None
    ends_on: date | None = None
    sort_order: int = Field(0, ge=0, le=1000)
    is_active: bool = True


# ---------------- reading ----------------
def is_on(feats: set[str]) -> bool:
    return FEATURE in feats


def stored(org: Organization) -> dict:
    return dict((org.branding or {}).get("brand") or {})


def _save(org: Organization, b: dict) -> None:
    org.branding = {**(org.branding or {}), "brand": b}  # reassign so SQLAlchemy sees the change


def asset_url(ref: dict | None) -> str | None:
    if not ref:
        return None
    return f"{get_settings().public_api_url.rstrip('/')}/api/v1/public/brand/{ref['id']}-{ref['sha']}.{ref['ext']}"


def _ref(a: BrandAsset) -> dict:
    return {"id": a.id, "sha": a.sha, "ext": "png" if a.content_type == "image/png" else "jpg"}


def mix(a: str, b: str, t: float) -> str:
    x, y = (tuple(int(h[i:i + 2], 16) for i in (1, 3, 5)) for h in (a, b))
    return "#" + "".join(f"{round(x[i] + (y[i] - x[i]) * t):02x}" for i in range(3))


def colors(org: Organization) -> dict | None:
    """The gym's brand colours as a theme (menu, accent, tint), or None when the owner hasn't picked any."""
    b = stored(org)
    accent = b.get("accent")
    if not accent:
        return None
    menu = b.get("menu") or mix(accent, "#000000", 0.78)
    return {"menu": menu, "accent": accent, "tint": mix(accent, "#ffffff", 0.95)}


def platform_name(feats: set[str]) -> str | None:
    """'Gymozo', or None when the gym's own brand replaces ours."""
    return None if is_on(feats) else PLATFORM


def profile(db: Session, org: Organization, feats: set[str] | None = None) -> dict:
    """Public face of the gym: login pages, install prompt, staff menu. Safe to show to anyone with the gym code."""
    feats = enabled_features(db, org) if feats is None else feats
    on = is_on(feats)
    b = stored(org) if on else {}
    branding = org.branding or {}
    logo = asset_url(b.get("logo")) or branding.get("logo_url") or None
    return {
        "gym_code": org.gym_code, "name": org.name, "white_label": on,
        "app_name": (b.get("app_name") or org.name) if on else org.name,
        "short_name": (b.get("short_name") or (b.get("app_name") or org.name)[:14]) if on else None,
        "tagline": b.get("tagline") or None, "welcome": b.get("welcome") or None,
        "logo_url": logo, "cover_url": asset_url(b.get("cover")),
        "icon_url": asset_url(b.get("icon512")), "icon192_url": asset_url(b.get("icon192")),
        "accent": b.get("accent") or branding.get("primary_color") or None, "menu": b.get("menu") or None,
        "custom_domain": org.custom_domain if on else None,
    }


def active_banners(db: Session, org_id: int, today: date | None = None) -> list[GymBanner]:
    today = today or date.today()
    return list(db.scalars(select(GymBanner).where(
        GymBanner.org_id == org_id, GymBanner.is_active.is_(True),
        or_(GymBanner.starts_on.is_(None), GymBanner.starts_on <= today),
        or_(GymBanner.ends_on.is_(None), GymBanner.ends_on >= today),
    ).order_by(GymBanner.sort_order, GymBanner.id).limit(MAX_BANNERS)))


def banner_out(db: Session, x: GymBanner) -> dict:
    a = db.get(BrandAsset, x.asset_id) if x.asset_id else None
    return {"id": x.id, "kind": x.kind, "title": x.title, "body": x.body, "image_url": asset_url(_ref(a)) if a else None,
            "asset_id": x.asset_id, "link_url": x.link_url or None, "starts_on": x.starts_on, "ends_on": x.ends_on,
            "sort_order": x.sort_order, "is_active": x.is_active}


def member_view(db: Session, org: Organization, feats: set[str]) -> dict | None:
    """Everything the member home shows for a white-label gym, or None for a normal gym."""
    if not is_on(feats):
        return None
    b = stored(org)
    return {**profile(db, org, feats),
            "photos": [asset_url(p) for p in b.get("photos") or []],
            "hours": b.get("hours") or [], "contact": b.get("contact") or {},
            "banners": [banner_out(db, x) for x in active_banners(db, org.id)]}


def owner_view(db: Session, org: Organization, feats: set[str]) -> dict:
    b = stored(org)
    return {"available": is_on(feats), "profile": profile(db, org, feats),
            "app_name": b.get("app_name", ""), "short_name": b.get("short_name", ""), "tagline": b.get("tagline", ""),
            "welcome": b.get("welcome", ""), "accent": b.get("accent", ""), "menu": b.get("menu", ""),
            "hours": b.get("hours") or [], "contact": {**Contact().model_dump(), **(b.get("contact") or {})},
            "photos": [{"id": p["id"], "url": asset_url(p)} for p in b.get("photos") or []],
            "banners": [banner_out(db, x) for x in db.scalars(select(GymBanner).where(GymBanner.org_id == org.id)
                                                               .order_by(GymBanner.sort_order, GymBanner.id))],
            "custom_domain": org.custom_domain, "public_base_url": get_settings().public_base_url}


# ---------------- writing ----------------
def save_text(org: Organization, body: BrandIn) -> None:
    b = stored(org)
    data = body.model_dump()
    data["hours"] = [h for h in data["hours"] if h["label"].strip() or h["time"].strip()]
    data["contact"] = {k: v.strip() for k, v in data["contact"].items()}
    b.update(data)
    _save(org, b)
    # older screens (QR poster, check-in page) read these two keys
    org.branding = {**org.branding, "primary_color": (b.get("accent") or "").upper() or
                    (org.branding or {}).get("primary_color") or "#0F172A"}


def _open_image(raw: bytes) -> Image.Image:
    if not raw:
        raise bad_request("The file is empty")
    if len(raw) > MAX_UPLOAD:
        raise bad_request("Images can be up to 5 MB")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            im = Image.open(io.BytesIO(raw))
            if im.format not in ("PNG", "JPEG", "WEBP", "GIF"):
                raise bad_request("Upload a PNG, JPG or WebP image")
            if im.width * im.height > MAX_PIXELS:
                raise bad_request("That image is too large. Use one under 40 megapixels.")
            im.seek(0)
            im.load()
    except (UnidentifiedImageError, Image.DecompressionBombError, Image.DecompressionBombWarning, OSError,
            SyntaxError, ValueError):
        raise bad_request("That file isn't an image we can read. Upload a PNG, JPG or WebP image.")
    return ImageOps.exif_transpose(im)


def _encode(im: Image.Image, fmt: str) -> tuple[bytes, str]:
    buf = io.BytesIO()
    if fmt == "PNG":
        im = im.convert("RGBA") if im.mode not in ("RGBA", "RGB") else im
        im.save(buf, "PNG", optimize=True)
        return buf.getvalue(), "image/png"
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        bg = Image.new("RGB", im.size, "white")
        bg.paste(im, mask=im.split()[-1])
        im = bg
    im.convert("RGB").save(buf, "JPEG", quality=85, optimize=True, progressive=True)
    return buf.getvalue(), "image/jpeg"


def _store(db: Session, org_id: int, kind: str, data: bytes, ctype: str, size: tuple[int, int]) -> BrandAsset:
    a = BrandAsset(org_id=org_id, kind=kind, content_type=ctype, data=data,
                   sha=hashlib.sha256(data).hexdigest()[:16], width=size[0], height=size[1])
    db.add(a)
    db.flush()
    return a


def _icon(logo: Image.Image, n: int) -> Image.Image:
    """Square home-screen icon: the logo inside the maskable safe zone on white."""
    canvas = Image.new("RGBA", (n, n), (255, 255, 255, 255))
    lg = logo.convert("RGBA")
    lg.thumbnail((int(n * 0.7), int(n * 0.7)), Image.LANCZOS)
    canvas.paste(lg, ((n - lg.width) // 2, (n - lg.height) // 2), lg)
    return canvas.convert("RGB")


def _drop(db: Session, org_id: int, ref: dict | None) -> None:
    if ref:
        a = db.get(BrandAsset, ref["id"])
        if a and a.org_id == org_id:
            db.delete(a)


def upload(db: Session, org: Organization, kind: str, raw: bytes) -> dict:
    """Store an uploaded image. logo/cover replace the current one, photo is added, banner is returned for a banner."""
    if kind not in SPECS:
        raise bad_request("Unknown image type")
    b = stored(org)
    if kind == "photo" and len(b.get("photos") or []) >= MAX_PHOTOS:
        raise bad_request(f"You can show up to {MAX_PHOTOS} photos. Remove one first.")
    im = _open_image(raw)
    side, fmt = SPECS[kind]
    im.thumbnail((side, side), Image.LANCZOS)
    data, ctype = _encode(im, fmt)
    a = _store(db, org.id, kind, data, ctype, im.size)
    ref = _ref(a)
    if kind in ("logo", "cover"):
        _drop(db, org.id, b.get(kind))
        b[kind] = ref
    if kind == "logo":
        for n in ICON_SIZES:
            _drop(db, org.id, b.get(f"icon{n}"))
            icon_data, icon_type = _encode(_icon(im, n), "PNG")
            b[f"icon{n}"] = _ref(_store(db, org.id, f"icon{n}", icon_data, icon_type, (n, n)))
    if kind == "photo":
        b["photos"] = [*(b.get("photos") or []), ref]
    if kind != "banner":
        _save(org, b)
    if kind == "logo":
        org.branding = {**org.branding, "logo_url": asset_url(ref)}
    return {"asset_id": a.id, "url": asset_url(ref), "kind": kind, "width": a.width, "height": a.height}


def remove(db: Session, org: Organization, kind: str, asset_id: int | None = None) -> None:
    b = stored(org)
    if kind == "photo":
        keep = [p for p in b.get("photos") or [] if p["id"] != asset_id]
        if len(keep) == len(b.get("photos") or []):
            raise bad_request("Photo not found")
        _drop(db, org.id, {"id": asset_id})
        b["photos"] = keep
    elif kind in ("logo", "cover"):
        _drop(db, org.id, b.pop(kind, None))
        if kind == "logo":
            for n in ICON_SIZES:
                _drop(db, org.id, b.pop(f"icon{n}", None))
            org.branding = {k: v for k, v in (org.branding or {}).items() if k != "logo_url"}
    else:
        raise bad_request("Unknown image type")
    _save(org, b)


def logo_png(db: Session, org: Organization, feats: set[str], max_side: int = 240) -> Image.Image | None:
    """The uploaded logo as a Pillow image (for receipts and QR posters), or None."""
    if not is_on(feats):
        return None
    ref = stored(org).get("logo")
    a = db.get(BrandAsset, ref["id"]) if ref else None
    if not a or a.org_id != org.id:
        return None
    im = Image.open(io.BytesIO(a.data))
    im.thumbnail((max_side, max_side), Image.LANCZOS)
    return im


def logo_data_uri(db: Session, org: Organization, feats: set[str]) -> str | None:
    import base64
    im = logo_png(db, org, feats, 160)
    if im is None:
        return None
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


# ---------------- custom domain ----------------
def normalize_domain(value: str) -> str:
    d = value.strip().lower().removeprefix("https://").removeprefix("http://").split("/")[0].rstrip(".")
    return d


def domain_problem(d: str) -> str | None:
    if not DOMAIN.match(d):
        return "Use a web address like app.powerfitgym.in"
    if any(d == r or d.endswith("." + r) for r in RESERVED_DOMAINS):
        return "That address belongs to Manima. Use the gym's own domain."
    app_host = normalize_domain(get_settings().public_base_url)
    if d == app_host or d.endswith("." + app_host):
        return "That is our own app address. Use the gym's own domain."
    return None


def org_for_domain(db: Session, host: str) -> Organization | None:
    host = normalize_domain(host).split(":")[0]
    org = db.scalar(select(Organization).where(Organization.custom_domain == host)) if host else None
    if not org or not is_on(enabled_features(db, org)):
        return None
    return org


def receipt_header(db: Session, org: Organization, feats: set[str]) -> str:
    """Logo above the gym name on receipts and invoices (white-label). Inline, because receipts allow data: images only."""
    uri = logo_data_uri(db, org, feats)
    return f'<img src="{uri}" alt="" style="max-height:64px;max-width:180px;display:block;margin-bottom:8px">' if uri else ""


def receipt_footer(feats: set[str]) -> str:
    return "" if is_on(feats) else f'<p class="muted">Powered by {PLATFORM}</p>'
