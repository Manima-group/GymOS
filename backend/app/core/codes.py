"""Human-readable identity codes: gym codes (POWERFIT), member IDs (POWERFIT-M00012) and staff IDs (POWERFIT-S0003).

These codes only *identify* a gym, member or staff member (login page branding, ID cards, receipts, search).
They never grant access: every request is still authorised server-side by the token, X-Org-Id and
TenantContext/require() checks.
"""
import re

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

GYM_CODE_RE = re.compile(r"^[A-Z][A-Z0-9]{3,11}$")  # 4-12 chars, starts with a letter
GYM_CODE_RULES = "Use 4 to 12 letters or digits, starting with a letter (for example POWERFIT)."

# Codes that would look official or collide with app routes/subdomains later.
RESERVED_GYM_CODES = {
    "ADMIN", "ADMINS", "MANIMA", "GYMOS", "GYMOZO", "SUPPORT", "HELP", "LOGIN", "SIGNUP", "LOGOUT", "SYSTEM", "ROOT", "STAFF",
    "MEMBER", "MEMBERS", "OWNER", "API", "APP", "WWW", "MAIL", "TEST", "DEMO", "BILLING", "STATUS", "SECURITY",
    "PLATFORM", "NULL", "NONE", "UNDEFINED",
}
# Words dropped when suggesting a code from the gym's name ("PowerFit Gym" -> POWERFIT).
_FILLER = {"THE", "GYM", "GYMS", "FITNESS", "CLUB", "CENTRE", "CENTER", "STUDIO", "HEALTH", "AND", "OF", "PVT", "LTD"}


def normalize_gym_code(code: str) -> str:
    return re.sub(r"[^A-Za-z0-9]", "", code or "").upper()


def gym_code_problem(code: str) -> str | None:
    """Why a (normalized) code can't be used, or None if its format is fine."""
    if not GYM_CODE_RE.match(code):
        return GYM_CODE_RULES
    if code in RESERVED_GYM_CODES:
        return "This code is reserved. Please choose another."
    return None


def _base_from_name(name: str) -> str:
    words = re.findall(r"[A-Za-z0-9]+", name.upper())
    kept = [w for w in words if w not in _FILLER] or words
    base = "".join(kept)
    if base[:1].isdigit():
        base = "G" + base  # must start with a letter: "24 7 Fitness" -> G247
    if len(base) < 4:
        base = (base + "GYM")[:12] if base else "GYM"
    if len(base) < 4:
        base = base.ljust(4, "X")
    base = base[:8]
    return base + "GYM" if base in RESERVED_GYM_CODES else base


def suggest_gym_code(db: Session, name: str) -> str:
    """A free code derived from the gym name: POWERFIT, then POWERFIT2, POWERFIT3, ..."""
    from app.models import Organization

    base = _base_from_name(name)
    code, i = base, 1
    while code in RESERVED_GYM_CODES or db.scalar(select(Organization.id).where(Organization.gym_code == code)):
        i += 1
        code = f"{base[:12 - len(str(i))]}{i}"
    return code


def find_org_by_code(db: Session, code: str):
    from app.models import Organization

    norm = normalize_gym_code(code)
    if not norm:
        return None
    return db.scalar(select(Organization).where(func.upper(Organization.gym_code) == norm))


def ensure_code_free(db: Session, code: str, org_id: int | None = None) -> str:
    """Validate and reserve-check a code typed by an owner or Manima admin; returns the normalized code."""
    from app.models import Organization

    norm = normalize_gym_code(code)
    problem = gym_code_problem(norm)
    if problem:
        raise HTTPException(422, {"code": "gym_code_invalid", "message": problem})
    taken = db.scalar(select(Organization.id).where(Organization.gym_code == norm))
    if taken and taken != org_id:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            {"code": "gym_code_taken", "message": f"{norm} is already used by another gym."})
    return norm


def member_display_id(gym_code: str | None, member_code: str) -> str:
    return f"{gym_code}-{member_code}" if gym_code else member_code


def staff_display_id(gym_code: str | None, staff_code: str | None) -> str | None:
    if not staff_code:
        return None
    return f"{gym_code}-{staff_code}" if gym_code else staff_code


def strip_gym_prefix(q: str, gym_code: str | None) -> str:
    """Let staff search by the full printed ID: "POWERFIT-M00012" -> "M00012"."""
    if gym_code and q.upper().startswith(gym_code.upper() + "-"):
        return q[len(gym_code) + 1:]
    return q


def next_staff_code(db: Session, org_id: int) -> str:
    from app.core.sequences import next_seq

    return f"S{next_seq(db, org_id, 'staff_seq'):04d}"
