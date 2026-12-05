"""Manima Super Admin: tenants, plans, feature toggles, SaaS billing, MRR."""
from datetime import date, timedelta
from decimal import Decimal

from dateutil.relativedelta import relativedelta
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.codes import ensure_code_free
from app.core.audit import audit
from app.core.db import get_db, utcnow
from app.core.deps import require_platform_admin
from app.core import brand, themes
from app.core import message_safety as safety
from app.core.entitlements import effective_limits, enabled_features, usage
from app.core.errors import bad_request, not_found
from app.models import (
    AuditLog, Branch, Feature, GymBanner, Member, MessageBlock, Organization, OrgFeatureOverride, OrgStatus, OrgUser, Plan, PlanFeature,
    SaasInvoice, StaffRole, User,
)
from app.modules.onboarding import SignupIn, create_organization

router = APIRouter(prefix="/platform", tags=["platform"], dependencies=[Depends(require_platform_admin)])


def _monthly_value(org: Organization) -> Decimal:
    p = org.plan
    return (p.price_yearly / 12) if org.billing_cycle == "yearly" else p.price_monthly


def _owner(db: Session, org_id: int) -> dict | None:
    ou = db.scalar(select(OrgUser).where(OrgUser.org_id == org_id, OrgUser.role == StaffRole.owner)
                   .order_by(OrgUser.id).limit(1))
    if not ou:
        return None
    u = ou.user
    return {"id": u.id, "name": u.full_name, "email": u.email, "phone": u.phone, "last_login_at": u.last_login_at}


def _attention(org: Organization, use: dict, limits: dict) -> list[dict]:
    """Plain-language reasons a gym needs Manima's attention, most urgent first."""
    today = date.today()
    out: list[dict] = []
    if org.status == OrgStatus.suspended:
        out.append({"level": "danger", "code": "suspended", "text": "Suspended: the gym cannot use Gymozo"})
    if org.status == OrgStatus.past_due:
        out.append({"level": "danger", "code": "past_due", "text": "Payment overdue: in grace period, collect payment"})
    if org.status == OrgStatus.trial and org.trial_ends_at:
        days = (org.trial_ends_at - today).days
        if days < 0:
            out.append({"level": "danger", "code": "trial_over", "text": "Free trial has ended without payment"})
        elif days <= 7:
            out.append({"level": "warn", "code": "trial_ending",
                        "text": f"Free trial ends in {days} day{'s' if days != 1 else ''}: convert to paid"})
    if org.status == OrgStatus.active and org.subscription_ends_at:
        days = (org.subscription_ends_at - today).days
        if days <= 7:
            out.append({"level": "warn", "code": "renewal_due",
                        "text": "Subscription has lapsed" if days < 0 else f"Renewal due in {days} day{'s' if days != 1 else ''}"})
    for key, label in (("max_members", "members"), ("max_branches", "branches"), ("max_staff", "staff")):
        lim = limits.get(key, -1)
        if key == "max_branches" and (lim is None or lim <= 1):
            continue  # a single-gym account at 1 of 1 branches is normal, not an upsell signal
        if lim and lim > 0 and use.get(key, 0) >= lim * 0.9:
            out.append({"level": "info", "code": f"limit_{label}",
                        "text": f"Using {use.get(key, 0)} of {lim} {label}: suggest an upgrade"})
    if hasattr(org, "went_live_at") and org.went_live_at is None and org.status in (OrgStatus.trial, OrgStatus.active) \
            and org.created_at and (date.today() - org.created_at.date()).days >= 3:
        out.append({"level": "info", "code": "not_live",
                    "text": "Hasn't finished setup or started the gym yet: offer help"})
    if limits.get("monthly_message_credits", 0) > 0 and org.message_credits < 50:
        out.append({"level": "info", "code": "low_credits", "text": f"Only {org.message_credits} message credits left"})
    return out


