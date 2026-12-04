"""POS / inventory (feature `pos`, OFF by default): sell supplements, water, shakes and merchandise at the
desk with a GST receipt, keep stock per branch, see low stock and margins."""
import html
from datetime import date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import brand
from app.core.audit import audit
from app.core.deps import TenantContext, require
from app.core.errors import bad_request
from app.core.sequences import next_seq
from app.models import Branch, Member, Product, Sale, SaleItem, StockMove

router = APIRouter(prefix="/pos", tags=["pos & inventory"])
TWO = Decimal("0.01")
CATEGORIES = "^(supplements|drinks|snacks|merchandise|accessories|services|other)$"
METHODS = "^(cash|upi|card|online)$"


def _default_branch(ctx: TenantContext, branch_id: int | None) -> int:
    bid = branch_id or ctx.branch_id or ctx.db.scalar(
        select(Branch.id).where(Branch.org_id == ctx.org_id).order_by(Branch.id).limit(1))
    ctx.owned(Branch, bid)
    return bid


def stock_levels(db: Session, org_id: int, branch_id: int | None = None) -> dict[int, int]:
    stmt = select(StockMove.product_id, func.sum(StockMove.qty)).where(StockMove.org_id == org_id)
    if branch_id:
        stmt = stmt.where(StockMove.branch_id == branch_id)
    return {pid: int(q or 0) for pid, q in db.execute(stmt.group_by(StockMove.product_id))}


# ======================= Products & stock =======================
class ProductIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    category: str = Field("other", pattern=CATEGORIES)
    sku: str | None = Field(None, max_length=40)
    price: Decimal = Field(gt=0)
    cost: Decimal = Field(Decimal(0), ge=0)
    track_stock: bool = True
    low_stock_at: int = Field(5, ge=0, le=10000)
    opening_stock: int = Field(0, ge=0, le=100000)
    branch_id: int | None = None


class ProductPatch(BaseModel):
    name: str | None = Field(None, min_length=2, max_length=120)
    category: str | None = Field(None, pattern=CATEGORIES)
    sku: str | None = Field(None, max_length=40)
    price: Decimal | None = Field(None, gt=0)
    cost: Decimal | None = Field(None, ge=0)
    track_stock: bool | None = None
    low_stock_at: int | None = Field(None, ge=0, le=10000)
    is_active: bool | None = None


def product_out(p: Product, stock: dict | None = None) -> dict:
    qty = (stock or {}).get(p.id, 0)
    return {"id": p.id, "name": p.name, "category": p.category, "sku": p.sku, "price": p.price, "cost": p.cost,
            "margin": p.price - p.cost, "track_stock": p.track_stock, "low_stock_at": p.low_stock_at,
            "stock": qty if p.track_stock else None, "low_stock": p.track_stock and qty <= p.low_stock_at,
            "is_active": p.is_active}


@router.get("/products")
def list_products(branch_id: int | None = None, include_inactive: bool = False, q: str | None = None,
                  ctx: TenantContext = Depends(require("branches.read", "pos"))):
    bid = _default_branch(ctx, branch_id)
    stmt = select(Product).where(Product.org_id == ctx.org_id)
    if not include_inactive:
        stmt = stmt.where(Product.is_active.is_(True))
    if q:
        stmt = stmt.where(func.lower(Product.name).like(f"%{q.lower()}%"))
    stock = stock_levels(ctx.db, ctx.org_id, bid)
    return {"branch_id": bid, "items": [product_out(p, stock) for p in ctx.db.scalars(
        stmt.order_by(Product.category, Product.name))]}


@router.post("/products", status_code=201)
def create_product(body: ProductIn, ctx: TenantContext = Depends(require("pos.manage", "pos"))):
    data = body.model_dump(exclude={"opening_stock", "branch_id"})
    p = Product(org_id=ctx.org_id, **data)
    ctx.db.add(p)
    ctx.db.flush()
    bid = _default_branch(ctx, body.branch_id)
    if body.opening_stock and body.track_stock:
        ctx.db.add(StockMove(org_id=ctx.org_id, product_id=p.id, branch_id=bid, qty=body.opening_stock,
                             reason="purchase", unit_cost=body.cost, notes="Opening stock", created_by=ctx.user.id))
    ctx.db.commit()
    return product_out(p, stock_levels(ctx.db, ctx.org_id, bid))


