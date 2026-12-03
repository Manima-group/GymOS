"""Setup wizard API: progress, step confirmations and "Start your gym"."""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm.attributes import flag_modified

from app.core.audit import audit
from app.core.deps import TenantContext, get_tenant, require
from app.core.errors import not_found
from app.core.setup import CONFIRMABLE, setup_summary

router = APIRouter(prefix="/setup", tags=["setup wizard"])


@router.get("")
def get_setup(ctx: TenantContext = Depends(get_tenant)):
    return setup_summary(ctx.db, ctx.org, ctx.features)


@router.post("/steps/{key}/complete")
def complete_step(key: str, done: bool = True, ctx: TenantContext = Depends(require("settings.write"))):
    if key not in CONFIRMABLE:
        raise not_found("Setup step")
    state = dict(ctx.org.setup_state or {})
    state[key] = done
    ctx.org.setup_state = state
    flag_modified(ctx.org, "setup_state")
    ctx.db.commit()
    return setup_summary(ctx.db, ctx.org, ctx.features)


@router.post("/go-live")
def go_live(ctx: TenantContext = Depends(require("settings.write"))):
    summary = setup_summary(ctx.db, ctx.org, ctx.features)
    if summary["live"]:
        return summary
    if not summary["can_go_live"]:
        raise HTTPException(status.HTTP_409_CONFLICT, {
            "code": "setup_incomplete", "missing": summary["missing"],
            "message": "Finish these steps first: " + ", ".join(summary["missing"]),
        })
    ctx.org.went_live_at = datetime.now(timezone.utc)
    audit(ctx.db, "org.go_live", user_id=ctx.user.id, org_id=ctx.org_id, entity="organization", entity_id=ctx.org_id)
    ctx.db.commit()
    return setup_summary(ctx.db, ctx.org, ctx.features)