def _org_summary(db: Session, org: Organization) -> dict:
    use, limits = usage(db, org.id), effective_limits(org)
    out = {
        "id": org.id, "name": org.name, "slug": org.slug, "gym_code": org.gym_code, "type": org.type.value, "status": org.status.value,
        "plan": org.plan.code, "plan_name": org.plan.name, "billing_cycle": org.billing_cycle,
        "monthly_value": round(_monthly_value(org), 2), "trial_ends_at": org.trial_ends_at,
        "subscription_ends_at": org.subscription_ends_at, "email": org.email, "phone": org.phone,
        "message_credits": org.message_credits, "usage": use, "limits": limits,
        "limit_overrides": org.limit_overrides or {}, "owner": _owner(db, org.id),
        "attention": _attention(org, use, limits), "created_at": org.created_at,
    }
    # Setup wizard state, only once the gym-app setup migration adds these columns.
    for k in ("went_live_at", "setup_state"):
        if hasattr(Organization, k):
            out[k] = getattr(org, k)
    return out


@router.get("/dashboard")
def dashboard(db: Session = Depends(get_db)):
    orgs = list(db.scalars(select(Organization)))
    paying = [o for o in orgs if o.status in (OrgStatus.active, OrgStatus.past_due)]
    month_start = date.today().replace(day=1)
    collected = db.scalar(select(func.coalesce(func.sum(SaasInvoice.amount), 0)).where(
        SaasInvoice.status == "paid", SaasInvoice.paid_at >= month_start)) or 0
    soon = date.today() + timedelta(days=7)
    return {
        "tenants_total": len(orgs),
        "by_status": {s.value: sum(o.status == s for o in orgs) for s in OrgStatus},
        "by_plan": {code: sum(o.plan.code == code for o in orgs) for code in {o.plan.code for o in orgs}},
        "mrr": round(sum((_monthly_value(o) for o in paying), Decimal(0)), 2),
        "arr": round(sum((_monthly_value(o) for o in paying), Decimal(0)) * 12, 2),
        "collected_this_month": collected,
        "trials_ending_7d": [{"id": o.id, "name": o.name, "trial_ends_at": o.trial_ends_at} for o in orgs
                             if o.status == OrgStatus.trial and o.trial_ends_at and o.trial_ends_at <= soon],
        "renewals_due_7d": [{"id": o.id, "name": o.name, "subscription_ends_at": o.subscription_ends_at}
                            for o in paying if o.subscription_ends_at and o.subscription_ends_at <= soon],
        "members_total": db.scalar(select(func.count()).select_from(Member)) or 0,
        "needs_attention": _needs_attention(db, orgs),
        "recent_signups": [{"id": o.id, "name": o.name, "status": o.status.value, "plan": o.plan.name,
                            "created_at": o.created_at}
                           for o in sorted(orgs, key=lambda o: o.created_at, reverse=True)[:5]],
    }


_LEVEL_RANK = {"danger": 0, "warn": 1, "info": 2}


def _needs_attention(db: Session, orgs: list[Organization]) -> list[dict]:
    rows = []
    for o in orgs:
        if o.status == OrgStatus.cancelled:
            continue
        items = _attention(o, usage(db, o.id), effective_limits(o))
        if items:
            rows.append({"id": o.id, "name": o.name, "status": o.status.value, "plan": o.plan.name, "items": items})
    rows.sort(key=lambda r: min(_LEVEL_RANK[i["level"]] for i in r["items"]))
    return rows[:20]


# ---------------- Tenants ----------------
class TenantCreateIn(SignupIn):
    activate: bool = False  # True = skip trial (paid upfront)


class TenantPatchIn(BaseModel):
    plan_code: str | None = None
    status: OrgStatus | None = None
    billing_cycle: str | None = Field(default=None, pattern="^(monthly|yearly)$")
    subscription_ends_at: date | None = None
    trial_ends_at: date | None = None
    limit_overrides: dict[str, int] | None = None
    name: str | None = None
    gym_code: str | None = Field(default=None, max_length=20)


class FeatureToggleIn(BaseModel):
    enabled: bool
    note: str = ""


class SaasPaymentIn(BaseModel):
    periods: int = Field(1, ge=1, le=36, description="months or years depending on billing_cycle")
    amount: Decimal | None = None  # default = plan price * periods
    method: str = "manual"
    reference: str | None = None


