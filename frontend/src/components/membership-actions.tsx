"use client";
/** Membership tools: plan change, transfer, extra days, due dates, add-ons, visit meter. All opt-in per gym. */
import { motion } from "framer-motion";
import { ArrowRightLeft, CalendarClock, CalendarPlus, Gift, Plus, Repeat2, Sparkles } from "lucide-react";
import { useMemo, useState, type ReactNode } from "react";
import { MemberPicker, type PickedMember } from "./member-picker";
import type { Addon, Sub } from "./members";
import { toast } from "./toast";
import { Badge, Button, Card, ErrorBox, Field, Input, Modal, Select, cx, useLoad, useSubmit } from "./ui";
import { api, fmtDate, inr } from "@/lib/api";
import { useSession } from "@/lib/session";

export const METHODS = ["cash", "upi", "card", "bank"];
type Plan = { id: number; name: string; price: number; duration_days: number; visit_limit: number | null; admission_fee: number; tax_inclusive: boolean; is_active: boolean };

const addDays = (iso: string, n: number) => { const d = new Date(iso); d.setDate(d.getDate() + n); return d.toISOString().slice(0, 10); };
const todayIso = () => new Date().toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" });

/* ---------------- Small displays ---------------- */
/** "Due 20 Dec" / "Overdue · 3 days" chip for a membership with a balance. */
export function DueChip({ s }: { s: Pick<Sub, "amount_due" | "due_date" | "overdue"> }) {
  if (!(s.amount_due > 0) || !s.due_date) return null;
  if (s.overdue) {
    const days = Math.round((Date.now() - new Date(s.due_date).getTime()) / 86_400_000);
    return <Badge tone="red" dot>Overdue{days > 0 ? ` · ${days}d` : ""}</Badge>;
  }
  return <Badge tone="amber">Due {fmtDate(s.due_date).slice(0, 6)}</Badge>;
}

/** Visit-based plans: a segmented meter of visits used vs left. */
export function VisitsMeter({ s, dark }: { s: Pick<Sub, "visits_allowed" | "visits_used" | "visits_left">; dark?: boolean }) {
  if (!s.visits_allowed) return null;
  const used = s.visits_used ?? 0, total = s.visits_allowed, left = s.visits_left ?? Math.max(0, total - used);
  const pct = Math.min(1, used / total);
  const tone = left === 0 ? "bg-red-500" : left <= Math.max(2, total * 0.2) ? "bg-amber-500" : dark ? "bg-white" : "bg-brand-500";
  return (
    <div>
      <div className={cx("mb-1.5 flex items-baseline justify-between text-sm", dark ? "text-white/80" : "text-slate-600")}>
        <span><b className={cx("font-display text-lg", dark ? "text-white" : "text-slate-900")}>{left}</b> of {total} visits left</span>
        <span className="text-xs">{used} used</span>
      </div>
      <div className={cx("h-2.5 overflow-hidden rounded-full", dark ? "bg-white/15" : "bg-slate-100")}>
        <motion.div className={cx("h-full rounded-full", tone)} initial={{ width: 0 }} animate={{ width: `${pct * 100}%` }} transition={{ duration: 0.8, ease: [0.22, 1, 0.36, 1] }} />
      </div>
    </div>
  );
}

function Summary({ rows }: { rows: [ReactNode, ReactNode, string?][] }) {
  return (
    <dl className="space-y-1.5 rounded-2xl bg-slate-50 p-4 text-sm ring-1 ring-slate-200/70">
      {rows.map(([k, v, cls], i) => (
        <div key={i} className={cx("flex items-center justify-between gap-3", cls)}><dt className="text-slate-600">{k}</dt><dd className="font-semibold tabular-nums">{v}</dd></div>
      ))}
    </dl>
  );
}

