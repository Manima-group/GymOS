"""Front-desk tools, each behind its own feature flag (OFF by default, Manima enables per gym):

- member_import:           bulk add members (and their current membership) from Excel/CSV
- upi_qr:                  UPI QR for dues on receipts and at the desk (gym's own UPI ID, no gateway fees)
- whatsapp_click_to_chat:  ready-to-send WhatsApp reminder links from the staff phone (no API needed)
- cash_summary:            end-of-day collection per staff member and payment method
"""
import base64
import csv
import io
import re
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from urllib.parse import quote, urlencode

import qrcode
from fastapi import APIRouter, Depends, File, Query, UploadFile
from fastapi.responses import Response
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill
from pydantic import BaseModel, Field
from sqlalchemy import extract, func, select

from app.core.audit import audit
from app.core.deps import TenantContext, require
from app.core.entitlements import effective_limits
from app.core.errors import bad_request
from app.core.permissions import has_permission
from app.core.setup import ensure_live
from app.core.sequences import next_seq
from app.core.utils import normalize_phone, sheet_safe
from app.models import (
    Attendance, Branch, Member, MemberSubscription, MembershipPlan, Payment, PaymentMethod, SubscriptionStatus, User,
)
from app.modules.billing import PaymentIn, post_payment
from app.modules.members import current_subscription
from app.modules.notify import render

router = APIRouter(tags=["desk tools"])
LIVE = [SubscriptionStatus.active, SubscriptionStatus.frozen]
MAX_IMPORT_ROWS = 2000


# ======================= Excel / CSV member import =======================
COLUMNS = [  # (header, key, required, example)
    ("Full name", "full_name", True, "Anil Reddy"),
    ("Phone", "phone", True, "9876543210"),
    ("Email", "email", False, "anil@example.com"),
    ("Gender", "gender", False, "male"),
    ("Date of birth", "dob", False, "15-08-1995"),
    ("Branch", "branch", False, "Kukatpally"),
    ("Membership plan", "plan", False, "Monthly"),
    ("Membership start", "start", False, "01-12-2026"),
    ("Amount paid", "paid", False, "1500"),
    ("Notes", "notes", False, ""),
]
_HEADER_KEYS = {h.lower(): k for h, k, _, _ in COLUMNS} | {k: k for _, k, _, _ in COLUMNS} | {
    "name": "full_name", "mobile": "phone", "phone number": "phone", "dob": "dob", "plan": "plan",
    "start date": "start", "paid": "paid", "amount": "paid"}
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


