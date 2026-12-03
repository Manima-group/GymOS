"use client";
import { AnimatePresence, motion } from "framer-motion";
import { AlertTriangle, BarChart3, Minus, Package, PackagePlus, Pencil, Plus, Receipt, Search, ShoppingBag, ShoppingCart, Trash2, Undo2 } from "lucide-react";
import { useState } from "react";
import { MemberPicker, type PickedMember } from "@/components/member-picker";
import { Locked, PageHeader } from "@/components/shell";
import { Tabs } from "@/components/tabs";
import { toast } from "@/components/toast";
import {
  AffixInput, Badge, Button, Card, ChoiceCards, Empty, ErrorBox, Field, Input, Modal, Select, Spinner, Stat, Table, Td, Toggle, cx, useLoad, useSubmit,
} from "@/components/ui";
import { api, fmtTime, inr, openAuthed } from "@/lib/api";
import { useSession } from "@/lib/session";

type Product = { id: number; name: string; category: string; sku: string | null; price: number; cost: number; margin: number;
  track_stock: boolean; low_stock_at: number; stock: number | null; low_stock: boolean; is_active: boolean };
type Sale = { id: number; invoice_no: string; customer_name: string; subtotal: number; discount: number; total: number; method: string;
  status: string; void_reason: string | null; sold_at: string; items: { name: string; qty: number; unit_price: number; amount: number }[] };

const CAT: Record<string, string> = { supplements: "Supplements", drinks: "Drinks", snacks: "Snacks", merchandise: "Merchandise",
  accessories: "Accessories", services: "Services", other: "Other" };
const CAT_EMOJI: Record<string, string> = { supplements: "💪", drinks: "🥤", snacks: "🍫", merchandise: "👕", accessories: "🧤", services: "🧖", other: "📦" };

export default function Shop() {
  const { has, org } = useSession();
  const role = org?.role ?? "";
  const canManage = ["owner", "manager"].includes(role);
  const canReport = ["owner", "manager", "accountant"].includes(role);
  const [tab, setTab] = useState<"sell" | "products" | "sales">("sell");
  const products = useLoad<{ items: Product[] }>(() => api("/pos/products", { params: { include_inactive: canManage } }), [canManage]);
  if (!has("pos")) return <Locked feature="pos" />;
  const tabs = [
    { key: "sell" as const, label: "Sell", icon: ShoppingCart },
    ...(canManage ? [{ key: "products" as const, label: "Products & stock", icon: Package, count: products.data?.items.filter((p) => p.is_active && p.low_stock).length || undefined }] : []),
    { key: "sales" as const, label: "Sales", icon: Receipt },
  ];
  return (
    <>
      <PageHeader title="Shop" subtitle="Sell protein, water bottles, t-shirts and more at the desk. Stock goes down by itself." />
      <Tabs id="shop" value={tab} onChange={setTab} tabs={tabs} />
      {tab === "sell" && <Sell products={products.data?.items.filter((p) => p.is_active) ?? null} loading={products.loading} onSold={products.reload} goProducts={canManage ? () => setTab("products") : undefined} />}
      {tab === "products" && <Products list={products.data?.items ?? null} reload={products.reload} />}
      {tab === "sales" && <Sales canReport={canReport} canVoid={["owner", "manager", "accountant"].includes(role)} onVoid={products.reload} />}
    </>
  );
}