/** Amount + method + reference + (when a balance remains) the date it's due. */
export function PaymentFields({ total, paid, setPaid, method, setMethod, due, setDue, reference, setReference }: {
  total: number; paid: string; setPaid: (v: string) => void; method: string; setMethod: (v: string) => void;
  due?: string; setDue?: (v: string) => void; reference?: string; setReference?: (v: string) => void;
}) {
  const { has } = useSession();
  const remaining = Math.max(0, total - Number(paid || 0));
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-4">
        <Field label={`Paid now (of ${inr(total)})`}><Input type="number" min={0} max={total} step="0.01" value={paid} placeholder="0" onChange={(e) => setPaid(e.target.value)} /></Field>
        <Field label="Method"><Select value={method} onChange={(e) => setMethod(e.target.value)}>{METHODS.map((x) => <option key={x} value={x}>{x.toUpperCase()}</option>)}</Select></Field>
      </div>
      <div className="flex flex-wrap gap-2">
        <Button type="button" size="sm" variant="secondary" onClick={() => setPaid(String(total))} disabled={!total}>Paid in full</Button>
        {total > 0 && <Button type="button" size="sm" variant="ghost" onClick={() => setPaid(String(Math.round(total / 2)))}>Half now</Button>}
      </div>
      {setReference && method !== "cash" && <Field label="Reference / UTR" optional><Input value={reference} onChange={(e) => setReference(e.target.value)} /></Field>}
      {setDue && has("dues_tracking") && remaining > 0 && (
        <motion.div initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: "auto" }} className="rounded-2xl bg-amber-50 p-4 ring-1 ring-amber-200">
          <div className="mb-3 flex items-center gap-2 text-sm font-semibold text-amber-900"><CalendarClock className="h-4 w-4" />{inr(remaining)} still to pay. When is it due?</div>
          <div className="flex flex-wrap items-center gap-2">
            {[7, 15, 30].map((n) => (
              <button key={n} type="button" onClick={() => setDue(addDays(todayIso(), n))}
                className={cx("rounded-full px-3 py-1.5 text-xs font-semibold ring-1 transition", due === addDays(todayIso(), n) ? "bg-amber-600 text-white ring-amber-600" : "bg-white text-amber-900 ring-amber-300 hover:bg-amber-100")}>
                In {n} days
              </button>
            ))}
            <Input type="date" min={todayIso()} value={due} onChange={(e) => setDue(e.target.value)} className="h-9 w-40 bg-white" aria-label="Due date" />
          </div>
          <p className="mt-2 text-xs text-amber-800">The member gets a reminder 2 days before, and again if it&apos;s missed.</p>
        </motion.div>
      )}
    </div>
  );
}