class CreditsIn(BaseModel):
    credits: int = Field(gt=0)
    amount: Decimal = Field(ge=0)
    reference: str | None = None


def _org(db: Session, org_id: int) -> Organization:
    org = db.get(Organization, org_id)
    if not org:
        raise not_found("Organization")
    return org


@router.get("/tenants")
def list_tenants(q: str | None = None, status: OrgStatus | None = None, plan: str | None = None, page: int = Query(1, ge=1),
                 size: int = Query(25, ge=1, le=100), db: Session = Depends(get_db)):
    stmt = select(Organization)
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(or_(func.lower(Organization.name).like(like), Organization.phone.like(like),
                              func.lower(Organization.gym_code).like(like),
                              func.lower(Organization.email).like(like)))
    if plan:
        stmt = stmt.join(Plan, Organization.plan_id == Plan.id).where(Plan.code == plan)
    counts = {s.value: 0 for s in OrgStatus}
    for st, n in db.execute(select(Organization.status, func.count()).group_by(Organization.status)):
        counts[st.value] = n
    if status:
        stmt = stmt.where(Organization.status == status)
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.scalars(stmt.order_by(Organization.id.desc()).offset((page - 1) * size).limit(size))
    return {"total": total, "counts": counts, "items": [_org_summary(db, o) for o in rows]}


@router.post("/tenants", status_code=201)
def create_tenant(body: TenantCreateIn, admin: User = Depends(require_platform_admin), db: Session = Depends(get_db)):
    org, owner = create_organization(db, body, status_=OrgStatus.active if body.activate else OrgStatus.trial)
    if body.activate:
        org.subscription_ends_at = date.today() + relativedelta(months=1)
    audit(db, "tenant.create", user_id=admin.id, org_id=org.id, entity="organization", entity_id=org.id)
    db.commit()
    return _org_summary(db, org)


def _setup(db: Session, org: Organization) -> dict | None:
    """Setup-wizard progress for this gym, when the setup wizard module is present."""
    try:
        from app.core.setup import setup_summary  # added by the gym-app setup wizard work
    except ImportError:
        return None
    return setup_summary(db, org, enabled_features(db, org))


@router.get("/tenants/{org_id}")
def tenant_detail(org_id: int, db: Session = Depends(get_db)):
    org = _org(db, org_id)
    invoices = db.scalars(select(SaasInvoice).where(SaasInvoice.org_id == org.id).order_by(SaasInvoice.id.desc()))
    return {
        **_org_summary(db, org),
        "features_enabled": sorted(enabled_features(db, org)),
        "plan_features": sorted(f.feature_key for f in org.plan.features),
        "overrides": [{"feature": o.feature_key, "enabled": o.enabled, "note": o.note} for o in org.feature_overrides],
        "branches": [{"id": b.id, "name": b.name, "area": b.area, "code": b.code, "is_active": b.is_active,
                      "members": db.scalar(select(func.count()).select_from(Member)
                                          .where(Member.home_branch_id == b.id)) or 0}
                     for b in db.scalars(select(Branch).where(Branch.org_id == org.id).order_by(Branch.id))],
        "staff": [{"name": ou.user.full_name, "role": ou.role.value, "is_active": ou.is_active,
                   "last_login_at": ou.user.last_login_at}
                  for ou in db.scalars(select(OrgUser).where(OrgUser.org_id == org.id).order_by(OrgUser.id))],
        "setup": _setup(db, org),
        "theme": themes.admin_view(db, org),
        "white_label": _white_label_view(db, org),
        "messaging": _messaging_view(db, org),
        "invoices": [{"id": i.id, "kind": i.kind, "amount": i.amount, "period_start": i.period_start,
                      "period_end": i.period_end, "credits": i.credits, "status": i.status, "paid_at": i.paid_at}
                     for i in invoices],
    }