function Sell({ products, loading, onSold, goProducts }: { products: Product[] | null; loading: boolean; onSold: () => void; goProducts?: () => void }) {
  const [q, setQ] = useState("");
  const [cat, setCat] = useState("");
  const [cart, setCart] = useState<Record<number, number>>({});
  const [member, setMember] = useState<PickedMember | null>(null);
  const [method, setMethod] = useState("cash");
  const [discount, setDiscount] = useState("");
  const { busy, error, run } = useSubmit();
  if (loading && !products) return <Spinner />;
  if (!products?.length) return (
    <Empty icon={ShoppingBag} title="Nothing to sell yet" action={goProducts && <Button onClick={goProducts}><Plus className="h-4 w-4" />Add products</Button>}>
      Add the things you sell at the desk with their price. Then sell them here in a few taps.
    </Empty>
  );
  const byId = Object.fromEntries(products.map((p) => [p.id, p]));
  const lines = Object.entries(cart).filter(([id, n]) => n > 0 && byId[Number(id)]).map(([id, n]) => ({ p: byId[Number(id)], qty: n }));
  const subtotal = lines.reduce((s, l) => s + Number(l.p.price) * l.qty, 0);
  const total = Math.max(0, subtotal - Number(discount || 0));
  const add = (p: Product, d = 1) => {
    const next = Math.max(0, (cart[p.id] ?? 0) + d);
    if (p.track_stock && p.stock !== null && next > p.stock) { toast.error("Not enough stock", `Only ${p.stock} ${p.name} left`); return; }
    setCart({ ...cart, [p.id]: next });
  };
  const shown = products.filter((p) => (!cat || p.category === cat) && (!q || p.name.toLowerCase().includes(q.toLowerCase())));
  const cats = [...new Set(products.map((p) => p.category))];

  return (
    <div className="grid gap-6 lg:grid-cols-[1fr_22rem]">
      <div>
        <div className="mb-4 flex flex-wrap gap-2">
          <div className="relative min-w-48 flex-1"><Search className="absolute left-3.5 top-3.5 h-4 w-4 text-slate-400" /><Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search products" className="pl-10" aria-label="Search products" /></div>
          <div className="flex flex-wrap gap-1.5">
            {["", ...cats].map((c) => (
              <button key={c || "all"} onClick={() => setCat(c)} className={cx("h-11 rounded-xl px-3.5 text-sm font-semibold ring-1 transition", cat === c ? "bg-slate-900 text-white ring-slate-900" : "bg-white text-slate-600 ring-slate-200 hover:ring-slate-300")}>
                {c ? `${CAT_EMOJI[c] ?? ""} ${CAT[c] ?? c}` : "All"}
              </button>
            ))}
          </div>
        </div>
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-4">
          {shown.map((p) => {
            const out = p.track_stock && (p.stock ?? 0) <= 0;
            return (
              <motion.button key={p.id} whileTap={{ scale: 0.96 }} disabled={out} onClick={() => add(p)}
                className={cx("relative rounded-2xl bg-white p-4 text-left shadow-soft ring-1 transition", cart[p.id] ? "ring-2 ring-brand-500" : "ring-slate-200/70 hover:ring-brand-300", out && "cursor-not-allowed opacity-50")}>
                <div className="text-2xl">{CAT_EMOJI[p.category] ?? "📦"}</div>
                <div className="mt-2 line-clamp-2 text-sm font-semibold">{p.name}</div>
                <div className="mt-1 font-display text-lg font-bold">{inr(p.price)}</div>
                <div className={cx("text-xs", p.low_stock ? "text-amber-600" : "text-slate-400")}>{p.track_stock ? (out ? "Out of stock" : `${p.stock} in stock`) : "Always available"}</div>
                <AnimatePresence>{!!cart[p.id] && (
                  <motion.span initial={{ scale: 0 }} animate={{ scale: 1 }} exit={{ scale: 0 }} className="absolute right-3 top-3 grid h-7 min-w-7 place-items-center rounded-full bg-brand-500 px-1.5 text-xs font-bold text-white">{cart[p.id]}</motion.span>
                )}</AnimatePresence>
              </motion.button>
            );
          })}
        </div>
      </div>

      <Card title="Bill" className="h-fit lg:sticky lg:top-6">
        {!lines.length ? <p className="py-6 text-center text-sm text-slate-500">Tap a product to add it to the bill.</p> : (
          <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); run(async () => {
            const sale = await api<Sale>("/pos/sales", { body: { items: lines.map((l) => ({ product_id: l.p.id, qty: l.qty })), member_id: member?.id ?? null,
              customer_name: member?.full_name ?? "", method, discount: Number(discount || 0) } });
            toast.success(`Sold for ${inr(sale.total)}`, `Bill ${sale.invoice_no}`);
            setCart({}); setMember(null); setDiscount(""); setMethod("cash"); onSold();
          }); }}>
            <ul className="divide-y divide-slate-100">
              <AnimatePresence initial={false}>
                {lines.map(({ p, qty }) => (
                  <motion.li key={p.id} layout initial={{ opacity: 0, x: 10 }} animate={{ opacity: 1, x: 0 }} exit={{ opacity: 0, x: -10 }} className="flex items-center gap-2 py-2.5">
                    <div className="min-w-0 flex-1"><div className="truncate text-sm font-medium">{p.name}</div><div className="text-xs text-slate-500">{inr(p.price)} each</div></div>
                    <div className="flex items-center gap-1">
                      <button type="button" aria-label="Less" onClick={() => add(p, -1)} className="grid h-7 w-7 place-items-center rounded-lg bg-slate-100 hover:bg-slate-200"><Minus className="h-3.5 w-3.5" /></button>
                      <span className="w-6 text-center text-sm font-bold">{qty}</span>
                      <button type="button" aria-label="More" onClick={() => add(p)} className="grid h-7 w-7 place-items-center rounded-lg bg-slate-100 hover:bg-slate-200"><Plus className="h-3.5 w-3.5" /></button>
                    </div>
                    <div className="w-20 text-right text-sm font-semibold">{inr(Number(p.price) * qty)}</div>
                  </motion.li>
                ))}
              </AnimatePresence>
            </ul>
            <Field label="Member" optional><MemberPicker value={member} onChange={setMember} placeholder="Walk-in, or search member" /></Field>
            <Field label="Paid by"><ChoiceCards value={method} onChange={setMethod} columns={4} options={[{ value: "cash", label: "Cash" }, { value: "upi", label: "UPI" }, { value: "card", label: "Card" }, { value: "online", label: "Online" }]} /></Field>
            <Field label="Discount" optional><AffixInput prefix="₹" type="number" min={0} max={subtotal} value={discount} onChange={(e) => setDiscount(e.target.value)} placeholder="0" /></Field>
            <div className="space-y-1 rounded-2xl bg-slate-50 p-4 text-sm">
              <div className="flex justify-between text-slate-500"><span>Items</span><span>{inr(subtotal)}</span></div>
              {Number(discount) > 0 && <div className="flex justify-between text-slate-500"><span>Discount</span><span>−{inr(discount)}</span></div>}
              <div className="flex justify-between pt-1 font-display text-xl font-bold"><span>Total</span><span>{inr(total)}</span></div>
            </div>
            <ErrorBox error={error} />
            <div className="flex gap-2">
              <Button type="button" variant="ghost" onClick={() => setCart({})}>Clear</Button>
              <Button className="flex-1" size="lg" loading={busy}>Take {inr(total)}</Button>
            </div>
          </form>
        )}
      </Card>
    </div>
  );
}

