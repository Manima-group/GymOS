"""Paid custom themes (feature `custom_themes`, OFF by default, Plus and Premium plans only).

Manima switches the feature on per gym, picks which ready-made themes the gym may use (or sets three custom
colors), and decides whether the gym owner may switch between them. Stored in organizations.branding["theme"].
Gyms without the feature always get the default look.
"""
import re

from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.core.entitlements import enabled_features
from app.core.errors import bad_request
from app.models import Organization

FEATURE = "custom_themes"
THEME_PLANS = ("plus", "premium")
PRESETS = ["ember", "sapphire", "emerald", "graphite", "plum"]
MOTIONS = ["glide", "shimmer", "breathe", "rise", "aurora"]
DEFAULT_MOTION = dict(zip(PRESETS, MOTIONS))
DEFAULT = {"preset": "ember", "motion": "glide", "custom": None}
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


class CustomColors(BaseModel):
    menu: str = Field(description="sidebar background, e.g. #0f1b33")
    accent: str = Field(description="buttons, selected page and icons")
    tint: str = Field(description="soft page background")

    @field_validator("menu", "accent", "tint")
    @classmethod
    def hex_color(cls, v: str) -> str:
        if not HEX.match(v or ""):
            raise ValueError("use a color like #1d4ed8")
        return v.lower()


class ThemeAdminIn(BaseModel):
    """What Manima sets for a gym."""
    preset: str = Field("ember", description="ember | sapphire | emerald | graphite | plum | custom")
    motion: str | None = None
    custom: CustomColors | None = None
    allowed: list[str] = Field(default_factory=lambda: list(PRESETS), description="themes the owner may pick")
    owner_can_change: bool = True


class ThemeOwnerIn(BaseModel):
    preset: str
    motion: str | None = None


def plan_allows(org: Organization) -> bool:
    return org.plan.code in THEME_PLANS


def available(db: Session, org: Organization) -> bool:
    return plan_allows(org) and FEATURE in enabled_features(db, org)


def stored(org: Organization) -> dict:
    return dict((org.branding or {}).get("theme") or {})


def _check(preset: str, motion: str | None, custom: dict | None) -> None:
    if preset not in PRESETS and preset != "custom":
        raise bad_request("Unknown theme")
    if preset == "custom" and not custom:
        raise bad_request("Pick the three custom colors first")
    if motion is not None and motion not in MOTIONS:
        raise bad_request("Unknown animation style")


def effective(db: Session, org: Organization, feats: set[str] | None = None) -> dict:
    """The theme every screen of this gym should use right now."""
    feats = enabled_features(db, org) if feats is None else feats
    if "white_label" in feats:  # the gym's own brand colours win over themes (white-label, see core/brand.py)
        from app.core.brand import colors
        own = colors(org)
        if own:
            return {"preset": "custom", "motion": "glide", "custom": own}
    if not (plan_allows(org) and FEATURE in feats):
        return dict(DEFAULT)
    t = stored(org)
    preset = t.get("preset") or "ember"
    custom = t.get("custom")
    if preset == "custom" and not custom:
        preset = "ember"
    return {"preset": preset, "motion": t.get("motion") or DEFAULT_MOTION.get(preset, "glide"),
            "custom": custom if preset == "custom" else None}


def admin_view(db: Session, org: Organization) -> dict:
    t = stored(org)
    return {"available": available(db, org), "plan_ok": plan_allows(org),
            "feature_on": FEATURE in enabled_features(db, org),
            "preset": t.get("preset") or "ember", "motion": t.get("motion"), "custom": t.get("custom"),
            "allowed": t.get("allowed") or list(PRESETS), "owner_can_change": t.get("owner_can_change", True),
            "effective": effective(db, org)}


def _save(org: Organization, theme: dict) -> None:
    org.branding = {**(org.branding or {}), "theme": theme}  # reassign so SQLAlchemy sees the change


def set_by_admin(db: Session, org: Organization, body: ThemeAdminIn) -> None:
    if not plan_allows(org):
        raise bad_request("Custom themes are only for Plus and Premium gyms. Change the gym's plan first.")
    custom = body.custom.model_dump() if body.custom else stored(org).get("custom")
    _check(body.preset, body.motion, custom)
    allowed = [a for a in dict.fromkeys(body.allowed) if a in PRESETS or (a == "custom" and custom)]
    if body.preset not in allowed:
        allowed.append(body.preset)
    _save(org, {"preset": body.preset, "motion": body.motion, "custom": custom, "allowed": allowed,
                "owner_can_change": body.owner_can_change})


def set_by_owner(db: Session, org: Organization, body: ThemeOwnerIn) -> None:
    if not available(db, org):
        raise bad_request("Custom themes are not switched on for your gym. Ask Manima to unlock them.")
    t = stored(org)
    if not t.get("owner_can_change", True):
        raise bad_request("Manima has fixed the theme for your gym")
    allowed = t.get("allowed") or list(PRESETS)
    if body.preset not in allowed:
        raise bad_request("That theme isn't available for your gym")
    _check(body.preset, body.motion, t.get("custom"))
    _save(org, {**t, "preset": body.preset, "motion": body.motion})


def owner_view(db: Session, org: Organization) -> dict:
    t = stored(org)
    return {"available": available(db, org), "plan_ok": plan_allows(org),
            "allowed": t.get("allowed") or list(PRESETS), "owner_can_change": t.get("owner_can_change", True),
            "custom": t.get("custom"), "theme": effective(db, org)}
