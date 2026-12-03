"""Expenses & profit/loss (feature `expenses`), advanced reports (`reports_advanced`) and Excel exports
(`data_export`). Expenses and advanced reports are OFF by default; Manima enables them per gym."""
import io
from datetime import date, datetime, timedelta
from decimal import Decimal

from dateutil.relativedelta import relativedelta
from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import aliased

from app.core.codes import member_display_id
from app.core.audit import audit
from app.core.utils import sheet_safe
from app.core.deps import TenantContext, require
from app.core.errors import bad_request
from app.models import (
    Attendance, Branch, Expense, Member, MemberSubscription, MembershipPlan, Payment, SubscriptionStatus, User,
)

router = APIRouter(tags=["finance & reports"])
CATEGORIES = ["rent", "salary", "electricity", "water", "equipment", "maintenance", "marketing", "supplies",
              "software", "taxes", "other"]
CAT_PATTERN = "^(" + "|".join(CATEGORIES) + ")$"
METHOD_PATTERN = "^(cash|upi|card|bank|online|cheque)$"


def _start(d: date) -> datetime:
    return datetime.combine(d, datetime.min.time())


def _branch_scope(ctx: TenantContext, branch_id: int | None):
    if branch_id:
        ctx.owned(Branch, branch_id)
    return branch_id or ctx.branch_id


def _month(value: str | None) -> date:
    if not value:
        return date.today().replace(day=1)
    try:
        return datetime.strptime(value, "%Y-%m").date()
    except ValueError:
        raise bad_request("month must look like 2026-12")


# ======================= Expenses =======================
class ExpenseIn(BaseModel):
    category: str = Field(pattern=CAT_PATTERN)
    amount: Decimal = Field(gt=0, le=Decimal("10000000"))
    spent_on: date | None = None
    branch_id: int | None = None
    method: str = Field("cash", pattern=METHOD_PATTERN)
    vendor: str = Field("", max_length=120)
    notes: str = Field("", max_length=1000)


class ExpensePatch(BaseModel):
    category: str | None = Field(None, pattern=CAT_PATTERN)
    amount: Decimal | None = Field(None, gt=0, le=Decimal("10000000"))
    spent_on: date | None = None
    method: str | None = Field(None, pattern=METHOD_PATTERN)
    vendor: str | None = Field(None, max_length=120)
    notes: str | None = Field(None, max_length=1000)


def expense_out(e: Expense) -> dict:
    return {"id": e.id, "branch_id": e.branch_id, "category": e.category, "amount": e.amount,
            "spent_on": e.spent_on, "method": e.method, "vendor": e.vendor, "notes": e.notes,
            "recorded_by": e.recorded_by, "created_at": e.created_at}


@router.get("/expenses/categories")
def expense_categories(ctx: TenantContext = Depends(require("reports.read", "expenses"))):
    return CATEGORIES


@router.get("/expenses")
def list_expenses(month: str | None = None, category: str | None = Query(None, pattern=CAT_PATTERN),
                  branch_id: int | None = None, ctx: TenantContext = Depends(require("reports.read", "expenses"))):
    m = _month(month)
    scope = _branch_scope(ctx, branch_id)
    conds = [Expense.org_id == ctx.org_id, Expense.spent_on >= m, Expense.spent_on < m + relativedelta(months=1)]
    if scope:
        conds.append(Expense.branch_id == scope)
    if category:
        conds.append(Expense.category == category)
    rows = list(ctx.db.scalars(select(Expense).where(*conds).order_by(Expense.spent_on.desc(), Expense.id.desc())))
    return {"month": f"{m:%Y-%m}", "total": sum((e.amount for e in rows), Decimal(0)),
            "items": [expense_out(e) for e in rows]}


