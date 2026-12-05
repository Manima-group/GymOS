"""Leads board (feature leads_pro, OFF by default; needs crm too).

Turns the basic enquiry list into a sales desk that helps the gym convert more walk-ins:
- follow-up buckets (overdue, today, upcoming) and an owner (staff member) per enquiry
- a contact history per enquiry (call, WhatsApp, visit, trial, note) that moves the follow-up date
- a lost reason when an enquiry is closed, and a conversion summary by source
- a website enquiry form at /e/<GYM CODE> that any gym website, Instagram bio or Google profile can link to
- Excel/CSV import of old enquiries, and an Excel export
"""
import io
from collections import Counter
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, File, Query, UploadFile
from fastapi.responses import Response
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import growth
from app.core.audit import audit
from app.core.codes import find_org_by_code
from app.core.db import get_db
from app.core.deps import TenantContext, require
from app.core.entitlements import enabled_features, org_is_operational
from app.core.errors import bad_request, not_found
from app.core.ratelimit import limit_ip
from app.core.utils import normalize_phone, sheet_safe
from app.models import Branch, Lead, LeadNote, OrgUser, User
from app.modules.desk_tools import MAX_IMPORT_ROWS, _date, _rows, _text
from app.modules.reports import lead_out

router = APIRouter(tags=["leads board"])
public = APIRouter(prefix="/public", tags=["public"])

OPEN = ("new", "contacted", "trial")
SOURCES = ("qr", "walk_in", "website", "instagram", "referral", "ads", "other")
LOST_REASONS = ["Price too high", "Joined another gym", "Too far", "Timing doesn't suit", "Not interested now",
                "No response", "Other"]
TOUCH_KINDS = ("call", "whatsapp", "visit", "trial", "note")


def _bucket(lead: Lead, today: date) -> str:
    if lead.status not in OPEN:
        return "closed"
    if not lead.follow_up_on:
        return "none"
    if lead.follow_up_on < today:
        return "overdue"
    return "today" if lead.follow_up_on == today else "upcoming"


def _board_item(lead: Lead, names: dict[int, str], today: date) -> dict:
    return {**lead_out(lead), "assigned_to": lead.assigned_to, "assigned_name": names.get(lead.assigned_to or 0),
            "lost_reason": lead.lost_reason, "last_contacted_at": lead.last_contacted_at,
            "contact_count": lead.contact_count or 0, "bucket": _bucket(lead, today),
            "age_days": (today - lead.created_at.date()).days if lead.created_at else 0}


def _staff_names(ctx: TenantContext) -> dict[int, str]:
    return {uid: n for uid, n in ctx.db.execute(
        select(OrgUser.user_id, User.full_name).join(User, User.id == OrgUser.user_id)
        .where(OrgUser.org_id == ctx.org_id, OrgUser.is_active.is_(True)))}


