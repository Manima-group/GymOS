"""Setup wizard rules: which steps a gym must finish before it can go live.

The gym stays in "setup mode" until the owner presses "Start your gym". Until then the
server refuses to add members, sell memberships or take check-ins (see ensure_live()).
"""
from dataclasses import asdict, dataclass

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Branch, MembershipPlan, Organization, OrgUser

# Steps the owner confirms by pressing a button in the wizard (stored in organizations.setup_state).
CONFIRMABLE = {"profile", "receipts", "qr_poster", "staff"}


@dataclass
class Step:
    key: str
    title: str
    description: str
    required: bool
    done: bool
    href: str


def setup_steps(db: Session, org: Organization, features: set[str]) -> list[Step]:
    st = org.setup_state or {}
    branches = list(db.scalars(select(Branch).where(Branch.org_id == org.id, Branch.is_active.is_(True))))
    plans = db.scalar(select(func.count()).select_from(MembershipPlan).where(
        MembershipPlan.org_id == org.id, MembershipPlan.is_active.is_(True))) or 0
    staff = db.scalar(select(func.count()).select_from(OrgUser).where(
        OrgUser.org_id == org.id, OrgUser.is_active.is_(True))) or 0
    steps = [
        Step("profile", "Gym details", "Your gym name, phone and email. Shown on receipts and the QR poster.",
             True, bool(st.get("profile") and org.name and org.phone and org.email), "/app/setup?step=profile"),
        Step("branch", "Location", "Your gym's area and full address so members can find you.",
             True, any(b.area and (b.address or "").strip() for b in branches), "/app/setup?step=branch"),
        Step("plans", "Membership plans", "Add at least one plan with a price, for example Monthly for ₹1,500.",
             True, plans > 0 or "memberships" not in features, "/app/setup?step=plans"),
        Step("receipts", "Payments & receipts", "Tell us if you charge GST so receipts are correct.",
             True, bool(st.get("receipts")), "/app/setup?step=receipts"),
        Step("staff", "Your team", "Add front desk or trainers. You can skip this and do it later.",
             False, staff > 1 or bool(st.get("staff")), "/app/setup?step=staff"),
        Step("qr_poster", "Check-in QR poster", "Download and print the poster for your reception wall.",
             True, bool(st.get("qr_poster")) or "attendance_qr" not in features, "/app/setup?step=qr_poster"),
    ]
    return steps


def setup_summary(db: Session, org: Organization, features: set[str]) -> dict:
    steps = setup_steps(db, org, features)
    req = [s for s in steps if s.required]
    return {
        "live": org.went_live_at is not None,
        "went_live_at": org.went_live_at,
        "steps": [asdict(s) for s in steps],
        "done": sum(s.done for s in steps),
        "total": len(steps),
        "required_done": sum(s.done for s in req),
        "required_total": len(req),
        "can_go_live": all(s.done for s in req),
        "missing": [s.title for s in req if not s.done],
    }


def ensure_live(org: Organization) -> None:
    """Block day-to-day gym operations until setup is finished and the gym has been started."""
    if org.went_live_at is None:
        raise HTTPException(status.HTTP_409_CONFLICT, {
            "code": "setup_incomplete",
            "message": "Finish setting up your gym and press “Start your gym” first.",
        })
