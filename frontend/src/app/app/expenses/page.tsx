"use client";
import { motion } from "framer-motion";
import { Pencil, PiggyBank, Plus, Trash2, TrendingDown, TrendingUp, Wallet } from "lucide-react";
import { useState } from "react";
import { CountUp } from "@/components/motion";
import { Locked, PageHeader } from "@/components/shell";
import { toast } from "@/components/toast";
import {
  AffixInput, Badge, Button, Card, Empty, ErrorBox, Field, Input, Modal, Select, Spinner, Stat, Table, Td, cx, useLoad, useSubmit,
} from "@/components/ui";
import { api, fmtDate, inr } from "@/lib/api";
import { useSession } from "@/lib/session";

type E = { id: number; category: string; amount: number; spent_on: string; method: string; vendor: string; notes: string };
type Pnl = { revenue: number; expenses: number; profit: number; margin_percent: number | null; gst_included: number;
  expenses_by_category: { category: string; amount: number }[]; trend: { month: string; revenue: number; expenses: number; profit: number }[] };

const LABEL: Record<string, string> = { rent: "Rent", salary: "Salaries", electricity: "Electricity", water: "Water", equipment: "Equipment",
  maintenance: "Repairs & maintenance", marketing: "Marketing", supplies: "Supplies", software: "Software", taxes: "Taxes", other: "Other" };
const monthName = (m: string) => new Date(m + "-01").toLocaleDateString("en-IN", { month: "short", year: "2-digit" });

export default function Expenses() {
  const { has } = useSession();
  const [month, setMonth] = useState(new Date().toLocaleDateString("en-CA").slice(0, 7));
  const pnl = useLoad<Pnl>(() => api("/reports/pnl", { params: { month, months: 6 } }), [month]);
  const list = useLoad<{ total: number; items: E[] }>(() => api("/expenses", { params: { month } }), [month]);
  const [edit, setEdit] = useState<Partial<E> | null>(null);
  if (!has("expenses")) return <Locked feature="expenses" />;
  const reload = () => { list.reload(); pnl.reload(); };
  const p = pnl.data;
  const maxBar = Math.max(1, ...(p?.trend ?? []).flatMap((t) => [Number(t.revenue), Number(t.expenses)]));

  return (
    <>
      <PageHeader title="Expenses & profit" subtitle="Write down what you spend. We subtract it from what you collected so you see your real profit."
        action={<>
          <Input type="month" aria-label="Month" value={month} onChange={(e) => setMonth(e.target.value)} className="w-44" />
          <Button onClick={() => setEdit({ category: "rent", method: "cash", spent_on: new Date().toLocaleDateString("en-CA") })}><Plus className="h-4 w-4" />Add expense</Button>
        </>} />
      {p && (
        <div className="mb-6 grid grid-cols-1 gap-4 sm:grid-cols-3">
          <Stat label="Collected" tone="green" value={<CountUp value={Number(p.revenue)} format={(n) => inr(Math.round(n))} />} hint="After cancellations and refunds" icon={<TrendingUp className="h-4 w-4" />} />
          <Stat label="Spent" tone="red" value={<CountUp value={Number(p.expenses)} format={(n) => inr(Math.round(n))} />} icon={<TrendingDown className="h-4 w-4" />} />
          <Stat label={Number(p.profit) >= 0 ? "Profit" : "Loss"} tone={Number(p.profit) >= 0 ? "brand" : "red"}
            value={<CountUp value={Math.abs(Number(p.profit))} format={(n) => inr(Math.round(n))} />}
            hint={p.margin_percent !== null && Number(p.profit) >= 0 ? `You keep ${p.margin_percent}% of what you collected` : Number(p.profit) < 0 ? "You spent more than you collected" : undefined} icon={<PiggyBank className="h-4 w-4" />} />
        </div>
      )}
      <div className="grid gap-6 lg:grid-cols-3">
        <Card title="Last 6 months" subtitle="Collected vs spent" className="lg:col-span-2">
          {pnl.loading && !p ? <Spinner /> : p && (
            <div>
              <div className="flex h-48 items-end gap-3">
                {p.trend.map((t, i) => (
                  <div key={t.month} className="flex h-full flex-1 flex-col justify-end gap-1">
                    <div className="flex flex-1 items-end justify-center gap-1">
                      <motion.div title={`Collected ${inr(t.revenue)}`} className="w-1/2 max-w-6 rounded-t-md bg-emerald-500" initial={{ height: 0 }} animate={{ height: `${(Number(t.revenue) / maxBar) * 100}%` }} transition={{ duration: 0.6, delay: i * 0.05 }} />
                      <motion.div title={`Spent ${inr(t.expenses)}`} className="w-1/2 max-w-6 rounded-t-md bg-red-400" initial={{ height: 0 }} animate={{ height: `${(Number(t.expenses) / maxBar) * 100}%` }} transition={{ duration: 0.6, delay: i * 0.05 + 0.1 }} />
                    </div>
                    <div className={cx("text-center text-xs", t.month === month ? "font-bold text-slate-900" : "text-slate-400")}>{monthName(t.month)}</div>
                  </div>
                ))}
              </div>
              <div className="mt-4 flex gap-4 text-xs text-slate-500">
                <span className="inline-flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-sm bg-emerald-500" />Collected</span>
                <span className="inline-flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-sm bg-red-400" />Spent</span>
              </div>
            </div>
          )}
        </Card>
        <Card title="Where the money went">
          {p?.expenses_by_category.length ? (
            <ul className="space-y-3">
              {p.expenses_by_category.map((c) => (
                <li key={c.category}>
                  <div className="mb-1 flex justify-between text-sm"><span>{LABEL[c.category] ?? c.category}</span><span className="font-semibold">{inr(c.amount)}</span></div>
                  <div className="h-1.5 overflow-hidden rounded-full bg-slate-100">
                    <motion.div className="h-full rounded-full bg-brand-500" initial={{ width: 0 }} animate={{ width: `${(Number(c.amount) / Math.max(1, Number(p.expenses))) * 100}%` }} transition={{ duration: 0.7 }} />
                  </div>
                </li>
              ))}
            </ul>
          ) : <p className="text-sm text-slate-500">No expenses this month yet.</p>}
        </Card>
      </div>
      <Card title="Expenses this month" className="mt-6" action={list.data && <Badge tone="red">{inr(list.data.total)}</Badge>}>
        {list.loading && !list.data ? <Spinner /> : list.data?.items.length ? (
          <Table head={["Date", "What", "Paid to", "How", "Amount", ""]}>
            {list.data.items.map((e) => (
              <tr key={e.id}>
                <Td>{fmtDate(e.spent_on)}</Td><Td className="font-medium">{LABEL[e.category] ?? e.category}{e.notes && <div className="text-xs font-normal text-slate-500">{e.notes}</div>}</Td>
                <Td>{e.vendor || "—"}</Td><Td className="uppercase">{e.method}</Td><Td className="font-semibold">{inr(e.amount)}</Td>
                <Td><div className="flex justify-end gap-1">
                  <Button size="sm" variant="ghost" aria-label="Edit" onClick={() => setEdit(e)}><Pencil className="h-4 w-4" /></Button>
                  <Button size="sm" variant="ghost" aria-label="Delete" onClick={() => { if (confirm("Delete this expense?")) api(`/expenses/${e.id}`, { method: "DELETE" }).then(() => { toast.success("Expense deleted"); reload(); }); }}><Trash2 className="h-4 w-4" /></Button>
                </div></Td>
              </tr>
            ))}
          </Table>
        ) : <Empty icon={Wallet} title="Nothing spent yet this month" action={<Button onClick={() => setEdit({ category: "rent", method: "cash" })}><Plus className="h-4 w-4" />Add expense</Button>}>Add rent, salaries, electricity and other bills to see your real profit.</Empty>}
      </Card>
      <ExpenseForm value={edit} onClose={() => setEdit(null)} onDone={() => { setEdit(null); reload(); }} />
    </>
  );
}