@router.post("/expenses", status_code=201)
def add_expense(body: ExpenseIn, ctx: TenantContext = Depends(require("expenses.write", "expenses"))):
    branch_id = body.branch_id or ctx.branch_id or ctx.db.scalar(
        select(Branch.id).where(Branch.org_id == ctx.org_id).order_by(Branch.id).limit(1))
    ctx.owned(Branch, branch_id)
    spent_on = body.spent_on or date.today()
    if spent_on > date.today():
        raise bad_request("Expense date can't be in the future")
    e = Expense(org_id=ctx.org_id, branch_id=branch_id, category=body.category, amount=body.amount,
                spent_on=spent_on, method=body.method, vendor=body.vendor, notes=body.notes,
                recorded_by=ctx.user.id)
    ctx.db.add(e)
    ctx.db.flush()
    audit(ctx.db, "expense.create", user_id=ctx.user.id, org_id=ctx.org_id, entity="expense", entity_id=e.id,
          amount=str(e.amount), category=e.category)
    ctx.db.commit()
    return expense_out(e)


@router.patch("/expenses/{expense_id}")
def edit_expense(expense_id: int, body: ExpensePatch,
                 ctx: TenantContext = Depends(require("expenses.write", "expenses"))):
    e = ctx.owned(Expense, expense_id)
    data = body.model_dump(exclude_unset=True)
    if data.get("spent_on") and data["spent_on"] > date.today():
        raise bad_request("Expense date can't be in the future")
    for k, v in data.items():
        if v is not None:
            setattr(e, k, v)
    audit(ctx.db, "expense.update", user_id=ctx.user.id, org_id=ctx.org_id, entity="expense", entity_id=e.id,
          changes={k: str(v) for k, v in data.items()})
    ctx.db.commit()
    return expense_out(e)


@router.delete("/expenses/{expense_id}")
def delete_expense(expense_id: int, ctx: TenantContext = Depends(require("expenses.write", "expenses"))):
    e = ctx.owned(Expense, expense_id)
    audit(ctx.db, "expense.delete", user_id=ctx.user.id, org_id=ctx.org_id, entity="expense", entity_id=e.id,
          amount=str(e.amount), category=e.category)
    ctx.db.delete(e)
    ctx.db.commit()
    return {"ok": True}


@router.get("/reports/pnl")
def profit_and_loss(month: str | None = None, branch_id: int | None = None, months: int = Query(6, ge=1, le=24),
                    ctx: TenantContext = Depends(require("reports.read", "expenses"))):
    """Collections (after voids/refunds) minus expenses, for one month plus a trend of past months."""
    m = _month(month)
    scope = _branch_scope(ctx, branch_id)
    first = m - relativedelta(months=months - 1)
    end = m + relativedelta(months=1)
    pay = [Payment.org_id == ctx.org_id, Payment.paid_at >= _start(first), Payment.paid_at < _start(end)]
    exp = [Expense.org_id == ctx.org_id, Expense.spent_on >= first, Expense.spent_on < end]
    if scope:
        pay.append(Payment.branch_id == scope)
        exp.append(Expense.branch_id == scope)
    pmonth = func.to_char(Payment.paid_at, "YYYY-MM")
    emonth = func.to_char(Expense.spent_on, "YYYY-MM")
    revenue = dict(ctx.db.execute(select(pmonth, func.sum(Payment.net_amount)).where(*pay).group_by(pmonth)).all())
    gst = dict(ctx.db.execute(select(pmonth, func.sum(Payment.tax_amount)).where(*pay, Payment.status != "void")
                              .group_by(pmonth)).all())
    spent = dict(ctx.db.execute(select(emonth, func.sum(Expense.amount)).where(*exp).group_by(emonth)).all())
    if "pos" in ctx.features:  # shop sales count as revenue too
        from app.models import Sale
        smonth = func.to_char(Sale.sold_at, "YYYY-MM")
        sconds = [Sale.org_id == ctx.org_id, Sale.status == "paid", Sale.sold_at >= _start(first),
                  Sale.sold_at < _start(end)] + ([Sale.branch_id == scope] if scope else [])
        shop = dict(ctx.db.execute(select(smonth, func.sum(Sale.total)).where(*sconds).group_by(smonth)).all())
    else:
        shop = {}
    key = f"{m:%Y-%m}"
    by_cat = ctx.db.execute(select(Expense.category, func.sum(Expense.amount)).where(
        *exp, Expense.spent_on >= m).group_by(Expense.category).order_by(func.sum(Expense.amount).desc())).all()
    trend = []
    for i in range(months):
        k = f"{first + relativedelta(months=i):%Y-%m}"
        ms, sh = Decimal(revenue.get(k) or 0), Decimal(shop.get(k) or 0)
        r, x = ms + sh, Decimal(spent.get(k) or 0)
        trend.append({"month": k, "revenue": r, "membership_revenue": ms, "shop_sales": sh, "expenses": x,
                      "profit": r - x})
    cur = trend[-1]
    return {
        "month": key, "branch_id": scope, "revenue": cur["revenue"], "membership_revenue": cur["membership_revenue"],
        "shop_sales": cur["shop_sales"], "gst_included": Decimal(gst.get(key) or 0),
        "expenses": cur["expenses"], "profit": cur["profit"],
        "margin_percent": round(cur["profit"] * 100 / cur["revenue"], 1) if cur["revenue"] else None,
        "expenses_by_category": [{"category": c, "amount": a} for c, a in by_cat], "trend": trend,
    }