@router.patch("/products/{product_id}")
def update_product(product_id: int, body: ProductPatch, ctx: TenantContext = Depends(require("pos.manage", "pos"))):
    p = ctx.owned(Product, product_id)
    for k, v in body.model_dump(exclude_unset=True).items():
        if v is not None or k == "sku":
            setattr(p, k, v)
    ctx.db.commit()
    return product_out(p, stock_levels(ctx.db, ctx.org_id, _default_branch(ctx, None)))


class StockIn(BaseModel):
    qty: int = Field(description="+ to add (purchase), - to remove (damaged/expired) when reason=adjust")
    reason: str = Field("purchase", pattern="^(purchase|adjust)$")
    unit_cost: Decimal | None = Field(None, ge=0)
    branch_id: int | None = None
    notes: str = Field("", max_length=300)


@router.post("/products/{product_id}/stock", status_code=201)
def add_stock(product_id: int, body: StockIn, ctx: TenantContext = Depends(require("pos.manage", "pos"))):
    p = ctx.owned(Product, product_id)
    if not p.track_stock:
        raise bad_request("Stock isn't tracked for this product")
    if body.qty == 0 or (body.reason == "purchase" and body.qty < 0):
        raise bad_request("Enter a quantity (purchases must be positive)")
    bid = _default_branch(ctx, body.branch_id)
    current = stock_levels(ctx.db, ctx.org_id, bid).get(p.id, 0)
    if current + body.qty < 0:
        raise bad_request(f"Only {current} in stock")
    ctx.db.add(StockMove(org_id=ctx.org_id, product_id=p.id, branch_id=bid, qty=body.qty, reason=body.reason,
                         unit_cost=body.unit_cost, notes=body.notes, created_by=ctx.user.id))
    if body.reason == "purchase" and body.unit_cost is not None:
        p.cost = body.unit_cost
    audit(ctx.db, "pos.stock", user_id=ctx.user.id, org_id=ctx.org_id, entity="product", entity_id=p.id,
          qty=body.qty, reason=body.reason)
    ctx.db.commit()
    return product_out(p, stock_levels(ctx.db, ctx.org_id, bid))


@router.get("/products/{product_id}/stock-history")
def stock_history(product_id: int, limit: int = Query(100, ge=1, le=500),
                  ctx: TenantContext = Depends(require("pos.manage", "pos"))):
    p = ctx.owned(Product, product_id)
    rows = ctx.db.scalars(select(StockMove).where(StockMove.product_id == p.id, ctx.branch_filter(StockMove.branch_id))
                          .order_by(StockMove.id.desc()).limit(limit))
    return [{"id": m.id, "branch_id": m.branch_id, "qty": m.qty, "reason": m.reason, "unit_cost": m.unit_cost,
             "sale_id": m.sale_id, "notes": m.notes, "at": m.created_at} for m in rows]


# ======================= Sales =======================
class LineIn(BaseModel):
    product_id: int
    qty: int = Field(ge=1, le=1000)


class SaleIn(BaseModel):
    items: list[LineIn] = Field(min_length=1, max_length=50)
    member_id: int | None = None
    customer_name: str = Field("", max_length=120)
    method: str = Field("cash", pattern=METHODS)
    discount: Decimal = Field(Decimal(0), ge=0)
    branch_id: int | None = None


def sale_out(s: Sale) -> dict:
    return {"id": s.id, "invoice_no": s.invoice_no, "branch_id": s.branch_id, "member_id": s.member_id,
            "customer_name": s.customer_name, "subtotal": s.subtotal, "discount": s.discount, "total": s.total,
            "tax_amount": s.tax_amount, "method": s.method, "status": s.status, "void_reason": s.void_reason,
            "sold_at": s.sold_at, "recorded_by": s.recorded_by,
            "items": [{"product_id": i.product_id, "name": i.name, "qty": i.qty, "unit_price": i.unit_price,
                       "amount": i.amount} for i in s.items]}