function Products({ list, reload }: { list: Product[] | null; reload: () => void }) {
  const [edit, setEdit] = useState<Partial<Product> & { opening_stock?: number } | null>(null);
  const [stock, setStock] = useState<Product | null>(null);
  const fresh = { category: "supplements", track_stock: true, low_stock_at: 5, opening_stock: 0 };
  if (!list) return <Spinner />;
  const low = list.filter((p) => p.is_active && p.low_stock);
  return (
    <>
      <div className="mb-4 flex justify-end"><Button onClick={() => setEdit(fresh)}><Plus className="h-4 w-4" />Add product</Button></div>
      {low.length > 0 && (
        <div className="mb-4 flex items-start gap-3 rounded-2xl bg-amber-50 p-4 text-sm text-amber-900 ring-1 ring-amber-200">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" /><div><b>Running low:</b> {low.map((p) => `${p.name} (${p.stock})`).join(", ")}</div>
        </div>
      )}
      <Card>
        {list.length ? (
          <Table head={["Product", "Price", "Profit each", "In stock", ""]}>
            {list.map((p) => (
              <tr key={p.id} className={p.is_active ? "" : "opacity-50"}>
                <Td><div className="font-semibold">{CAT_EMOJI[p.category]} {p.name}</div><div className="text-xs text-slate-500">{CAT[p.category] ?? p.category}{p.sku ? ` · ${p.sku}` : ""}{!p.is_active && " · hidden"}</div></Td>
                <Td className="font-semibold">{inr(p.price)}</Td>
                <Td className="text-emerald-700">{Number(p.cost) > 0 ? inr(p.margin) : "—"}</Td>
                <Td>{p.track_stock ? <Badge tone={p.low_stock ? "amber" : "green"}>{p.stock}</Badge> : <span className="text-xs text-slate-400">Not counted</span>}</Td>
                <Td><div className="flex justify-end gap-1">
                  {p.track_stock && <Button size="sm" variant="soft" onClick={() => setStock(p)}><PackagePlus className="h-4 w-4" />Stock</Button>}
                  <Button size="sm" variant="ghost" aria-label="Edit" onClick={() => setEdit(p)}><Pencil className="h-4 w-4" /></Button>
                  <Button size="sm" variant="ghost" onClick={() => api(`/pos/products/${p.id}`, { method: "PATCH", body: { is_active: !p.is_active } }).then(reload)}>{p.is_active ? "Hide" : "Show"}</Button>
                </div></Td>
              </tr>
            ))}
          </Table>
        ) : <Empty icon={Package} title="No products yet" action={<Button onClick={() => setEdit(fresh)}><Plus className="h-4 w-4" />Add your first product</Button>}>For example: Whey protein 1 kg for ₹2,800, or a water bottle for ₹20.</Empty>}
      </Card>
      <ProductForm value={edit} onClose={() => setEdit(null)} onDone={() => { setEdit(null); reload(); }} />
      <StockForm product={stock} onClose={() => setStock(null)} onDone={() => { setStock(null); reload(); }} />
    </>
  );
}