# ======================= Advanced reports =======================
@router.get("/reports/revenue")
def revenue_report(date_from: date | None = None, date_to: date | None = None,
                   group: str = Query("day", pattern="^(day|week|month)$"), branch_id: int | None = None,
                   ctx: TenantContext = Depends(require("reports.read", "reports_advanced"))):
    date_to = date_to or date.today()
    date_from = date_from or date_to - timedelta(days=29)
    if date_from > date_to or (date_to - date_from).days > 731:
        raise bad_request("Pick a range of up to 2 years")
    scope = _branch_scope(ctx, branch_id)
    conds = [Payment.org_id == ctx.org_id, Payment.paid_at >= _start(date_from),
             Payment.paid_at < _start(date_to + timedelta(days=1)), Payment.status != "void"]
    if scope:
        conds.append(Payment.branch_id == scope)
    bucket = func.date_trunc(group, Payment.paid_at)
    rows = ctx.db.execute(select(bucket.label("b"), Payment.method, func.sum(Payment.net_amount), func.count())
                          .where(*conds).group_by("b", Payment.method).order_by("b")).all()
    series: dict = {}
    for b, method, amt, cnt in rows:
        s = series.setdefault(b.date(), {"period": b.date(), "total": Decimal(0), "payments": 0, "by_method": {}})
        s["total"] += amt or 0
        s["payments"] += cnt
        s["by_method"][method.value] = s["by_method"].get(method.value, Decimal(0)) + (amt or 0)
    total = sum((s["total"] for s in series.values()), Decimal(0))
    methods: dict = {}
    for s in series.values():
        for k, v in s["by_method"].items():
            methods[k] = methods.get(k, Decimal(0)) + v
    return {"from": date_from, "to": date_to, "group": group, "total": total, "by_method": methods,
            "series": list(series.values())}


@router.get("/reports/renewals")
def renewal_report(months: int = Query(6, ge=1, le=24), grace_days: int = Query(15, ge=0, le=60),
                   branch_id: int | None = None,
                   ctx: TenantContext = Depends(require("reports.read", "reports_advanced"))):
    """Of the memberships that ended each month, how many renewed within `grace_days` of ending."""
    scope = _branch_scope(ctx, branch_id)
    first = date.today().replace(day=1) - relativedelta(months=months - 1)
    nxt = aliased(MemberSubscription)
    renewed = select(nxt.id).where(
        nxt.member_id == MemberSubscription.member_id, nxt.id != MemberSubscription.id,
        nxt.status != SubscriptionStatus.cancelled,
        nxt.start_date > MemberSubscription.start_date,
        nxt.start_date <= MemberSubscription.end_date + grace_days + 1).exists()
    conds = [MemberSubscription.org_id == ctx.org_id, MemberSubscription.end_date >= first,
             MemberSubscription.end_date < date.today(), MemberSubscription.status != SubscriptionStatus.cancelled]
    if scope:
        conds.append(MemberSubscription.branch_id == scope)
    month = func.to_char(MemberSubscription.end_date, "YYYY-MM")
    rows = ctx.db.execute(select(month.label("m"), func.count(), func.count().filter(renewed))
                          .where(*conds).group_by("m").order_by("m")).all()
    out = [{"month": m, "ended": e, "renewed": r, "lost": e - r,
            "renewal_rate": round(r * 100 / e, 1) if e else None} for m, e, r in rows]
    ended, ren = sum(x["ended"] for x in out), sum(x["renewed"] for x in out)
    return {"grace_days": grace_days, "overall_rate": round(ren * 100 / ended, 1) if ended else None,
            "months": out}