@router.get("/leads/board")
def board(days: int = Query(90, ge=7, le=365), mine: bool = False,
          ctx: TenantContext = Depends(require("leads.read", "leads_pro"))):
    """Everything the sales board needs in one call: open enquiries with their follow-up bucket, recently closed
    ones, and how well each source converts over `days`."""
    if "crm" not in ctx.features:
        raise not_found("Leads")
    today = date.today()
    since = datetime.now(timezone.utc) - timedelta(days=days)
    names = _staff_names(ctx)
    q = select(Lead).where(Lead.org_id == ctx.org_id, ctx.branch_filter(Lead.branch_id))
    if mine:
        q = q.where(Lead.assigned_to == ctx.user.id)
    open_leads = list(ctx.db.scalars(q.where(Lead.status.in_(OPEN)).order_by(Lead.follow_up_on.asc().nulls_last(),
                                                                            Lead.id.desc()).limit(500)))
    recent = list(ctx.db.scalars(q.where(Lead.status.not_in(OPEN), Lead.updated_at >= since)
                                 .order_by(Lead.updated_at.desc()).limit(200)))
    period = list(ctx.db.scalars(select(Lead).where(Lead.org_id == ctx.org_id, ctx.branch_filter(Lead.branch_id),
                                                    Lead.created_at >= since)))
    by_source: dict[str, dict] = {}
    for lead in period:
        s = by_source.setdefault(lead.source or "other", {"source": lead.source or "other", "enquiries": 0,
                                                           "converted": 0, "lost": 0})
        s["enquiries"] += 1
        s["converted"] += lead.status == "converted"
        s["lost"] += lead.status == "lost"
    for s in by_source.values():
        s["conversion_pct"] = round(100 * s["converted"] / s["enquiries"]) if s["enquiries"] else 0
    total, conv = len(period), sum(x.status == "converted" for x in period)
    touched = [x for x in period if x.last_contacted_at]
    speed = sorted(((x.last_contacted_at - x.created_at).total_seconds() / 3600) for x in touched
                   if x.created_at and x.last_contacted_at >= x.created_at)
    items = [_board_item(x, names, today) for x in open_leads]
    return {
        "today": today, "days": days,
        "open": items,
        "closed": [_board_item(x, names, today) for x in recent],
        "counts": {b: sum(i["bucket"] == b for i in items) for b in ("overdue", "today", "upcoming", "none")},
        "stats": {"enquiries": total, "converted": conv, "lost": sum(x.status == "lost" for x in period),
                  "conversion_pct": round(100 * conv / total) if total else 0,
                  "median_hours_to_first_contact": round(speed[len(speed) // 2], 1) if speed else None,
                  "never_contacted": sum(1 for x in open_leads if not x.last_contacted_at)},
        "by_source": sorted(by_source.values(), key=lambda s: -s["enquiries"]),
        "lost_reasons": [{"reason": r, "count": c} for r, c in
                         Counter(x.lost_reason or "Not given" for x in period if x.status == "lost").most_common()],
        "staff": [{"user_id": uid, "name": n} for uid, n in sorted(names.items(), key=lambda kv: kv[1])],
        "lost_reason_options": LOST_REASONS,
    }


class BoardPatch(BaseModel):
    status: str | None = Field(None, pattern="^(new|contacted|trial|converted|lost)$")
    follow_up_on: date | None = None
    assigned_to: int | None = None
    lost_reason: str | None = Field(None, max_length=120)
    interest: str | None = Field(None, max_length=200)


@router.patch("/leads/{lead_id}/board")
def update(lead_id: int, body: BoardPatch, ctx: TenantContext = Depends(require("leads.write", "leads_pro"))):
    lead = ctx.owned(Lead, lead_id)
    ctx.ensure_branch(lead.branch_id)
    data = body.model_dump(exclude_unset=True)
    if "assigned_to" in data and data["assigned_to"] is not None:
        if data["assigned_to"] not in _staff_names(ctx):
            raise not_found("Staff")
    if data.get("status") == "lost" and not (data.get("lost_reason") or lead.lost_reason):
        raise bad_request("Pick a reason so you can see later why enquiries don't join")
    if data.get("status") and data["status"] != "lost":
        data["lost_reason"] = None
    before = lead.status
    for k, v in data.items():
        setattr(lead, k, v)
    if data.get("status") and data["status"] != before:
        audit(ctx.db, "lead.status", user_id=ctx.user.id, org_id=ctx.org_id, entity="lead", entity_id=lead.id,
              name=lead.full_name, before=before, after=data["status"], reason=lead.lost_reason)
        ctx.db.add(LeadNote(org_id=ctx.org_id, lead_id=lead.id, user_id=ctx.user.id, kind="note",
                            text=f"Moved from {before} to {data['status']}"
                                 + (f" ({lead.lost_reason})" if data["status"] == "lost" else "")))
    if "assigned_to" in data:
        audit(ctx.db, "lead.assign", user_id=ctx.user.id, org_id=ctx.org_id, entity="lead", entity_id=lead.id,
              name=lead.full_name, to=data["assigned_to"])
    ctx.db.commit()
    return _board_item(lead, _staff_names(ctx), date.today())


class TouchIn(BaseModel):
    kind: str = Field("call", pattern="^(" + "|".join(TOUCH_KINDS) + ")$")
    text: str = Field("", max_length=1000)
    next_follow_up_on: date | None = None


@router.get("/leads/{lead_id}/notes")
def notes(lead_id: int, ctx: TenantContext = Depends(require("leads.read", "leads_pro"))):
    lead = ctx.owned(Lead, lead_id)
    ctx.ensure_branch(lead.branch_id)
    rows = ctx.db.execute(select(LeadNote, User.full_name).outerjoin(User, User.id == LeadNote.user_id)
                          .where(LeadNote.org_id == ctx.org_id, LeadNote.lead_id == lead.id)
                          .order_by(LeadNote.id.desc()).limit(100)).all()
    return [{"id": n.id, "kind": n.kind, "text": n.text, "at": n.created_at, "who": who or "System"} for n, who in rows]


@router.post("/leads/{lead_id}/notes", status_code=201)
def add_note(lead_id: int, body: TouchIn, ctx: TenantContext = Depends(require("leads.write", "leads_pro"))):
    """Log a call, WhatsApp, visit, trial or note. A contact moves a new enquiry to 'contacted' (a trial to
    'trial') and sets the next follow-up date (default: 2 days later)."""
    lead = ctx.owned(Lead, lead_id)
    ctx.ensure_branch(lead.branch_id)
    if body.kind == "note" and not body.text.strip():
        raise bad_request("Write a note")
    ctx.db.add(LeadNote(org_id=ctx.org_id, lead_id=lead.id, user_id=ctx.user.id, kind=body.kind,
                        text=body.text.strip()))
    if body.kind != "note":
        lead.last_contacted_at = datetime.now(timezone.utc)
        lead.contact_count = (lead.contact_count or 0) + 1
        if body.kind == "trial" and lead.status in ("new", "contacted"):
            lead.status = "trial"
        elif lead.status == "new":
            lead.status = "contacted"
        if lead.assigned_to is None:
            lead.assigned_to = ctx.user.id
    if body.next_follow_up_on:
        lead.follow_up_on = body.next_follow_up_on
    elif body.kind != "note" and lead.status in OPEN:
        lead.follow_up_on = date.today() + timedelta(days=2)
    audit(ctx.db, "lead.contact", user_id=ctx.user.id, org_id=ctx.org_id, entity="lead", entity_id=lead.id,
          name=lead.full_name, kind=body.kind)
    ctx.db.commit()
    return _board_item(lead, _staff_names(ctx), date.today())


# ---------------- import / export ----------------
LEAD_COLUMNS = [("Full name", "full_name", True, "Priya Sharma"), ("Phone", "phone", True, "9876543210"),
                ("Interested in", "interest", False, "Weight loss"), ("Source", "source", False, "instagram"),
                ("Enquiry date", "date", False, "20-11-2026"), ("Follow up on", "follow_up_on", False, "06-12-2026"),
                ("Notes", "notes", False, "Asked about couple plan")]
_LEAD_KEYS = {h.lower(): k for h, k, _, _ in LEAD_COLUMNS} | {k: k for _, k, _, _ in LEAD_COLUMNS} | {
    "name": "full_name", "mobile": "phone", "phone number": "phone", "interest": "interest", "follow up": "follow_up_on",
    "date": "date"}


def _sheet(title: str, header: list[str], rows: list[list], filename: str) -> Response:
    wb = Workbook()
    ws = wb.active
    ws.title = title
    ws.append(header)
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="0F172A")
    for r in rows:
        ws.append([sheet_safe(v) for v in r])
    for i, h in enumerate(header):
        ws.column_dimensions[ws.cell(1, i + 1).column_letter].width = max(14, len(h) + 4)
    ws.freeze_panes = "A2"
    buf = io.BytesIO()
    wb.save(buf)
    return Response(buf.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@router.get("/leads/import/template.xlsx")
def lead_template(ctx: TenantContext = Depends(require("leads.write", "leads_pro"))):
    return _sheet("Enquiries", [h + (" *" if req else "") for h, _, req, _ in LEAD_COLUMNS],
                  [[ex for *_, ex in LEAD_COLUMNS]], "gymozo-enquiries-template.xlsx")


@router.post("/leads/import")
async def import_leads(file: UploadFile = File(...), dry_run: bool = Query(True),
                       ctx: TenantContext = Depends(require("leads.write", "leads_pro"))):
    """Bring old enquiries (from a register, Excel or another app) onto the board. Checks every row first."""
    data = await file.read(5 * 1024 * 1024 + 1)
    if len(data) > 5 * 1024 * 1024:
        raise bad_request("File is too large (max 5 MB)")
    rows = [r for r in _rows(file.filename or "", data) if any(_text(c) for c in r)]
    if not rows:
        raise bad_request("The file is empty")
    header = [_LEAD_KEYS.get(_text(h).rstrip(" *").lower()) for h in rows[0]]
    if "full_name" not in header or "phone" not in header:
        raise bad_request("First row must be the headers. 'Full name' and 'Phone' columns are required.")
    if len(rows) - 1 > MAX_IMPORT_ROWS:
        raise bad_request(f"Import at most {MAX_IMPORT_ROWS} rows at a time")
    branch = ctx.db.scalar(select(Branch).where(Branch.org_id == ctx.org_id, ctx.branch_filter(Branch.id))
                           .order_by(Branch.id))
    if branch is None:
        raise bad_request("Add a branch first")
    existing = set(ctx.db.scalars(select(Lead.phone).where(Lead.org_id == ctx.org_id, Lead.status.in_(OPEN))))
    results, create = [], []
    for i, raw in enumerate(rows[1:], start=2):
        rec = {k: raw[j] if j < len(raw) else None for j, k in enumerate(header) if k}
        name, phone = _text(rec.get("full_name")), normalize_phone(_text(rec.get("phone")))
        try:
            if len(name) < 2:
                raise ValueError("name is missing")
            if len(phone) != 10:
                raise ValueError("phone must be a 10-digit mobile")
            if phone in existing:
                results.append({"row": i, "status": "skipped", "name": name, "phone": phone,
                                "message": "Already an open enquiry (same phone)"})
                continue
            src = _text(rec.get("source")).lower().replace(" ", "_").replace("-", "_") or "other"
            src = {"walkin": "walk_in", "insta": "instagram", "google": "website", "web": "website"}.get(src, src)
            if src not in SOURCES:
                src = "other"
            follow = _date(rec.get("follow_up_on")) or date.today()
            created = _date(rec.get("date"))
            existing.add(phone)
            create.append((name, phone, _text(rec.get("interest"))[:200], src, follow, created,
                           _text(rec.get("notes"))))
            results.append({"row": i, "status": "ok", "name": name, "phone": phone,
                            "message": f"{src.replace('_', ' ')} · follow up {follow:%d %b}"})
        except ValueError as e:
            results.append({"row": i, "status": "error", "name": name, "phone": phone, "message": str(e)})
    summary = {s: sum(r["status"] == s for r in results) for s in ("ok", "skipped", "error")}
    if dry_run:
        return {"dry_run": True, "summary": summary, "rows": results}
    for name, phone, interest, src, follow, created, note in create:
        lead = Lead(org_id=ctx.org_id, branch_id=branch.id, full_name=name, phone=phone, interest=interest,
                    source=src, follow_up_on=follow, notes=note)
        if created:
            lead.created_at = datetime.combine(created, datetime.min.time(), tzinfo=timezone.utc)
        ctx.db.add(lead)
    audit(ctx.db, "leads.import", user_id=ctx.user.id, org_id=ctx.org_id, created=len(create),
          skipped=summary["skipped"], errors=summary["error"])
    ctx.db.commit()
    return {"dry_run": False, "summary": {**summary, "created": len(create)}, "rows": results}


@router.get("/exports/leads.xlsx")
def export_leads(ctx: TenantContext = Depends(require("reports.read", "leads_pro"))):
    names = _staff_names(ctx)
    rows = [[x.full_name, x.phone, x.interest, x.source, x.status, x.lost_reason or "", names.get(x.assigned_to or 0, ""),
             x.created_at.date() if x.created_at else None, x.follow_up_on, x.contact_count or 0, x.notes]
            for x in ctx.db.scalars(select(Lead).where(Lead.org_id == ctx.org_id, ctx.branch_filter(Lead.branch_id))
                                    .order_by(Lead.id))]
    audit(ctx.db, "export.leads", user_id=ctx.user.id, org_id=ctx.org_id, rows=len(rows))
    ctx.db.commit()
    return _sheet("Enquiries", ["Name", "Phone", "Interested in", "Source", "Stage", "Lost reason", "Owner",
                                "Enquiry date", "Follow up on", "Contacts", "Notes"], rows,
                  f"enquiries-{date.today()}.xlsx")


# ---------------- website enquiry form (public) ----------------
def _form_org(db: Session, code: str):
    org = find_org_by_code(db, code)
    if not org or not org_is_operational(org):
        raise not_found("Enquiry form")
    feats = enabled_features(db, org)
    # the form serves the leads board's website link and members' invite-a-friend links
    if "crm" not in feats or not ({"leads_pro", "referrals"} & feats):
        raise not_found("Enquiry form")
    return org, feats


@public.get("/enquiry/{code}")
def form_info(code: str, ref: str | None = Query(None, max_length=30), db: Session = Depends(get_db)):
    org, feats = _form_org(db, code)
    referrer = growth.find_referrer(db, org.id, ref) if ref and "referrals" in feats else None
    branches = list(db.scalars(select(Branch).where(Branch.org_id == org.id, Branch.is_active.is_(True))
                               .order_by(Branch.id)))
    wl = "white_label" in feats
    return {"gym_name": org.name, "gym_code": org.gym_code, "white_label": wl,
            "logo_url": (org.branding or {}).get("logo_url") if wl else None,
            "branches": [{"code": b.code, "name": b.name, "area": b.area} for b in branches],
            # invite links show who invited the visitor (first name only) and the gym's offer for friends
            "invited_by": referrer.full_name.split()[0] if referrer else None,
            "friend_offer": growth.referral_settings(org)["friend_offer"] if referrer else None}


class WebEnquiryIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    phone: str = Field(min_length=10, max_length=15)
    interest: str = Field(default="", max_length=200)
    branch_code: str | None = Field(None, max_length=20)
    source: str = Field("website", pattern="^(website|instagram|ads|referral|other)$")
    preferred_time: str = Field(default="", max_length=40)
    company: str = Field(default="", max_length=100)  # hidden honeypot: people never fill it, bots do
    ref: str | None = Field(None, max_length=30)  # invite-a-friend link (member code)


@public.post("/enquiry/{code}", status_code=201, dependencies=[limit_ip("web_enquiry", 10, 3600)])
def web_enquiry(code: str, body: WebEnquiryIn, db: Session = Depends(get_db)):
    org, feats = _form_org(db, code)
    referrer = growth.find_referrer(db, org.id, body.ref) if body.ref and "referrals" in feats else None
    thanks = {"ok": True, "message": f"Thanks! {org.name} will call you shortly."}
    if body.company:
        return thanks  # quietly drop bot submissions
    phone = normalize_phone(body.phone)
    if len(phone) != 10:
        raise bad_request("Enter a 10-digit mobile number")
    q = select(Branch).where(Branch.org_id == org.id, Branch.is_active.is_(True))
    branch = (db.scalar(q.where(Branch.code == body.branch_code)) if body.branch_code else None) \
        or db.scalar(q.order_by(Branch.id))
    if branch is None:
        raise not_found("Enquiry form")
    extra = " · ".join(x for x in (body.interest.strip(), f"Best time: {body.preferred_time}"
                                   if body.preferred_time else "") if x)
    lead = db.scalar(select(Lead).where(Lead.org_id == org.id, Lead.phone == phone, Lead.status.in_(OPEN)))
    if lead and referrer and not lead.referred_by_member_id and referrer.phone != phone:
        lead.referred_by_member_id = referrer.id
    if lead:  # same person asking again: bump it to the top instead of a duplicate card
        lead.follow_up_on = date.today()
        db.add(LeadNote(org_id=org.id, lead_id=lead.id, kind="note", text=f"Enquired again via {body.source}"
                        + (f": {extra}" if extra else "")))
    else:
        lead = Lead(org_id=org.id, branch_id=branch.id, full_name=body.full_name.strip(), phone=phone,
                    interest=extra[:200], source="referral" if referrer else body.source, follow_up_on=date.today(),
                    referred_by_member_id=referrer.id if referrer and referrer.phone != phone else None)
        db.add(lead)
    db.commit()
    return thanks