function ProductForm({ value, onClose, onDone }: { value: (Partial<Product> & { opening_stock?: number }) | null; onClose: () => void; onDone: () => void }) {
  const [f, setF] = useState<Partial<Product> & { opening_stock?: number }>({});
  const [key, setKey] = useState<unknown>(null);
  if (value !== key) { setKey(value); setF(value ?? {}); }
  const { busy, error, run } = useSubmit();
  return (
    <Modal open={!!value} onClose={onClose} title={f.id ? "Edit product" : "Add product"}>
      <form className="grid gap-4 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); run(async () => {
        const body = { name: f.name, category: f.category, sku: f.sku || null, price: Number(f.price), cost: Number(f.cost || 0), track_stock: !!f.track_stock, low_stock_at: Number(f.low_stock_at ?? 5) };
        if (f.id) await api(`/pos/products/${f.id}`, { method: "PATCH", body });
        else await api("/pos/products", { body: { ...body, opening_stock: Number(f.opening_stock || 0) } });
        toast.success("Product saved"); onDone();
      }); }}>
        <div className="sm:col-span-2"><Field label="Name"><Input value={f.name ?? ""} onChange={(e) => setF({ ...f, name: e.target.value })} required minLength={2} placeholder="Whey protein 1 kg" /></Field></div>
        <Field label="Type"><Select value={f.category ?? "other"} onChange={(e) => setF({ ...f, category: e.target.value })}>{Object.entries(CAT).map(([k, l]) => <option key={k} value={k}>{CAT_EMOJI[k]} {l}</option>)}</Select></Field>
        <Field label="Barcode / code" optional><Input value={f.sku ?? ""} onChange={(e) => setF({ ...f, sku: e.target.value })} /></Field>
        <Field label="Selling price"><AffixInput prefix="₹" type="number" min={1} step="0.01" value={f.price ?? ""} onChange={(e) => setF({ ...f, price: e.target.value as unknown as number })} required /></Field>
        <Field label="Your cost" optional hint="To see your profit"><AffixInput prefix="₹" type="number" min={0} step="0.01" value={f.cost ?? ""} onChange={(e) => setF({ ...f, cost: e.target.value as unknown as number })} /></Field>
        <div className="space-y-4 rounded-2xl bg-slate-50 p-4 sm:col-span-2">
          <Toggle checked={!!f.track_stock} onChange={(v) => setF({ ...f, track_stock: v })} label="Count stock" description="Turn off for services like steam bath or locker rent" />
          {f.track_stock && (
            <div className="grid gap-4 sm:grid-cols-2">
              {!f.id && <Field label="How many do you have now?"><Input type="number" min={0} value={f.opening_stock ?? 0} onChange={(e) => setF({ ...f, opening_stock: Number(e.target.value) })} /></Field>}
              <Field label="Warn me when below"><Input type="number" min={0} value={f.low_stock_at ?? 5} onChange={(e) => setF({ ...f, low_stock_at: Number(e.target.value) })} /></Field>
            </div>
          )}
        </div>
        <div className="space-y-3 sm:col-span-2"><ErrorBox error={error} /><Button className="w-full" loading={busy}>Save product</Button></div>
      </form>
    </Modal>
  );
}