@router.get("/reports/plans")
def plan_sales(date_from: date | None = None, date_to: date | None = None, branch_id: int | None = None,
               ctx: TenantContext = Depends(require("reports.read", "reports_advanced"))):
    date_to = date_to or date.today()
    date_from = date_from or date_to.replace(day=1)
    scope = _branch_scope(ctx, branch_id)
    conds = [MemberSubscription.org_id == ctx.org_id, MemberSubscription.created_at >= _start(date_from),
             MemberSubscription.created_at < _start(date_to + timedelta(days=1)),
             MemberSubscription.status != SubscriptionStatus.cancelled]
    if scope:
        conds.append(MemberSubscription.branch_id == scope)
    rows = ctx.db.execute(select(MembershipPlan.id, MembershipPlan.name, func.count(),
                                 func.sum(MemberSubscription.price - MemberSubscription.discount),
                                 func.sum(MemberSubscription.discount), func.sum(MemberSubscription.amount_paid))
                          .join(MembershipPlan, MembershipPlan.id == MemberSubscription.plan_id)
                          .where(*conds).group_by(MembershipPlan.id, MembershipPlan.name)
                          .order_by(func.count().desc())).all()
    return {"from": date_from, "to": date_to, "plans": [
        {"plan_id": pid, "plan": name, "sold": n, "value": v or 0, "discounts": d or 0, "collected": c or 0,
         "pending": (v or 0) - (c or 0)} for pid, name, n, v, d, c in rows]}


@router.get("/reports/attendance")
def attendance_report(date_from: date | None = None, date_to: date | None = None, branch_id: int | None = None,
                      ctx: TenantContext = Depends(require("reports.read", "reports_advanced"))):
    date_to = date_to or date.today()
    date_from = date_from or date_to - timedelta(days=29)
    if date_from > date_to or (date_to - date_from).days > 366:
        raise bad_request("Pick a range of up to 1 year")
    scope = _branch_scope(ctx, branch_id)
    conds = [Attendance.org_id == ctx.org_id, Attendance.member_id.is_not(None),
             Attendance.check_in_at >= _start(date_from), Attendance.check_in_at < _start(date_to + timedelta(days=1))]
    if scope:
        conds.append(Attendance.branch_id == scope)
    day = func.date(Attendance.check_in_at)
    daily = ctx.db.execute(select(day.label("d"), func.count(), func.count(func.distinct(Attendance.member_id)))
                           .where(*conds).group_by("d").order_by("d")).all()
    weekday = ctx.db.execute(select(func.extract("isodow", Attendance.check_in_at).label("w"), func.count())
                             .where(*conds).group_by("w").order_by("w")).all()
    hours = ctx.db.execute(select(func.extract("hour", Attendance.check_in_at).label("h"), func.count())
                           .where(*conds).group_by("h").order_by("h")).all()
    unique = ctx.db.scalar(select(func.count(func.distinct(Attendance.member_id))).where(*conds)) or 0
    visits = sum(c for _, c, _ in daily)
    top = ctx.db.execute(select(Member.id, Member.full_name, Member.member_code, func.count().label("n"))
                         .join(Attendance, Attendance.member_id == Member.id).where(*conds)
                         .group_by(Member.id).order_by(func.count().desc()).limit(10)).all()
    names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    return {
        "from": date_from, "to": date_to, "visits": visits, "unique_members": unique,
        "avg_visits_per_member": round(visits / unique, 1) if unique else 0,
        "daily": [{"date": d, "visits": v, "members": u} for d, v, u in daily],
        "by_weekday": [{"day": names[int(w) - 1], "visits": c} for w, c in weekday],
        "by_hour": [{"hour": int(h), "visits": c} for h, c in hours],
        "most_regular": [{"member_id": i, "name": n, "member_code": code, "visits": c} for i, n, code, c in top],
    }