@router.get("/members/import/template.xlsx")
def import_template(ctx: TenantContext = Depends(require("members.write", "member_import"))):
    wb = Workbook()
    ws = wb.active
    ws.title = "Members"
    ws.append([h + (" *" if req else "") for h, _, req, _ in COLUMNS])
    ws.append([ex for *_, ex in COLUMNS])
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="0F172A")
    for i, (h, *_rest) in enumerate(COLUMNS):
        ws.column_dimensions[chr(65 + i)].width = max(14, len(h) + 4)
    help_ = wb.create_sheet("How to fill")
    plans = [p.name for p in ctx.db.scalars(select(MembershipPlan).where(
        MembershipPlan.org_id == ctx.org_id, MembershipPlan.is_active.is_(True)))]
    branches = [f"{b.name} / {b.area}" for b in ctx.db.scalars(select(Branch).where(Branch.org_id == ctx.org_id))]
    for line in [
        "Only Full name and Phone are required. Delete the example row before uploading.",
        "Phone: 10-digit mobile. Members whose phone already exists are skipped.",
        "Dates: DD-MM-YYYY. Gender: male / female / other.",
        "Branch: the branch name or area (leave empty for your first branch).",
        "Membership plan + start: creates their current membership. Amount paid is recorded as cash.",
        "Your plans: " + (", ".join(plans) or "(none yet: add plans first)"),
        "Your branches: " + ", ".join(branches),
    ]:
        help_.append([sheet_safe(line)])
    help_.column_dimensions["A"].width = 110
    buf = io.BytesIO()
    wb.save(buf)
    return Response(buf.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": 'attachment; filename="gymos-members-template.xlsx"'})


MAX_COLUMNS = 30
MAX_CELL = 500


def _rows(filename: str, data: bytes) -> list[list]:
    """At most MAX_IMPORT_ROWS + a few rows and MAX_COLUMNS columns are read, so a booby-trapped file
    (a tiny .xlsx that unzips to millions of rows) can't exhaust the server's memory."""
    cap = MAX_IMPORT_ROWS + 50
    out: list[list] = []
    if filename.lower().endswith(".csv"):
        text = data.decode("utf-8-sig", errors="replace")
        csv.field_size_limit(10_000)
        try:
            for row in csv.reader(io.StringIO(text)):
                out.append([c[:MAX_CELL] for c in row[:MAX_COLUMNS]])
                if len(out) > cap:
                    break
        except csv.Error as e:
            raise bad_request("Couldn't read the CSV file.") from e
        return out
    if not data.startswith(b"PK"):
        raise bad_request("Couldn't read the file. Upload the .xlsx template or a .csv file.")
    try:
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        for r in wb.worksheets[0].iter_rows(values_only=True, max_col=MAX_COLUMNS):
            out.append([c[:MAX_CELL] if isinstance(c, str) else c for c in r])
            if len(out) > cap:
                break
        wb.close()
    except Exception as e:  # noqa: BLE001 - any parse failure is a user file problem
        raise bad_request("Couldn't read the file. Upload the .xlsx template or a .csv file.") from e
    return out


def _date(v) -> date | None:
    if v in (None, ""):
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    s = str(v).strip()
    for fmt in ("%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y", "%Y-%m-%d", "%d-%m-%y", "%d/%m/%y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"date '{s}' not understood (use DD-MM-YYYY)")


def _text(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)  # Excel stores phone numbers as floats
    return str(v).strip()


@router.post("/members/import")
async def import_members(file: UploadFile = File(...), dry_run: bool = Query(True),
                         ctx: TenantContext = Depends(require("members.write", "member_import"))):
    """Check (dry_run=true, default) or import members from the Excel template / a CSV.
    Returns one result per row so the UI can show exactly what will happen before importing."""
    data = await file.read(5 * 1024 * 1024 + 1)
    if len(data) > 5 * 1024 * 1024:
        raise bad_request("File is too large (max 5 MB)")
    rows = [r for r in _rows(file.filename or "", data) if any(_text(c) for c in r)]
    if not rows:
        raise bad_request("The file is empty")
    header = [_HEADER_KEYS.get(_text(h).rstrip(" *").lower()) for h in rows[0]]
    if "full_name" not in header or "phone" not in header:
        raise bad_request("First row must be the headers. 'Full name' and 'Phone' columns are required.")
    body = rows[1:]
    if len(body) > MAX_IMPORT_ROWS:
        raise bad_request(f"Import at most {MAX_IMPORT_ROWS} rows at a time")

    db = ctx.db
    branches = list(db.scalars(select(Branch).where(Branch.org_id == ctx.org_id).order_by(Branch.id)))
    allowed = [b for b in branches if ctx.can_access_branch(b.id)]
    default_branch = next((b for b in allowed if b.id == ctx.branch_id), allowed[0] if allowed else None)
    by_branch = {k.lower(): b for b in allowed for k in (b.name, b.area, b.code)}
    plans = {p.name.lower(): p for p in db.scalars(select(MembershipPlan).where(
        MembershipPlan.org_id == ctx.org_id, MembershipPlan.is_active.is_(True)))}
    existing = set(db.scalars(select(Member.phone).where(Member.org_id == ctx.org_id)))
    limit = effective_limits(ctx.org).get("max_members", -1)
    room = None if limit is None or limit < 0 else max(limit - len(existing), 0)

    results, to_create = [], []
    for i, raw in enumerate(body, start=2):
        rec = {k: raw[j] if j < len(raw) else None for j, k in enumerate(header) if k}
        try:
            name = _text(rec.get("full_name"))
            phone = normalize_phone(_text(rec.get("phone")))
            if len(name) < 2:
                raise ValueError("name is missing")
            if len(phone) != 10:
                raise ValueError("phone must be a 10-digit mobile")
            if phone in existing:
                results.append({"row": i, "status": "skipped", "name": name, "phone": phone,
                                "message": "Already a member (same phone)"})
                continue
            email = _text(rec.get("email")).lower() or None
            if email and not EMAIL_RE.match(email):
                raise ValueError(f"email '{email}' looks wrong")
            gender = _text(rec.get("gender")).lower() or None
            gender = {"m": "male", "f": "female"}.get(gender, gender)
            if gender and gender not in ("male", "female", "other"):
                raise ValueError("gender must be male, female or other")
            branch_name = _text(rec.get("branch")).lower()
            branch = by_branch.get(branch_name) if branch_name else default_branch
            if branch is None:
                raise ValueError(f"branch '{_text(rec.get('branch'))}' not found")
            plan_name = _text(rec.get("plan")).lower()
            plan = plans.get(plan_name) if plan_name else None
            if plan_name and not plan:
                raise ValueError(f"plan '{_text(rec.get('plan'))}' not found")
            start = _date(rec.get("start")) or (date.today() if plan else None)
            try:
                paid = Decimal(_text(rec.get("paid")) or "0")
            except InvalidOperation:
                raise ValueError("amount paid must be a number")
            if paid < 0 or (plan and paid > plan.price):
                raise ValueError("amount paid must be between 0 and the plan price")
            if paid and not plan:
                raise ValueError("amount paid needs a membership plan")
            if room is not None and len(to_create) >= room:
                raise ValueError("plan member limit reached")
            item = {"name": name, "phone": phone, "email": email, "gender": gender, "dob": _date(rec.get("dob")),
                    "branch": branch, "plan": plan, "start": start, "paid": paid, "notes": _text(rec.get("notes"))}
            existing.add(phone)
            to_create.append(item)
            results.append({"row": i, "status": "ok", "name": name, "phone": phone,
                            "message": (f"{plan.name} from {start:%d %b %Y}" if plan else "Member only")
                            + (f", ₹{paid} paid" if paid else "")})
        except ValueError as e:
            results.append({"row": i, "status": "error", "name": _text(rec.get("full_name")),
                            "phone": _text(rec.get("phone")), "message": str(e)})

    summary = {s: sum(r["status"] == s for r in results) for s in ("ok", "skipped", "error")}
    if dry_run:
        return {"dry_run": True, "summary": summary, "rows": results}
    ensure_live(ctx.org)  # like adding members by hand: only after the gym has been started

    for it in to_create:
        seq = next_seq(db, ctx.org_id, "member_seq")
        m = Member(org_id=ctx.org_id, home_branch_id=it["branch"].id, member_code=f"M{seq:05d}",
                   full_name=it["name"], phone=it["phone"], email=it["email"], gender=it["gender"], dob=it["dob"],
                   notes=it["notes"])
        db.add(m)
        db.flush()
        plan = it["plan"]
        if plan:
            sub = MemberSubscription(org_id=ctx.org_id, branch_id=m.home_branch_id, member_id=m.id, plan_id=plan.id,
                                     start_date=it["start"],
                                     end_date=it["start"] + timedelta(days=plan.duration_days - 1),
                                     price=plan.price, discount=Decimal(0), amount_paid=Decimal(0))
            if sub.end_date < date.today():
                sub.status = SubscriptionStatus.expired
            db.add(sub)
            db.flush()
            db.refresh(sub)
            if it["paid"]:
                post_payment(db, ctx.org, ctx.features, ctx.user.id, m, sub,
                             PaymentIn(amount=it["paid"], method=PaymentMethod.cash, notes="Imported"),
                             notify=False)  # no receipt messages for old payments
    audit(db, "members.import", user_id=ctx.user.id, org_id=ctx.org_id, created=len(to_create),
          skipped=summary["skipped"], errors=summary["error"])
    db.commit()
    return {"dry_run": False, "summary": {**summary, "created": len(to_create)}, "rows": results}


# ======================= UPI QR =======================
VPA_RE = re.compile(r"^[a-zA-Z0-9.\-_]{2,256}@[a-zA-Z]{2,64}$")


class UpiIn(BaseModel):
    vpa: str = Field(description="UPI ID, e.g. powerfit@okhdfcbank")
    payee_name: str = Field(min_length=2, max_length=60)


def upi_config(ctx_org) -> dict | None:
    cfg = (ctx_org.integrations or {}).get("upi") or {}
    return cfg if cfg.get("vpa") else None


def upi_uri(cfg: dict, amount: Decimal | None, note: str) -> str:
    params = {"pa": cfg["vpa"], "pn": cfg["payee_name"], "cu": "INR", "tn": note[:50]}
    if amount:
        params["am"] = f"{amount:.2f}"
    return "upi://pay?" + urlencode(params, quote_via=quote)


def qr_png(data: str, box: int = 8) -> bytes:
    img = qrcode.make(data, box_size=box, border=2)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def receipt_upi_block(org, features: set[str], sub: MemberSubscription | None, invoice_no: str) -> str:
    """HTML snippet for receipts: scan-to-pay QR for the remaining due."""
    cfg = upi_config(org)
    if "upi_qr" not in features or not cfg or not sub or sub.amount_due <= 0:
        return ""
    png = base64.b64encode(qr_png(upi_uri(cfg, sub.amount_due, f"{invoice_no} balance"), 5)).decode()
    return (f'<div style="margin-top:16px;padding:12px;border:1px dashed #cbd5e1;border-radius:12px;display:flex;'
            f'gap:12px;align-items:center"><img alt="UPI QR" width="120" height="120" '
            f'src="data:image/png;base64,{png}"><div><b>Balance due ₹{sub.amount_due}</b><br>'
            f'<span class="muted">Scan with any UPI app to pay {cfg["payee_name"]}</span></div></div>')


@router.put("/settings/upi")
def set_upi(body: UpiIn, ctx: TenantContext = Depends(require("settings.write", "upi_qr"))):
    vpa = body.vpa.strip()
    if not VPA_RE.match(vpa):
        raise bad_request("That doesn't look like a UPI ID (example: gymname@okhdfcbank)")
    data = dict(ctx.org.integrations or {})
    data["upi"] = {"vpa": vpa, "payee_name": body.payee_name.strip()}
    ctx.org.integrations = data
    audit(ctx.db, "settings.upi", user_id=ctx.user.id, org_id=ctx.org_id, vpa=vpa)
    ctx.db.commit()
    return data["upi"]


@router.get("/settings/upi")
def get_upi(ctx: TenantContext = Depends(require("branches.read", "upi_qr"))):
    return upi_config(ctx.org) or {"vpa": "", "payee_name": ""}


@router.get("/upi-qr.png", response_class=Response)
def upi_qr(amount: Decimal | None = Query(None, gt=0), subscription_id: int | None = None,
           ctx: TenantContext = Depends(require("payments.write", "upi_qr"))):
    """QR to show at the desk. With subscription_id, defaults to that membership's due."""
    cfg = upi_config(ctx.org)
    if not cfg:
        raise bad_request("Add your UPI ID in Settings first")
    note = ctx.org.name
    if subscription_id:
        sub = ctx.owned(MemberSubscription, subscription_id)
        member = ctx.db.get(Member, sub.member_id)
        amount = amount or sub.amount_due or None
        note = f"{member.member_code} {sub.plan.name}"
    return Response(qr_png(upi_uri(cfg, amount, note)), media_type="image/png")


# ======================= WhatsApp click-to-chat reminders =======================
def wa_link(phone: str, text: str) -> str:
    digits = "".join(c for c in phone if c.isdigit())
    return f"https://wa.me/{digits if len(digits) > 10 else '91' + digits}?text={quote(text)}"


KINDS = {
    "expiring": "renewal_due", "expired": "membership_expired", "dues": "dues_pending",
    "birthday": "birthday", "inactive": "inactive",
}


@router.get("/reminders/whatsapp")
def whatsapp_reminders(kind: str = Query("expiring", pattern="^(expiring|expired|dues|birthday|inactive)$"),
                       days: int = Query(7, ge=1, le=60), branch_id: int | None = None,
                       ctx: TenantContext = Depends(require("members.read", "whatsapp_click_to_chat"))):
    """Who to remind today, each with a WhatsApp link that opens the chat with the message typed in.
    Staff just tap and press send from the gym phone (no WhatsApp API or credits needed)."""
    db, today, org = ctx.db, date.today(), ctx.org
    if branch_id:
        ctx.owned(Branch, branch_id)

    def scope(col):
        return (col == branch_id) if branch_id else ctx.branch_filter(col)

    out = []

    def add(m: Member, payload: dict, extra: dict):
        text = render(KINDS[kind], {"name": m.full_name.split()[0], "gym": org.name, **payload})
        out.append({"member_id": m.id, "member_code": m.member_code, "name": m.full_name, "phone": m.phone,
                    "message": text, "whatsapp_url": wa_link(m.phone, text), **extra})

    base = select(MemberSubscription, Member).join(Member, Member.id == MemberSubscription.member_id).where(
        MemberSubscription.org_id == ctx.org_id, scope(MemberSubscription.branch_id))
    if kind == "expiring":
        renewed = select(MemberSubscription.member_id).where(MemberSubscription.org_id == ctx.org_id,
                                                             MemberSubscription.start_date > today,
                                                             MemberSubscription.status.in_(LIVE))
        for s, m in db.execute(base.where(MemberSubscription.status.in_(LIVE),
                                          MemberSubscription.end_date.between(today, today + timedelta(days=days)),
                                          Member.id.not_in(renewed)).order_by(MemberSubscription.end_date)):
            add(m, {"plan": s.plan.name, "end_date": f"{s.end_date:%d %b}"},
                {"end_date": s.end_date, "days_left": (s.end_date - today).days})
    elif kind == "expired":
        live = select(MemberSubscription.member_id).where(MemberSubscription.org_id == ctx.org_id,
                                                          MemberSubscription.status.in_(LIVE),
                                                          MemberSubscription.end_date >= today)
        seen = set()
        for s, m in db.execute(base.where(MemberSubscription.end_date.between(today - timedelta(days=days),
                                                                              today - timedelta(days=1)),
                                          MemberSubscription.status != SubscriptionStatus.cancelled,
                                          Member.id.not_in(live)).order_by(MemberSubscription.end_date.desc())):
            if m.id not in seen:
                seen.add(m.id)
                add(m, {"end_date": f"{s.end_date:%d %b}"}, {"end_date": s.end_date})
    elif kind == "dues":
        for s, m in db.execute(base.where(MemberSubscription.status.in_(LIVE),
                                          MemberSubscription.price - MemberSubscription.discount
                                          - MemberSubscription.amount_paid > 0)):
            add(m, {"amount": str(s.amount_due)}, {"amount_due": s.amount_due})
    elif kind == "birthday":
        for m in db.scalars(select(Member).where(Member.org_id == ctx.org_id, scope(Member.home_branch_id),
                                                 extract("month", Member.dob) == today.month,
                                                 extract("day", Member.dob) == today.day)):
            add(m, {}, {})
    else:  # inactive: live membership but no visit in `days` days
        last = select(Attendance.member_id, func.max(Attendance.check_in_at).label("last")).where(
            Attendance.org_id == ctx.org_id, Attendance.member_id.is_not(None)).group_by(Attendance.member_id).subquery()
        cutoff = datetime.combine(today - timedelta(days=days), datetime.min.time())
        live_ids = select(MemberSubscription.member_id).where(
            MemberSubscription.org_id == ctx.org_id, MemberSubscription.status == SubscriptionStatus.active,
            MemberSubscription.end_date >= today)
        for m, lv in db.execute(select(Member, last.c.last).join(last, last.c.member_id == Member.id).where(
                Member.org_id == ctx.org_id, scope(Member.home_branch_id), last.c.last < cutoff,
                Member.id.in_(live_ids))):
            d = (today - lv.date()).days
            add(m, {"days": d}, {"last_visit": lv, "days_away": d})
    return {"kind": kind, "count": len(out), "items": out}


@router.get("/members/{member_id}/whatsapp")
def member_whatsapp(member_id: int, message: str | None = Query(None, max_length=1000),
                    ctx: TenantContext = Depends(require("members.read", "whatsapp_click_to_chat"))):
    """One-tap chat with a member; defaults to a renewal or dues reminder depending on their membership."""
    m = ctx.owned(Member, member_id)
    if not message:
        sub = current_subscription(ctx.db, m.id)
        first = m.full_name.split()[0]
        if sub and sub.amount_due > 0:
            message = render("dues_pending", {"name": first, "gym": ctx.org.name, "amount": str(sub.amount_due)})
        elif sub and sub.end_date >= date.today():
            message = render("renewal_due", {"name": first, "gym": ctx.org.name, "plan": sub.plan.name,
                                             "end_date": f"{sub.end_date:%d %b}"})
        else:
            message = f"Hi {first}, this is {ctx.org.name}. "
    return {"phone": m.phone, "message": message, "whatsapp_url": wa_link(m.phone, message)}


# ======================= Daily cash summary per staff =======================
@router.get("/reports/cash-summary")
def cash_summary(day: date | None = None, branch_id: int | None = None,
                 ctx: TenantContext = Depends(require("payments.write", "cash_summary"))):
    """End-of-day hand-over: what each staff member collected, by method, after voids and refunds.
    Owners/managers/accountants see everyone; front desk sees only their own collection."""
    day = day or date.today()
    start = datetime.combine(day, datetime.min.time())
    conds = [Payment.org_id == ctx.org_id, ctx.branch_filter(Payment.branch_id),
             Payment.paid_at >= start, Payment.paid_at < start + timedelta(days=1)]
    if branch_id:
        ctx.owned(Branch, branch_id)
        conds.append(Payment.branch_id == branch_id)
    see_all = has_permission(ctx.role, "reports.read")
    if not see_all:
        conds.append(Payment.recorded_by == ctx.user.id)
    rows = ctx.db.execute(select(Payment.recorded_by, Payment.method, Payment.status,
                                 func.count(), func.sum(Payment.amount), func.sum(Payment.net_amount))
                          .where(*conds).group_by(Payment.recorded_by, Payment.method, Payment.status)).all()
    staff: dict = {}
    methods = [m.value for m in PaymentMethod]
    for uid, method, st, cnt, gross, net in rows:
        s = staff.setdefault(uid, {"user_id": uid, "by_method": {m: Decimal(0) for m in methods},
                                   "payments": 0, "total": Decimal(0), "voided": 0, "voided_amount": Decimal(0),
                                   "refunded_amount": Decimal(0)})
        s["by_method"][method.value] += net or 0
        s["total"] += net or 0
        if st == "void":
            s["voided"] += cnt
            s["voided_amount"] += gross or 0
        else:
            s["payments"] += cnt
            s["refunded_amount"] += (gross or 0) - (net or 0)
    if "pos" in ctx.features:  # shop bills collected by the same staff
        from app.models import Sale
        sconds = [Sale.org_id == ctx.org_id, ctx.branch_filter(Sale.branch_id), Sale.status == "paid",
                  Sale.sold_at >= start, Sale.sold_at < start + timedelta(days=1)]
        if branch_id:
            sconds.append(Sale.branch_id == branch_id)
        if not see_all:
            sconds.append(Sale.recorded_by == ctx.user.id)
        for uid, method, cnt, amt in ctx.db.execute(select(Sale.recorded_by, Sale.method, func.count(),
                                                           func.sum(Sale.total)).where(*sconds)
                                                    .group_by(Sale.recorded_by, Sale.method)):
            s = staff.setdefault(uid, {"user_id": uid, "by_method": {m: Decimal(0) for m in methods},
                                       "payments": 0, "total": Decimal(0), "voided": 0,
                                       "voided_amount": Decimal(0), "refunded_amount": Decimal(0)})
            s["by_method"][method] = s["by_method"].get(method, Decimal(0)) + (amt or 0)
            s["total"] += amt or 0
            s["shop_bills"] = s.get("shop_bills", 0) + cnt
            s["shop_sales"] = s.get("shop_sales", Decimal(0)) + (amt or 0)
    names = {u.id: u.full_name for u in ctx.db.scalars(select(User).where(User.id.in_([k for k in staff if k])))}
    items = sorted(staff.values(), key=lambda s: -s["total"])
    for s in items:
        s["name"] = names.get(s["user_id"], "Online / system")
    totals = {m: sum((s["by_method"][m] for s in items), Decimal(0)) for m in methods}
    return {"day": day, "branch_id": branch_id, "scope": "all_staff" if see_all else "mine",
            "cash_in_hand": totals["cash"], "total": sum(totals.values(), Decimal(0)), "by_method": totals,
            "staff": items}