/* ---------------- Change plan ---------------- */
export function ChangePlanModal({ sub, onClose, onDone }: { sub: Sub | null; onClose: () => void; onDone: () => void }) {
  const open = !!sub;
  const plans = useLoad<Plan[]>(() => (open ? api("/membership-plans") : Promise.resolve([])), [open]);
  const settings = useLoad<{ tax_percent: number }>(() => (open ? api("/settings") : Promise.resolve({ tax_percent: 0 })), [open]);
  const [planId, setPlanId] = useState<number | null>(null);
  const [paid, setPaid] = useState("");
  const [method, setMethod] = useState("cash");
  const [due, setDue] = useState("");
  const { busy, error, run } = useSubmit();
  const credit = sub ? Number(sub.amount_paid) + Number(sub.credit ?? 0) : 0;
  const plan = plans.data?.find((p) => p.id === planId);
  const rate = Number(settings.data?.tax_percent ?? 0);
  const price = plan ? Math.round(Number(plan.price) * (plan.tax_inclusive ? 100 : 100 + rate)) / 100 : 0;
  const toPay = Math.max(0, price - credit);
  const reset = () => { setPlanId(null); setPaid(""); setDue(""); };
  return (
    <Modal open={open} onClose={() => { reset(); onClose(); }} title="Change plan" subtitle="Everything already paid counts towards the new plan. Same start date." wide>
      {sub && (
        <form className="space-y-5" onSubmit={(e) => { e.preventDefault(); run(async () => {
          await api(`/subscriptions/${sub.id}/change-plan`, { body: { plan_id: planId,
            payment: Number(paid) > 0 ? { amount: Number(paid), method } : undefined, balance_due_on: due || undefined } });
          toast.success("Plan changed", plan ? `Now on ${plan.name}` : undefined); reset(); onDone();
        }); }}>
          <div className="grid gap-3 sm:grid-cols-2">
            {plans.data?.filter((p) => p.id !== sub.plan_id).map((p) => {
              const on = p.id === planId, up = Number(p.price) > Number(sub.price);
              return (
                <button key={p.id} type="button" onClick={() => setPlanId(p.id)}
                  className={cx("relative rounded-2xl p-4 text-left transition-all", on ? "bg-brand-50 ring-2 ring-brand-500" : "bg-white ring-1 ring-slate-200 hover:shadow-soft hover:ring-slate-300")}>
                  <div className="flex items-center justify-between gap-2"><span className="font-semibold">{p.name}</span>{up && <Badge tone="green">Upgrade</Badge>}</div>
                  <div className="mt-1 font-display text-xl font-bold">{inr(p.price)}{!p.tax_inclusive && <span className="ml-1 text-xs font-medium text-slate-500">+ GST</span>}</div>
                  <div className="text-xs text-slate-500">{p.duration_days} days{p.visit_limit ? ` · ${p.visit_limit} visits` : ""}</div>
                </button>
              );
            })}
          </div>
          {plan && (
            <motion.div initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} className="space-y-4">
              <Summary rows={[[plan.name, inr(price)], ["Already paid on " + sub.plan_name, `− ${inr(credit)}`], [<b key="t">Left to pay</b>, <b key="v">{inr(toPay)}</b>, "border-t border-slate-200 pt-2"],
                ["Valid", `${fmtDate(sub.start_date)} – ${fmtDate(addDays(sub.start_date, plan.duration_days - 1))}`]]} />
              {credit > price && <p className="text-sm text-red-600">The member has paid more than this plan costs. Refund the difference first, or pick a bigger plan.</p>}
              {toPay > 0 && <PaymentFields total={toPay} paid={paid} setPaid={setPaid} method={method} setMethod={setMethod} due={due} setDue={setDue} />}
            </motion.div>
          )}
          <ErrorBox error={error} />
          <Button className="w-full" size="lg" loading={busy} disabled={!plan || credit > price}><Repeat2 className="h-4 w-4" />Change plan</Button>
        </form>
      )}
    </Modal>
  );
}

/* ---------------- Transfer ---------------- */
export function TransferModal({ sub, onClose, onDone }: { sub: Sub | null; onClose: () => void; onDone: (memberId: number) => void }) {
  const [to, setTo] = useState<PickedMember | null>(null);
  const [fee, setFee] = useState("");
  const [method, setMethod] = useState("cash");
  const [reason, setReason] = useState("");
  const { busy, error, run } = useSubmit();
  return (
    <Modal open={!!sub} onClose={onClose} title="Transfer membership" subtitle="The other member gets the remaining days from today. This membership closes.">
      {sub && (
        <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); run(async () => {
          await api(`/subscriptions/${sub.id}/transfer`, { body: { to_member_id: to!.id, fee: Number(fee || 0), reason,
            payment: Number(fee) > 0 ? { amount: Number(fee), method } : undefined } });
          toast.success("Membership transferred", `${to!.full_name} now has ${sub.plan_name} till ${fmtDate(sub.end_date)}`);
          onDone(to!.id);
        }); }}>
          <Summary rows={[["Plan", sub.plan_name], ["Days left", `${Math.max(0, sub.days_left)} (till ${fmtDate(sub.end_date)})`],
            ...(sub.visits_allowed ? [["Visits left", String(sub.visits_left ?? 0)] as [string, string]] : [])]} />
          <Field label="Transfer to"><MemberPicker value={to} onChange={setTo} /></Field>
          <div className="grid grid-cols-2 gap-4">
            <Field label="Transfer fee" optional hint="Charged to the new member"><Input type="number" min={0} value={fee} placeholder="0" onChange={(e) => setFee(e.target.value)} /></Field>
            {Number(fee) > 0 && <Field label="Paid by"><Select value={method} onChange={(e) => setMethod(e.target.value)}>{METHODS.map((x) => <option key={x} value={x}>{x.toUpperCase()}</option>)}</Select></Field>}
          </div>
          <Field label="Reason" optional><Input value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Moving to another city" /></Field>
          <ErrorBox error={error} />
          <Button className="w-full" size="lg" loading={busy} disabled={!to}><ArrowRightLeft className="h-4 w-4" />Transfer</Button>
        </form>
      )}
    </Modal>
  );
}