# ======================= Excel exports =======================
def _xlsx(title: str, header: list[str], rows: list[list]) -> Response:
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
        ws.column_dimensions[ws.cell(1, i + 1).column_letter].width = max(12, len(h) + 4)
    ws.freeze_panes = "A2"
    buf = io.BytesIO()
    wb.save(buf)
    return Response(buf.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{title.lower()}-{date.today()}.xlsx"'})


@router.get("/exports/members.xlsx")
def export_members(ctx: TenantContext = Depends(require("reports.read", "data_export"))):
    """Whole member list with phones: owners, managers and accountants only (not front desk or trainers),
    so a departing desk employee can't walk away with every member's number in one click."""
    from app.modules.members import current_subscription
    branches = {b.id: b.name for b in ctx.db.scalars(select(Branch).where(Branch.org_id == ctx.org_id))}
    rows = []
    for m in ctx.db.scalars(select(Member).where(Member.org_id == ctx.org_id, ctx.branch_filter(Member.home_branch_id))
                            .order_by(Member.id)):
        s = current_subscription(ctx.db, m.id)
        rows.append([member_display_id(ctx.org.gym_code, m.member_code), m.full_name, m.phone, m.email or "", m.gender or "", m.dob, m.joined_on,
                     branches.get(m.home_branch_id, ""), s.plan.name if s else "", s.start_date if s else None,
                     s.end_date if s else None, s.status.value if s else "none", float(s.amount_due) if s else 0])
    audit(ctx.db, "export.members", user_id=ctx.user.id, org_id=ctx.org_id, rows=len(rows))
    ctx.db.commit()
    return _xlsx("Members", ["Member ID", "Name", "Phone", "Email", "Gender", "Date of birth", "Joined", "Branch", "Plan",
                             "Start", "End", "Status", "Due"], rows)


@router.get("/exports/payments.xlsx")
def export_payments(date_from: date | None = None, date_to: date | None = None,
                    ctx: TenantContext = Depends(require("payments.read", "data_export"))):
    date_to = date_to or date.today()
    date_from = date_from or date_to.replace(day=1)
    branches = {b.id: b.name for b in ctx.db.scalars(select(Branch).where(Branch.org_id == ctx.org_id))}
    q = (select(Payment, Member.member_code, Member.full_name, User.full_name)
         .join(Member, Member.id == Payment.member_id).outerjoin(User, User.id == Payment.recorded_by)
         .where(Payment.org_id == ctx.org_id, ctx.branch_filter(Payment.branch_id),
                Payment.paid_at >= _start(date_from), Payment.paid_at < _start(date_to + timedelta(days=1)))
         .order_by(Payment.paid_at))
    rows = [[p.invoice_no, p.paid_at.replace(tzinfo=None), code, name, branches.get(p.branch_id, ""), p.method.value,
             float(p.amount), float(p.tax_amount), float(p.refunded_amount), float(p.net_amount), p.status,
             p.reference or "", staff or "Online"] for p, code, name, staff in ctx.db.execute(q)]
    audit(ctx.db, "export.payments", user_id=ctx.user.id, org_id=ctx.org_id, rows=len(rows))
    ctx.db.commit()
    return _xlsx("Payments", ["Invoice", "Date", "Member code", "Member", "Branch", "Method", "Amount", "GST incl.",
                              "Refunded", "Net", "Status", "Reference", "Recorded by"], rows)