@router.patch("/tenants/{org_id}")
def update_tenant(org_id: int, body: TenantPatchIn, admin: User = Depends(require_platform_admin),
                  db: Session = Depends(get_db)):
    org = _org(db, org_id)
    changes = body.model_dump(exclude_unset=True)
    if "plan_code" in changes:
        plan = db.scalar(select(Plan).where(Plan.code == body.plan_code))
        if not plan:
            raise bad_request("Unknown plan")
        org.plan_id = plan.id
        db.flush()
        db.refresh(org)
    if changes.get("gym_code"):
        changes["gym_code"] = ensure_code_free(db, changes["gym_code"], org.id)
    for k in ("status", "billing_cycle", "subscription_ends_at", "trial_ends_at", "limit_overrides", "name", "gym_code"):
        if k in changes:
            setattr(org, k, changes[k])
    audit(db, "tenant.update", user_id=admin.id, org_id=org.id, entity="organization", entity_id=org.id,
          changes={k: str(v) for k, v in changes.items()})
    db.commit()
    return _org_summary(db, org)


@router.put("/tenants/{org_id}/features/{key}")
def toggle_feature(org_id: int, key: str, body: FeatureToggleIn, admin: User = Depends(require_platform_admin),
                   db: Session = Depends(get_db)):
    org = _org(db, org_id)
    if not db.get(Feature, key):
        raise not_found("Feature")
    ov = db.get(OrgFeatureOverride, (org.id, key))
    if ov:
        ov.enabled, ov.note = body.enabled, body.note
    else:
        db.add(OrgFeatureOverride(org_id=org.id, feature_key=key, enabled=body.enabled, note=body.note))
    audit(db, "tenant.feature_override", user_id=admin.id, org_id=org.id, entity="feature", entity_id=key,
          enabled=body.enabled)
    db.commit()
    if key == brand.FEATURE:  # the gym's own domain starts or stops working at once
        from app.core.cors import clear_cache
        clear_cache()
    db.refresh(org)
    return {"features_enabled": sorted(enabled_features(db, org))}


def _white_label_view(db: Session, org: Organization) -> dict:
    feats = enabled_features(db, org)
    b = brand.stored(org)
    return {"feature_on": brand.is_on(feats), "in_plan": any(f.feature_key == brand.FEATURE for f in org.plan.features),
            "custom_domain": org.custom_domain, "profile": brand.profile(db, org, feats),
            "has_logo": bool(b.get("logo")), "has_cover": bool(b.get("cover")), "photos": len(b.get("photos") or []),
            "banners": db.scalar(select(func.count()).select_from(GymBanner).where(GymBanner.org_id == org.id)) or 0}


class WhiteLabelAdminIn(BaseModel):
    custom_domain: str | None = Field(None, max_length=253, description="e.g. app.powerfitgym.in; blank removes it")


@router.put("/tenants/{org_id}/white-label")
def set_white_label(org_id: int, body: WhiteLabelAdminIn, admin: User = Depends(require_platform_admin),
                    db: Session = Depends(get_db)):
    """Manima sets the gym's own web address (custom domain). The feature itself is switched on in Features."""
    org = _org(db, org_id)
    domain = brand.normalize_domain(body.custom_domain or "") or None
    if domain:
        problem = brand.domain_problem(domain)
        if problem:
            raise bad_request(problem)
        if db.scalar(select(Organization.id).where(Organization.custom_domain == domain, Organization.id != org.id)):
            raise bad_request("Another gym already uses this address")
    old = org.custom_domain
    org.custom_domain = domain
    audit(db, "tenant.custom_domain", user_id=admin.id, org_id=org.id, entity="organization", entity_id=org.id,
          old=old, new=domain)
    db.commit()
    from app.core.cors import clear_cache
    clear_cache()
    return _white_label_view(db, org)


@router.put("/tenants/{org_id}/theme")
def set_tenant_theme(org_id: int, body: themes.ThemeAdminIn, admin: User = Depends(require_platform_admin),
                     db: Session = Depends(get_db)):
    """Pick the gym's theme (ready-made or three custom colors) and what the owner may change."""
    org = _org(db, org_id)
    themes.set_by_admin(db, org, body)
    audit(db, "tenant.theme", user_id=admin.id, org_id=org.id, entity="organization", entity_id=org.id,
          preset=body.preset, motion=body.motion, allowed=",".join(body.allowed))
    db.commit()
    return themes.admin_view(db, org)