function ExpenseForm({ value, onClose, onDone }: { value: Partial<E> | null; onClose: () => void; onDone: () => void }) {
  const [f, setF] = useState<Partial<E>>({});
  const [key, setKey] = useState<unknown>(null);
  if (value !== key) { setKey(value); setF(value ?? {}); }
  const { busy, error, run } = useSubmit();
  return (
    <Modal open={!!value} onClose={onClose} title={f.id ? "Edit expense" : "Add expense"}>
      <form className="grid gap-4 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); run(async () => {
        const body = { category: f.category, amount: Number(f.amount), spent_on: f.spent_on || undefined, method: f.method, vendor: f.vendor ?? "", notes: f.notes ?? "" };
        if (f.id) await api(`/expenses/${f.id}`, { method: "PATCH", body }); else await api("/expenses", { body });
        toast.success(f.id ? "Expense updated" : "Expense added"); onDone();
      }); }}>
        <Field label="What was it for?">
          <Select value={f.category ?? "rent"} onChange={(e) => setF({ ...f, category: e.target.value })}>
            {Object.entries(LABEL).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </Select>
        </Field>
        <Field label="Amount"><AffixInput prefix="₹" type="number" min={1} step="0.01" value={f.amount ?? ""} onChange={(e) => setF({ ...f, amount: e.target.value as unknown as number })} required /></Field>
        <Field label="Date"><Input type="date" max={new Date().toLocaleDateString("en-CA")} value={f.spent_on ?? ""} onChange={(e) => setF({ ...f, spent_on: e.target.value })} /></Field>
        <Field label="Paid by">
          <Select value={f.method ?? "cash"} onChange={(e) => setF({ ...f, method: e.target.value })}>
            {["cash", "upi", "card", "bank", "cheque"].map((m) => <option key={m} value={m}>{m.toUpperCase()}</option>)}
          </Select>
        </Field>
        <Field label="Paid to" optional><Input value={f.vendor ?? ""} onChange={(e) => setF({ ...f, vendor: e.target.value })} placeholder="Landlord, TSSPDCL…" /></Field>
        <Field label="Note" optional><Input value={f.notes ?? ""} onChange={(e) => setF({ ...f, notes: e.target.value })} /></Field>
        <div className="space-y-3 sm:col-span-2"><ErrorBox error={error} /><Button className="w-full" loading={busy}>Save</Button></div>
      </form>
    </Modal>
  );
}