/* ---------------- Extra days ---------------- */
const REASONS = ["Gym closed", "Member was unwell", "Referral reward", "Goodwill"];

export function ExtendModal({ sub, onClose, onDone }: { sub: Sub | null; onClose: () => void; onDone: () => void }) {
  const [days, setDays] = useState(7);
  const [reason, setReason] = useState("");
  const { busy, error, run } = useSubmit();
  return (
    <Modal open={!!sub} onClose={onClose} title="Add free days" subtitle="Moves the end date. Nothing to pay.">
      {sub && (
        <form className="space-y-5" onSubmit={(e) => { e.preventDefault(); run(async () => {
          await api(`/subscriptions/${sub.id}/extend`, { body: { days, reason } });
          toast.success(`${days} days added`); setReason(""); onDone();
        }); }}>
          <DayPicker days={days} setDays={setDays} />
          <div className="flex items-center justify-between rounded-2xl bg-emerald-50 p-4 text-sm ring-1 ring-emerald-200">
            <span className="text-emerald-900">New end date</span>
            <span><s className="mr-2 text-slate-400">{fmtDate(sub.end_date)}</s><b className="text-emerald-800">{fmtDate(addDays(sub.end_date, days))}</b></span>
          </div>
          <ReasonField reason={reason} setReason={setReason} />
          <ErrorBox error={error} />
          <Button className="w-full" size="lg" loading={busy} disabled={reason.trim().length < 3}><Gift className="h-4 w-4" />Add {days} days</Button>
        </form>
      )}
    </Modal>
  );
}

function DayPicker({ days, setDays }: { days: number; setDays: (n: number) => void }) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      {[3, 7, 15, 30].map((n) => (
        <button key={n} type="button" onClick={() => setDays(n)}
          className={cx("rounded-xl px-4 py-2 text-sm font-semibold ring-1 transition", days === n ? "bg-brand-500 text-white ring-brand-500 shadow-glow" : "bg-white ring-slate-200 hover:ring-slate-300")}>
          {n} days
        </button>
      ))}
      <Input type="number" min={1} max={365} value={days} onChange={(e) => setDays(Math.max(1, Math.min(365, Number(e.target.value) || 1)))} className="w-24" aria-label="Days" />
    </div>
  );
}

function ReasonField({ reason, setReason }: { reason: string; setReason: (v: string) => void }) {
  return (
    <Field label="Reason" hint="Saved on the membership history">
      <div className="mb-2 flex flex-wrap gap-1.5">
        {REASONS.map((r) => <button key={r} type="button" onClick={() => setReason(r)} className="rounded-full bg-slate-100 px-3 py-1 text-xs font-medium text-slate-700 hover:bg-slate-200">{r}</button>)}
      </div>
      <Input value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Why are you adding days?" required minLength={3} />
    </Field>
  );
}

