"""Owner insights API (feature owner_insights): today's to-do, drop-off alerts, money forecast, weekly report."""
from datetime import date

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.core import insights
from app.core.deps import TenantContext, require
from app.models import Branch, TodoDone
from app.modules.desk_tools import wa_link

router = APIRouter(tags=["owner insights"])
KINDS = "^(renew|lapsed|dues|dropoff|lead|birthday|request)$"


def _branch(ctx: TenantContext, branch_id: int | None) -> int | None:
    if branch_id:
        ctx.owned(Branch, branch_id)
        return branch_id
    return ctx.branch_id


@router.get("/insights/today")
def today_list(branch_id: int | None = None, ctx: TenantContext = Depends(require("members.read", "owner_insights"))):
    """Who to contact today, most urgent first, each with a ready WhatsApp message."""
    today = insights.local_today()
    items = insights.todo(ctx.db, ctx.org, today, ctx.features, _branch(ctx, branch_id))
    for x in items:
        x["whatsapp_url"] = wa_link(x["phone"], x["message"]) if x["phone"] else None
    done_count = ctx.db.scalar(select(func.count()).select_from(TodoDone).where(
        TodoDone.org_id == ctx.org_id, TodoDone.day == today)) or 0
    by_kind: dict[str, int] = {}
    for x in items:
        by_kind[x["kind"]] = by_kind.get(x["kind"], 0) + 1
    value = sum(float(x["value"] or 0) for x in items)
    return {"date": today, "count": len(items), "done_today": done_count, "by_kind": by_kind,
            "value_at_stake": round(value), "items": items}


class DoneIn(BaseModel):
    kind: str = Field(pattern=KINDS)
    ref_id: int = Field(ge=1)


@router.post("/insights/today/done")
def mark_done(body: DoneIn, ctx: TenantContext = Depends(require("members.read", "owner_insights"))):
    today = insights.local_today()
    exists = ctx.db.scalar(select(TodoDone.id).where(TodoDone.org_id == ctx.org_id, TodoDone.day == today,
                                                     TodoDone.kind == body.kind, TodoDone.ref_id == body.ref_id))
    if not exists:
        ctx.db.add(TodoDone(org_id=ctx.org_id, day=today, kind=body.kind, ref_id=body.ref_id, user_id=ctx.user.id))
        ctx.db.commit()
    return {"ok": True}


@router.delete("/insights/today/done")
def undo_done(kind: str = Query(pattern=KINDS), ref_id: int = Query(ge=1),
              ctx: TenantContext = Depends(require("members.read", "owner_insights"))):
    row = ctx.db.scalar(select(TodoDone).where(TodoDone.org_id == ctx.org_id, TodoDone.day == insights.local_today(),
                                               TodoDone.kind == kind, TodoDone.ref_id == ref_id))
    if row:
        ctx.db.delete(row)
        ctx.db.commit()
    return {"ok": True}


@router.get("/insights/dropoffs")
def dropoff_list(branch_id: int | None = None, ctx: TenantContext = Depends(require("members.read", "owner_insights"))):
    items = insights.dropoffs(ctx.db, ctx.org_id, insights.local_today(), _branch(ctx, branch_id))
    for x in items:
        x["whatsapp_url"] = wa_link(x["phone"], f"Hi {x['name'].split()[0]}, we haven't seen you at {ctx.org.name} "
                                                f"for a while. Everything okay? Your trainer is ready when you are. 💪")
    return {"count": len(items), "items": items}


@router.get("/insights/forecast")
def money_forecast(days: int = Query(30, ge=7, le=90), branch_id: int | None = None,
                   ctx: TenantContext = Depends(require("reports.read", "owner_insights"))):
    return insights.forecast(ctx.db, ctx.org_id, insights.local_today(), days, _branch(ctx, branch_id))


@router.get("/insights/weekly")
def weekly(week_start: date | None = None, ctx: TenantContext = Depends(require("reports.read", "owner_insights"))):
    """Last week (Mon–Sun) in numbers; the same text goes to the owner every Monday."""
    start = week_start or insights.last_week_start(insights.local_today())
    r = insights.week_report(ctx.db, ctx.org_id, start)
    return {**r, "busiest_hour_label": insights.hour_label(r["busiest_hour"]), "text": insights.report_text(r)}