@router.delete("/tenants/{org_id}/features/{key}")
def reset_feature(org_id: int, key: str, admin: User = Depends(require_platform_admin), db: Session = Depends(get_db)):
    org = _org(db, org_id)
    ov = db.get(OrgFeatureOverride, (org.id, key))
    if ov:
        db.delete(ov)
        audit(db, "tenant.feature_reset", user_id=admin.id, org_id=org.id, entity="feature", entity_id=key)
        db.commit()
        db.refresh(org)
    return {"features_enabled": sorted(enabled_features(db, org))}


@router.post("/tenants/{org_id}/payments", status_code=201)
def record_saas_payment(org_id: int, body: SaasPaymentIn, admin: User = Depends(require_platform_admin),
                        db: Session = Depends(get_db)):
    """Gym paid Manima: extend subscription, reactivate, top up monthly credits."""
    org = _org(db, org_id)
    yearly = org.billing_cycle == "yearly"
    unit = org.plan.price_yearly if yearly else org.plan.price_monthly
    start = max(org.subscription_ends_at or date.today(), date.today())
    end = start + (relativedelta(years=body.periods) if yearly else relativedelta(months=body.periods))
    inv = SaasInvoice(org_id=org.id, plan_id=org.plan_id, amount=body.amount if body.amount is not None else unit * body.periods,
                      period_start=start, period_end=end, status="paid", method=body.method,
                      reference=body.reference, paid_at=utcnow())
    db.add(inv)
    org.subscription_ends_at, org.status = end, OrgStatus.active
    months = body.periods * (12 if yearly else 1)
    org.message_credits += org.plan.limits.get("monthly_message_credits", 0) * months
    audit(db, "saas.payment", user_id=admin.id, org_id=org.id, entity="saas_invoice", amount=str(inv.amount))
    db.commit()
    return {"invoice_id": inv.id, "subscription_ends_at": end, "status": org.status.value,
            "message_credits": org.message_credits}


@router.post("/tenants/{org_id}/credits", status_code=201)
def add_credits(org_id: int, body: CreditsIn, admin: User = Depends(require_platform_admin),
                db: Session = Depends(get_db)):
    org = _org(db, org_id)
    org.message_credits += body.credits
    db.add(SaasInvoice(org_id=org.id, plan_id=org.plan_id, kind="credits", amount=body.amount,
                       credits=body.credits, status="paid", reference=body.reference, paid_at=utcnow()))
    audit(db, "saas.credits", user_id=admin.id, org_id=org.id, credits=body.credits)
    db.commit()
    return {"message_credits": org.message_credits}


class SupportIn(BaseModel):
    reason: str = Field("", max_length=200)


@router.post("/tenants/{org_id}/support-session", status_code=201)
def open_support_session(org_id: int, body: SupportIn, admin: User = Depends(require_platform_admin),
                         db: Session = Depends(get_db)):
    """Record that a Manima admin is entering a gym's app as support, before the UI switches into it."""
    org = _org(db, org_id)
    audit(db, "support.open", user_id=admin.id, org_id=org.id, entity="organization", entity_id=org.id,
          reason=body.reason)
    db.commit()
    return {"org_id": org.id}


# ---------------- Plans & features ----------------
class PlanIn(BaseModel):
    code: str = Field(pattern="^[a-z0-9_]{2,32}$")
    name: str
    price_monthly: Decimal = Field(ge=0)
    price_yearly: Decimal = Field(ge=0)
    limits: dict[str, int] = {}
    features: list[str] = []
    sort_order: int = 0
    is_active: bool = True


class PlanPatchIn(BaseModel):
    name: str | None = None
    price_monthly: Decimal | None = None
    price_yearly: Decimal | None = None
    limits: dict[str, int] | None = None
    features: list[str] | None = None
    sort_order: int | None = None
    is_active: bool | None = None