/** Add days to every running membership, e.g. after the gym was closed. */
export function ExtendAllModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [days, setDays] = useState(3);
  const [reason, setReason] = useState("Gym closed");
  const [sure, setSure] = useState(false);
  const { busy, error, run } = useSubmit();
  return (
    <Modal open={open} onClose={() => { setSure(false); onClose(); }} title="Add days for everyone" subtitle="Every running membership gets the same extra days. Use it after a closure.">
      <form className="space-y-5" onSubmit={(e) => { e.preventDefault(); run(async () => {
        const r = await api("/subscriptions/extend-all", { body: { days, reason } });
        toast.success(`${r.extended} memberships extended`, `${days} days added`); setSure(false); onClose();
      }); }}>
        <DayPicker days={days} setDays={setDays} />
        <ReasonField reason={reason} setReason={setReason} />
        <label className="flex items-start gap-2 rounded-2xl bg-amber-50 p-3 text-sm text-amber-900 ring-1 ring-amber-200">
          <input type="checkbox" className="mt-0.5" checked={sure} onChange={(e) => setSure(e.target.checked)} />
          I understand this changes every running membership and can&apos;t be undone in one step.
        </label>
        <ErrorBox error={error} />
        <Button className="w-full" size="lg" loading={busy} disabled={!sure || reason.trim().length < 3}><CalendarPlus className="h-4 w-4" />Add {days} days to everyone</Button>
      </form>
    </Modal>
  );
}

/* ---------------- Due date ---------------- */
export function DueDateModal({ sub, onClose, onDone }: { sub: Pick<Sub, "id" | "amount_due" | "due_date"> | null; onClose: () => void; onDone: () => void }) {
  const [due, setDue] = useState("");
  const { busy, error, run } = useSubmit();
  return (
    <Modal open={!!sub} onClose={onClose} title="Set due date" subtitle={sub ? `${inr(sub.amount_due)} to collect` : undefined}>
      {sub && (
        <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); run(async () => {
          await api(`/subscriptions/${sub.id}/due-date`, { method: "PUT", body: { balance_due_on: due } });
          toast.success("Due date saved"); setDue(""); onDone();
        }); }}>
          <div className="flex flex-wrap gap-2">
            {[3, 7, 15].map((n) => <Button key={n} type="button" size="sm" variant={due === addDays(todayIso(), n) ? "primary" : "secondary"} onClick={() => setDue(addDays(todayIso(), n))}>In {n} days</Button>)}
          </div>
          <Field label="Due on"><Input type="date" min={todayIso()} value={due || sub.due_date || ""} onChange={(e) => setDue(e.target.value)} required /></Field>
          <ErrorBox error={error} />
          <Button className="w-full" loading={busy} disabled={!due}>Save</Button>
        </form>
      )}
    </Modal>
  );
}

/* ---------------- Add-ons catalogue ---------------- */
export function AddonsCard() {
  const list = useLoad<(Addon & { is_active: boolean })[]>(() => api("/plan-addons", { params: { include_inactive: true } }));
  const [name, setName] = useState("");
  const [price, setPrice] = useState("");
  const { busy, error, run } = useSubmit();
  return (
    <Card title="Add-ons" subtitle="Extras you can sell with any plan, like a locker or towel service.">
      <form className="flex flex-wrap gap-2" onSubmit={(e) => { e.preventDefault(); run(async () => {
        await api("/plan-addons", { body: { name, price: Number(price) } }); setName(""); setPrice(""); list.reload();
      }); }}>
        <Input value={name} onChange={(e) => setName(e.target.value)} placeholder="Locker" required minLength={2} className="min-w-0 flex-1" aria-label="Add-on name" />
        <Input type="number" min={0} value={price} onChange={(e) => setPrice(e.target.value)} placeholder="₹ price" required className="w-28" aria-label="Price" />
        <Button loading={busy}><Plus className="h-4 w-4" />Add</Button>
      </form>
      <div className="mt-2"><ErrorBox error={error} /></div>
      {list.data?.length ? (
        <ul className="mt-3 divide-y divide-slate-100">
          {list.data.map((a) => (
            <li key={a.id} className={cx("flex items-center justify-between py-2.5 text-sm", !a.is_active && "opacity-50")}>
              <span className="font-medium">{a.name}</span>
              <span className="flex items-center gap-3"><span className="tabular-nums">{inr(a.price)}</span>
                <Button size="sm" variant="ghost" onClick={() => api(`/plan-addons/${a.id}`, { method: "PATCH", body: { is_active: !a.is_active } }).then(list.reload)}>{a.is_active ? "Hide" : "Show"}</Button>
              </span>
            </li>
          ))}
        </ul>
      ) : <p className="mt-3 text-sm text-slate-500">No add-ons yet.</p>}
    </Card>
  );
}