@router.post("/sales", status_code=201)
def create_sale(body: SaleIn, ctx: TenantContext = Depends(require("pos.sell", "pos"))):
    bid = _default_branch(ctx, body.branch_id)
    db = ctx.db
    member = ctx.owned(Member, body.member_id) if body.member_id else None
    qty_by_product: dict[int, int] = {}
    for line in body.items:
        qty_by_product[line.product_id] = qty_by_product.get(line.product_id, 0) + line.qty
    products = {p.id: p for p in db.scalars(select(Product).where(
        Product.id.in_(qty_by_product), Product.org_id == ctx.org_id).with_for_update())}  # lock: no overselling
    missing = set(qty_by_product) - set(products)
    if missing:
        raise bad_request("Product not found")
    stock = stock_levels(db, ctx.org_id, bid)
    for pid, qty in qty_by_product.items():
        p = products[pid]
        if not p.is_active:
            raise bad_request(f"{p.name} is no longer sold")
        if p.track_stock and stock.get(pid, 0) < qty:
            raise bad_request(f"Only {stock.get(pid, 0)} {p.name} left in stock")
    subtotal = sum((products[pid].price * q for pid, q in qty_by_product.items()), Decimal(0))
    if body.discount > subtotal:
        raise bad_request("Discount is more than the bill")
    total = subtotal - body.discount
    org = ctx.org
    seq = next_seq(db, ctx.org_id, "invoice_seq")
    rate = Decimal(org.tax_percent or 0)
    tax = (total * rate / (100 + rate)).quantize(TWO, ROUND_HALF_UP) if rate else Decimal(0)
    sale = Sale(org_id=ctx.org_id, branch_id=bid, member_id=member.id if member else None,
                customer_name=body.customer_name or (member.full_name if member else "Walk-in"),
                invoice_no=f"{org.slug[:6].upper()}-{date.today():%y%m}-{seq:05d}", subtotal=subtotal,
                discount=body.discount, total=total, tax_amount=tax, method=body.method, recorded_by=ctx.user.id)
    sale.items = [SaleItem(product_id=pid, name=products[pid].name, qty=q, unit_price=products[pid].price,
                           unit_cost=products[pid].cost, amount=products[pid].price * q)
                  for pid, q in qty_by_product.items()]
    db.add(sale)
    db.flush()
    for pid, q in qty_by_product.items():
        if products[pid].track_stock:
            db.add(StockMove(org_id=ctx.org_id, product_id=pid, branch_id=bid, qty=-q, reason="sale",
                             sale_id=sale.id, created_by=ctx.user.id))
    audit(db, "pos.sale", user_id=ctx.user.id, org_id=ctx.org_id, entity="sale", entity_id=sale.id,
          total=str(total), method=body.method)
    db.commit()
    return sale_out(sale)


class VoidIn(BaseModel):
    reason: str = Field(min_length=3, max_length=300)


@router.post("/sales/{sale_id}/void")
def void_sale(sale_id: int, body: VoidIn, ctx: TenantContext = Depends(require("payments.void", "pos"))):
    """Cancel a bill (wrong entry or item returned): stock goes back, revenue drops, invoice shows VOID."""
    s = ctx.owned(Sale, sale_id)
    if s.status == "void":
        raise bad_request("Sale is already void")
    s.status, s.void_reason = "void", body.reason
    for i in s.items:
        p = ctx.db.get(Product, i.product_id)
        if p and p.track_stock:
            ctx.db.add(StockMove(org_id=ctx.org_id, product_id=i.product_id, branch_id=s.branch_id, qty=i.qty,
                                 reason="void", sale_id=s.id, created_by=ctx.user.id))
    audit(ctx.db, "pos.void", user_id=ctx.user.id, org_id=ctx.org_id, entity="sale", entity_id=s.id,
          total=str(s.total), reason=body.reason)
    ctx.db.commit()
    return sale_out(s)


@router.get("/sales")
def list_sales(day: date | None = None, branch_id: int | None = None, limit: int = Query(200, ge=1, le=1000),
               ctx: TenantContext = Depends(require("pos.sell", "pos"))):
    day = day or date.today()
    start = datetime.combine(day, time.min)
    stmt = select(Sale).where(Sale.org_id == ctx.org_id, ctx.branch_filter(Sale.branch_id),
                              Sale.sold_at >= start, Sale.sold_at < start + timedelta(days=1))
    if branch_id:
        stmt = stmt.where(Sale.branch_id == branch_id)
    rows = list(ctx.db.scalars(stmt.order_by(Sale.sold_at.desc()).limit(limit)))
    paid = [s for s in rows if s.status == "paid"]
    return {"day": day, "count": len(paid), "total": sum((s.total for s in paid), Decimal(0)),
            "items": [sale_out(s) for s in rows]}