function StockForm({ product, onClose, onDone }: { product: Product | null; onClose: () => void; onDone: () => void }) {
  const [mode, setMode] = useState<"purchase" | "remove">("purchase");
  const [qty, setQty] = useState("");
  const [cost, setCost] = useState("");
  const [notes, setNotes] = useState("");
  const { busy, error, run } = useSubmit();
  const close = () => { setQty(""); setCost(""); setNotes(""); setMode("purchase"); onClose(); };
  return (
    <Modal open={!!product} onClose={close} title={product?.name ?? ""} subtitle={product ? `${product.stock} in stock now` : undefined}>
      <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); run(async () => {
        const n = Number(qty);
        await api(`/pos/products/${product!.id}/stock`, { body: mode === "purchase"
          ? { qty: n, reason: "purchase", unit_cost: cost ? Number(cost) : null, notes } : { qty: -n, reason: "adjust", notes } });
        toast.success(mode === "purchase" ? `Added ${n} to stock` : `Removed ${n} from stock`); setQty(""); setCost(""); setNotes(""); onDone();
      }); }}>
        <ChoiceCards value={mode} onChange={setMode} options={[{ value: "purchase", label: "New stock came", description: "You bought more" }, { value: "remove", label: "Remove", description: "Damaged, expired or lost" }]} />
        <Field label="How many?"><Input type="number" min={1} max={mode === "remove" ? product?.stock ?? undefined : undefined} value={qty} onChange={(e) => setQty(e.target.value)} required /></Field>
        {mode === "purchase" && <Field label="Cost of each" optional><AffixInput prefix="₹" type="number" min={0} step="0.01" value={cost} onChange={(e) => setCost(e.target.value)} /></Field>}
        <Field label="Note" optional><Input value={notes} onChange={(e) => setNotes(e.target.value)} placeholder={mode === "purchase" ? "From Sai Distributors" : "Box damaged"} /></Field>
        <ErrorBox error={error} /><Button className="w-full" loading={busy}>Save</Button>
      </form>
    </Modal>
  );
}