/** Add-on checklist for the sell / renew form. */
export function AddonPicker({ value, onChange }: { value: number[]; onChange: (ids: number[]) => void }) {
  const list = useLoad<Addon[]>(() => api("/plan-addons"));
  if (!list.data?.length) return null;
  return (
    <Field label="Add-ons" optional>
      <div className="flex flex-wrap gap-2">
        {list.data.map((a) => {
          const on = value.includes(a.id);
          return (
            <button key={a.id} type="button" onClick={() => onChange(on ? value.filter((x) => x !== a.id) : [...value, a.id])}
              className={cx("flex items-center gap-2 rounded-xl px-3 py-2 text-sm ring-1 transition", on ? "bg-brand-50 font-semibold text-brand-800 ring-brand-400" : "bg-white ring-slate-200 hover:ring-slate-300")}>
              {on ? <Sparkles className="h-3.5 w-3.5 text-brand-600" /> : <Plus className="h-3.5 w-3.5 text-slate-400" />}{a.name}<span className="text-slate-500">{inr(a.price)}</span>
            </button>
          );
        })}
      </div>
    </Field>
  );
}

/** Live price breakdown for selling a plan. Mirrors the server: GST added only for tax-exclusive plans. */
export function useSaleTotal(plan: Plan | undefined, addonIds: number[], waiveAdmission: boolean, firstTime: boolean, discount: number, taxPercent: number) {
  const addons = useLoad<Addon[]>(() => api("/plan-addons").catch(() => []));
  return useMemo(() => {
    if (!plan) return { total: 0, rows: [] as [string, string][] };
    const ad = firstTime && !waiveAdmission ? Number(plan.admission_fee || 0) : 0;
    const extras = (addons.data ?? []).filter((a) => addonIds.includes(a.id));
    let base = Number(plan.price) + ad + extras.reduce((t, a) => t + Number(a.price), 0);
    const rows: [string, string][] = [[plan.name, inr(plan.price)]];
    if (ad) rows.push(["Admission fee", inr(ad)]);
    extras.forEach((a) => rows.push([a.name, inr(a.price)]));
    if (!plan.tax_inclusive && taxPercent) { const tax = Math.round(base * taxPercent) / 100; rows.push([`GST ${taxPercent}%`, inr(tax)]); base += tax; }
    if (discount) rows.push(["Discount", `− ${inr(discount)}`]);
    return { total: Math.max(0, Math.round((base - discount) * 100) / 100), rows };
  }, [plan, addonIds, waiveAdmission, firstTime, discount, taxPercent, addons.data]);
}

export function SaleSummary({ rows, total }: { rows: [string, string][]; total: number }) {
  if (!rows.length) return null;
  return <Summary rows={[...rows, [<b key="t">Total</b>, <b key="v">{inr(total)}</b>, "border-t border-slate-200 pt-2"]]} />;
}

export function NotesList({ notes }: { notes?: string }) {
  if (!notes) return null;
  return <ul className="space-y-1 text-xs text-slate-500">{notes.split("\n").map((n, i) => <li key={i}>• {n}</li>)}</ul>;
}