@router.get("/sales/{sale_id}/receipt", response_class=HTMLResponse)
def sale_receipt(sale_id: int, ctx: TenantContext = Depends(require("pos.sell", "pos"))):
    s = ctx.owned(Sale, sale_id)
    b, org, e = ctx.db.get(Branch, s.branch_id), ctx.org, html.escape
    rows = "".join(f"<tr><td>{e(i.name)} × {i.qty}</td><td>₹{i.amount}</td></tr>" for i in s.items)
    if s.discount:
        rows += f"<tr><td>Discount</td><td>-₹{s.discount}</td></tr>"
    gst = f"<p>GSTIN: {e(org.gstin)}</p>" if org.gstin else ""
    tax = f"<p>Includes GST ₹{s.tax_amount}</p>" if s.tax_amount else ""
    void = f'<p style="color:#dc2626;font-weight:700;font-size:20px">VOID — {e(s.void_reason)}</p>' \
        if s.status == "void" else ""
    return f"""<!doctype html><html><head><meta charset="utf-8"><title>{e(s.invoice_no)}</title>
<style>body{{font-family:system-ui,sans-serif;max-width:420px;margin:24px auto;color:#0f172a}}
table{{width:100%;border-collapse:collapse}}td{{padding:6px;border-bottom:1px solid #e2e8f0}}
td:last-child{{text-align:right}}.muted{{color:#64748b}}@media print{{button{{display:none}}}}</style></head><body>
{brand.receipt_header(ctx.db, org, ctx.features)}<h2>{e(org.name)}</h2><p class="muted">{e(b.name)} • {e(b.area)}</p>{gst}
<h3>Bill {e(s.invoice_no)}</h3><p>{s.sold_at:%d %b %Y %I:%M %p}<br>Customer: {e(s.customer_name)}</p>
<table>{rows}<tr><td><b>Total ({e(s.method.upper())})</b></td><td><b>₹{s.total}</b></td></tr></table>
{tax}{void}{brand.receipt_footer(ctx.features)}<button onclick="window.print()">Print / Save PDF</button></body></html>"""


# ======================= Summary =======================
@router.get("/summary")
def pos_summary(date_from: date | None = None, date_to: date | None = None, branch_id: int | None = None,
                ctx: TenantContext = Depends(require("reports.read", "pos"))):
    date_to = date_to or date.today()
    date_from = date_from or date_to.replace(day=1)
    bid = _default_branch(ctx, branch_id) if (branch_id or ctx.branch_id) else None
    conds = [Sale.org_id == ctx.org_id, Sale.status == "paid", Sale.sold_at >= datetime.combine(date_from, time.min),
             Sale.sold_at < datetime.combine(date_to + timedelta(days=1), time.min)]
    if bid:
        conds.append(Sale.branch_id == bid)
    total, bills, discount = ctx.db.execute(select(func.coalesce(func.sum(Sale.total), 0), func.count(),
                                                   func.coalesce(func.sum(Sale.discount), 0)).where(*conds)).one()
    top = ctx.db.execute(select(SaleItem.product_id, SaleItem.name, func.sum(SaleItem.qty), func.sum(SaleItem.amount),
                                func.sum(SaleItem.unit_cost * SaleItem.qty))
                         .join(Sale, Sale.id == SaleItem.sale_id).where(*conds)
                         .group_by(SaleItem.product_id, SaleItem.name).order_by(func.sum(SaleItem.amount).desc())).all()
    cost = sum((c or 0 for *_, c in top), Decimal(0))
    stock = stock_levels(ctx.db, ctx.org_id, bid)
    low = [product_out(p, stock) for p in ctx.db.scalars(select(Product).where(
        Product.org_id == ctx.org_id, Product.is_active.is_(True), Product.track_stock.is_(True)))
        if stock.get(p.id, 0) <= p.low_stock_at]
    return {"from": date_from, "to": date_to, "sales_total": total, "bills": bills, "discounts": discount,
            "cost_of_goods": cost, "gross_profit": Decimal(total) - cost,
            "top_products": [{"product_id": pid, "name": n, "qty": int(q), "sales": a} for pid, n, q, a, _ in top[:10]],
            "low_stock": low}


def shop_sales_total(db: Session, org_id: int, start: datetime, end: datetime, branch_id: int | None = None):
    """Used by P&L and the cash summary."""
    conds = [Sale.org_id == org_id, Sale.status == "paid", Sale.sold_at >= start, Sale.sold_at < end]
    if branch_id:
        conds.append(Sale.branch_id == branch_id)
    return db.scalar(select(func.coalesce(func.sum(Sale.total), 0)).where(*conds)) or Decimal(0)

