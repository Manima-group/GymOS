"""Request dependencies: authentication, tenant context, RBAC, and feature gating (all server-side)."""
from dataclasses import dataclass, field

import jwt
from fastapi import Depends, Header, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import rls
from app.core.audit import audit
from app.core.config import get_settings
from app.core.db import get_db
from app.core.entitlements import enabled_features, org_is_operational
from app.core.errors import forbidden, not_found
from app.core.permissions import has_permission
from app.core.security import decode_token, token_is_stale
from app.models import Organization, OrgUser, StaffRole, User

bearer = HTTPBearer(auto_error=False)


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer), db: Session = Depends(get_db)
) -> User:
    if not creds:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
    try:
        payload = decode_token(creds.credentials, "access")
    except jwt.PyJWTError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired token")
    user = db.get(User, int(payload["sub"]))
    if not user or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "User inactive")
    if token_is_stale(payload, user.password_changed_at, user.token_version):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session ended. Please log in again.")
    user._token_mfa = bool(payload.get("mfa"))  # signed in with password + authenticator code
    return user


def ensure_admin_mfa(user: User) -> None:
    """Manima admin accounts open every gym: in production they must use two-step login."""
    if not get_settings().require_admin_2fa:
        return
    if not user.two_factor_enabled:
        raise HTTPException(status.HTTP_403_FORBIDDEN, {
            "code": "mfa_setup_required",
            "message": "Turn on two-step login (authenticator app) for this admin account first."})
    if not getattr(user, "_token_mfa", False):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, {
            "code": "mfa_required", "message": "Please log in again with your authenticator code."})


def require_platform_admin(user: User = Depends(get_current_user)) -> User:
    if not user.is_platform_admin:
        raise forbidden("Platform admin only")
    ensure_admin_mfa(user)
    return user


@dataclass
class TenantContext:
    db: Session
    user: User
    org: Organization
    role: StaffRole
    branch_id: int | None  # None = all branches
    features: set[str] = field(default_factory=set)
    impersonating: bool = False
    grants: list[str] = field(default_factory=list)  # per-staff extras (feature staff_permissions)
    revokes: list[str] = field(default_factory=list)

    def can(self, perm: str) -> bool:
        return has_permission(self.role, perm, self.grants, self.revokes)

    @property
    def org_id(self) -> int:
        return self.org.id

    def can_access_branch(self, branch_id: int) -> bool:
        return self.branch_id is None or self.branch_id == branch_id

    def ensure_branch(self, branch_id: int) -> None:
        if not self.can_access_branch(branch_id):
            raise forbidden("No access to this branch")

    def owned(self, model, obj_id: int, what: str | None = None):
        """Fetch a tenant-owned row, 404 if it belongs to another tenant/branch."""
        obj = self.db.get(model, obj_id)
        if not obj or obj.org_id != self.org_id:
            raise not_found(what or model.__name__)
        if model.__tablename__ == "branches":
            bid = obj.id
        else:
            bid = getattr(obj, "branch_id", None) or getattr(obj, "home_branch_id", None)
        if bid is not None and not self.can_access_branch(bid):
            raise not_found(what or model.__name__)
        return obj

    def branch_filter(self, column):
        """SQL condition limiting a branch column to the caller's scope."""
        return True if self.branch_id is None else column == self.branch_id


def get_tenant(
    request: Request,
    x_org_id: int = Header(..., alias="X-Org-Id", ge=1, le=2_147_483_647),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TenantContext:
    org = db.get(Organization, x_org_id)
    if not org:
        raise not_found("Organization")
    ou = db.scalar(
        select(OrgUser).where(OrgUser.org_id == org.id, OrgUser.user_id == user.id, OrgUser.is_active.is_(True))
    )
    if ou:
        role, branch_id, imp = ou.role, ou.branch_id, False
    elif user.is_platform_admin:  # Manima support access, owner-equivalent, audited by callers
        ensure_admin_mfa(user)
        role, branch_id, imp = StaffRole.owner, None, True
    else:
        raise forbidden("Not a member of this organization")
    if not org_is_operational(org) and not user.is_platform_admin:
        raise HTTPException(status.HTTP_402_PAYMENT_REQUIRED,
                            {"code": "org_suspended", "message": "Subscription inactive. Please renew."})
    if imp and request.method not in ("GET", "HEAD", "OPTIONS"):
        # every change Manima support makes inside a gym is written to the audit log, in its own
        # transaction so it is kept even if the change itself fails
        with Session(bind=db.get_bind()) as log_db:
            audit(log_db, "support.write", user_id=user.id, org_id=org.id, entity="request",
                  entity_id=f"{request.method} {request.url.path}")
            log_db.commit()
    features = enabled_features(db, org)
    rls.enter_tenant(db, org.id)  # second lock: from here on the database itself only shows this gym's rows
    grants, revokes = [], []
    if ou and "staff_permissions" in features:
        grants, revokes = list(ou.perm_grants or []), list(ou.perm_revokes or [])
    return TenantContext(db, user, org, role, branch_id, features, imp, grants, revokes)


def require(perm: str, feature: str | None = None):
    """Dependency factory: RBAC permission + optional plan feature."""

    def dep(ctx: TenantContext = Depends(get_tenant)) -> TenantContext:
        if feature and feature not in ctx.features:
            raise HTTPException(
                status.HTTP_402_PAYMENT_REQUIRED,
                {"code": "feature_not_in_plan", "feature": feature,
                 "message": "This feature is not available on your plan. Upgrade to unlock it."},
            )
        if not ctx.can(perm):
            raise forbidden(f"Missing permission: {perm}")
        return ctx

    return dep