def _plan_out(p: Plan) -> dict:
    return {"id": p.id, "code": p.code, "name": p.name, "price_monthly": p.price_monthly,
            "price_yearly": p.price_yearly, "limits": p.limits, "is_active": p.is_active,
            "sort_order": p.sort_order, "features": sorted(f.feature_key for f in p.features)}


def _set_plan_features(db: Session, plan: Plan, keys: list[str]) -> None:
    valid = set(db.scalars(select(Feature.key)))
    unknown = set(keys) - valid
    if unknown:
        raise bad_request(f"Unknown features: {sorted(unknown)}")
    plan.features = [PlanFeature(feature_key=k) for k in sorted(set(keys))]


@router.get("/plans")
def list_plans(db: Session = Depends(get_db)):
    return [_plan_out(p) for p in db.scalars(select(Plan).order_by(Plan.sort_order))]


@router.post("/plans", status_code=201)
def create_plan(body: PlanIn, db: Session = Depends(get_db)):
    if db.scalar(select(Plan.id).where(Plan.code == body.code)):
        raise bad_request("Plan code exists")
    plan = Plan(**body.model_dump(exclude={"features"}))
    db.add(plan)
    _set_plan_features(db, plan, body.features)
    db.commit()
    return _plan_out(plan)


@router.patch("/plans/{plan_id}")
def update_plan(plan_id: int, body: PlanPatchIn, db: Session = Depends(get_db)):
    plan = db.get(Plan, plan_id)
    if not plan:
        raise not_found("Plan")
    data = body.model_dump(exclude_unset=True)
    if "features" in data:
        _set_plan_features(db, plan, data.pop("features"))
    for k, v in data.items():
        setattr(plan, k, v)
    db.commit()
    return _plan_out(plan)


@router.get("/features")
def list_features(db: Session = Depends(get_db)):
    return [{"key": f.key, "name": f.name, "category": f.category, "description": f.description or "",
             "is_globally_enabled": f.is_globally_enabled}
            for f in db.scalars(select(Feature).order_by(Feature.category, Feature.key))]


@router.patch("/features/{key}")
def kill_switch(key: str, body: FeatureToggleIn, admin: User = Depends(require_platform_admin),
                db: Session = Depends(get_db)):
    f = db.get(Feature, key)
    if not f:
        raise not_found("Feature")
    f.is_globally_enabled = body.enabled
    audit(db, "feature.global_toggle", user_id=admin.id, entity="feature", entity_id=key, enabled=body.enabled)
    db.commit()
    return {"key": key, "is_globally_enabled": f.is_globally_enabled}


@router.get("/audit")
def audit_log(org_id: int | None = None, limit: int = Query(100, ge=1, le=500), db: Session = Depends(get_db)):
    stmt = (select(AuditLog, User.full_name, Organization.name)
            .outerjoin(User, AuditLog.user_id == User.id)
            .outerjoin(Organization, AuditLog.org_id == Organization.id)
            .order_by(AuditLog.id.desc()).limit(limit))
    if org_id:
        stmt = stmt.where(AuditLog.org_id == org_id)
    return [{"id": a.id, "org_id": a.org_id, "org_name": org_name, "user_id": a.user_id, "user_name": user_name,
             "action": a.action, "entity": a.entity, "entity_id": a.entity_id, "data": a.data, "at": a.created_at}
            for a, user_name, org_name in db.execute(stmt)]


# ======================= shared WhatsApp number safety =======================
def _messaging_view(db: Session, org: Organization) -> dict:
    m = org.messaging or {}
    st = safety.status(db, org)
    return {"off": safety.org_off(org), "off_reason": m.get("off_reason", ""), "off_at": m.get("off_at"),
            "rules_accepted": st["rules_accepted"], "rules_accepted_at": m.get("rules_accepted_at"),
            "established": st["established"], "higher_limits_from": st["higher_limits_from"],
            "bulk_per_day": st["bulk_per_day"], "messages_per_day": st["messages_per_day"],
            "used_today": st["used_today"],
            "blocked": [_block_out(b, org.name) for b in db.scalars(
                select(MessageBlock).where(MessageBlock.org_id == org.id).order_by(MessageBlock.id.desc()).limit(20))]}