function Sales({ canReport, canVoid, onVoid }: { canReport: boolean; canVoid: boolean; onVoid: () => void }) {
  const [day, setDay] = useState(new Date().toLocaleDateString("en-CA"));
  const sales = useLoad<{ count: number; total: number; items: Sale[] }>(() => api("/pos/sales", { params: { day } }), [day]);
  const sum = useLoad<{ sales_total: number; bills: number; gross_profit: number; top_products: { name: string; qty: number; sales: number }[] } | null>(
    () => (canReport ? api("/pos/summary", { params: { date_from: day.slice(0, 8) + "01", date_to: day } }) : Promise.resolve(null)), [day, canReport]);
  const [voiding, setVoiding] = useState<Sale | null>(null);
  const [reason, setReason] = useState("");
  const { busy, error, run } = useSubmit();
  return (
    <>
      <div className="mb-5 flex flex-wrap items-center gap-3">
        <Input type="date" aria-label="Day" value={day} max={new Date().toLocaleDateString("en-CA")} onChange={(e) => setDay(e.target.value)} className="w-44" />
      </div>
      <div className="mb-5 grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Stat label="Sold this day" tone="brand" value={inr(sales.data?.total ?? 0)} icon={<ShoppingBag className="h-4 w-4" />} hint={`${sales.data?.count ?? 0} bills`} />
        {sum.data && <>
          <Stat label="This month so far" value={inr(sum.data.sales_total)} hint={`${sum.data.bills} bills`} icon={<BarChart3 className="h-4 w-4" />} />
          <Stat label="Profit this month" tone="green" value={inr(sum.data.gross_profit)} hint="Selling price minus your cost" />
          <Stat label="Best seller" value={sum.data.top_products[0]?.name ?? "—"} hint={sum.data.top_products[0] ? `${sum.data.top_products[0].qty} sold` : undefined} />
        </>}
      </div>
      <Card>
        {sales.loading && !sales.data ? <Spinner /> : sales.data?.items.length ? (
          <Table head={["Bill", "Time", "Items", "Paid by", "Total", ""]}>
            {sales.data.items.map((s) => (
              <tr key={s.id} className={s.status === "void" ? "opacity-50" : ""}>
                <Td className="font-mono text-xs">{s.invoice_no}</Td><Td>{fmtTime(s.sold_at)}</Td>
                <Td><div className="max-w-64 truncate">{s.items.map((i) => `${i.qty}× ${i.name}`).join(", ")}</div>{s.customer_name && <div className="text-xs text-slate-500">{s.customer_name}</div>}</Td>
                <Td className="uppercase">{s.method}</Td>
                <Td><span className={cx("font-semibold", s.status === "void" && "line-through")}>{inr(s.total)}</span>{s.status === "void" && <div><Badge tone="red">Cancelled</Badge></div>}</Td>
                <Td><div className="flex justify-end gap-1">
                  <Button size="sm" variant="ghost" aria-label="Receipt" title="Receipt" onClick={() => openAuthed(`/pos/sales/${s.id}/receipt`)}><Receipt className="h-4 w-4" /></Button>
                  {canVoid && s.status === "paid" && <Button size="sm" variant="ghost" onClick={() => setVoiding(s)}><Undo2 className="h-4 w-4" />Cancel</Button>}
                </div></Td>
              </tr>
            ))}
          </Table>
        ) : <Empty icon={Receipt} title="No sales on this day">Bills from the Sell tab show up here.</Empty>}
      </Card>
      <Modal open={!!voiding} onClose={() => setVoiding(null)} title="Cancel this bill?" subtitle="The items go back into stock and the money comes off today's total.">
        {voiding && (
          <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); run(async () => {
            await api(`/pos/sales/${voiding.id}/void`, { body: { reason } });
            toast.success("Bill cancelled", voiding.invoice_no); setVoiding(null); setReason(""); sales.reload(); sum.reload(); onVoid();
          }); }}>
            <div className="flex items-center justify-between rounded-2xl bg-slate-50 p-4 text-sm"><span className="font-mono text-xs text-slate-500">{voiding.invoice_no}</span><span className="font-display text-lg font-bold">{inr(voiding.total)}</span></div>
            <Field label="Reason"><Input value={reason} onChange={(e) => setReason(e.target.value)} required minLength={3} placeholder="Customer returned it" /></Field>
            <ErrorBox error={error} />
            <div className="flex justify-end gap-2"><Button type="button" variant="ghost" onClick={() => setVoiding(null)}>Keep it</Button><Button variant="danger" loading={busy}><Trash2 className="h-4 w-4" />Cancel bill</Button></div>
          </form>
        )}
      </Modal>
    </>
  );
}