def _block_out(b: MessageBlock, gym: str) -> dict:
    return {"id": b.id, "org_id": b.org_id, "gym": gym, "channel": b.channel, "source": b.source, "text": b.text,
            "reason": b.reason, "at": b.created_at}


@router.get("/messaging")
def messaging_overview(db: Session = Depends(get_db)):
    lim = safety.limits(db)
    week = utcnow() - timedelta(days=7)
    blocks = db.execute(select(MessageBlock, Organization.name).join(Organization, Organization.id == MessageBlock.org_id)
                        .order_by(MessageBlock.id.desc()).limit(100)).all()
    off = [{"org_id": o.id, "name": o.name, "off": safety.org_off(o), "reason": (o.messaging or {}).get("off_reason", ""),
            "at": (o.messaging or {}).get("off_at")}
           for o in db.scalars(select(Organization).order_by(Organization.name)) if safety.org_off(o)]
    return {"limits": lim, "defaults": safety.DEFAULTS, "quality": safety.quality(db), "paused": safety.paused(db, lim),
            "rules": safety.MESSAGE_RULES, "gyms_off": off,
            "blocked_last_7_days": db.scalar(select(func.count()).select_from(MessageBlock)
                                             .where(MessageBlock.created_at >= week)) or 0,
            "blocked": [_block_out(b, name) for b, name in blocks]}


class MessagingLimitsIn(BaseModel):
    new_gym_days: int | None = Field(None, ge=0, le=90)
    new_bulk_per_day: int | None = Field(None, ge=0, le=20)
    new_messages_per_day: int | None = Field(None, ge=0, le=10000)
    bulk_per_day: int | None = Field(None, ge=0, le=20)
    messages_per_day: int | None = Field(None, ge=0, le=100000)
    blocked_tries_per_day: int | None = Field(None, ge=1, le=50)
    recent_ended_days: int | None = Field(None, ge=0, le=365)
    number_share_percent: int | None = Field(None, ge=0, le=100)
    auto_pause: bool | None = None
    manual_pause: bool | None = None


@router.put("/messaging")
def set_messaging_limits(body: MessagingLimitsIn, admin: User = Depends(require_platform_admin),
                         db: Session = Depends(get_db)):
    changes = body.model_dump(exclude_none=True)
    safety.set_value(db, "messaging", {**safety.get_value(db, "messaging"), **changes})
    audit(db, "messaging.limits", user_id=admin.id, changes={k: str(v) for k, v in changes.items()})
    db.commit()
    return messaging_overview(db)


@router.post("/messaging/check-quality")
def check_quality_now(db: Session = Depends(get_db)):
    q = safety.check_whatsapp_quality(db)
    if q is None:
        raise bad_request("WhatsApp isn't connected yet (WHATSAPP_PROVIDER=meta, WHATSAPP_TOKEN and "
                          "WHATSAPP_PHONE_NUMBER_ID), so there's no number to check.")
    db.commit()
    return messaging_overview(db)


class TenantMessagingIn(BaseModel):
    off: str | None = Field(None, pattern="^(free_text|all)$")
    reason: str = Field("", max_length=300)


@router.put("/tenants/{org_id}/messaging")
def set_tenant_messaging(org_id: int, body: TenantMessagingIn, admin: User = Depends(require_platform_admin),
                         db: Session = Depends(get_db)):
    """One-click switch: 'free_text' stops the gym's own wording, 'all' every WhatsApp/SMS, None turns them on."""
    org = _org(db, org_id)
    m = dict(org.messaging or {})
    m.update({"off": body.off, "off_reason": body.reason.strip() if body.off else "",
              "off_at": utcnow().isoformat() if body.off else None})
    org.messaging = m
    audit(db, "tenant.messaging", user_id=admin.id, org_id=org.id, entity="organization", entity_id=org.id,
          off=body.off or "on", reason=body.reason)
    db.commit()
    return _messaging_view(db, org)
