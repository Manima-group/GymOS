"use client";
import { useMemo, useState } from "react";
import {
  ArrowRight, Ban, CalendarPlus, Check, CreditCard, Eye, GitBranch, History, LifeBuoy, MessageSquare, Minus, Plus, Receipt,
  RotateCcw, Search, ShieldCheck, Sparkles, Users,
} from "lucide-react";
import {
  Btn, Callout, EmptyState, FormField, Help, Panel, Pill, Segmented, SelectInput, StatusPill, TextInput, Toggle, UsageBar,
  errText, rupees, useFeedback, Dialog,
} from "@/components/admin/kit";
import {
  CREDIT_PACKS, FEATURE_HELP, LIMITS, ROLE, STATUS, STATUS_ORDER, auditSentence, categoryMeta, sortCategories, relDays, statusMeta, timeAgo,
} from "@/components/admin/copy";
import { cx, useLoad } from "@/components/ui";
import { api, auth, fmtDate, fmtTime } from "@/lib/api";
import type { WhiteLabelAdmin } from "./white-label";
import type { ThemeAdmin } from "./appearance";
import { BlockList, MessagingSafetyPanel, type MessagingAdmin } from "./messaging";

/* ---------------- Types ---------------- */
type Attn = { level: "danger" | "warn" | "info"; code: string; text: string };
type Invoice = { id: number; kind: string; amount: number; period_start: string | null; period_end: string | null; credits: number; status: string; paid_at: string };
export type Detail = {
  id: number; name: string; type: string; status: string; plan: string; plan_name: string; billing_cycle: "monthly" | "yearly";
  monthly_value: number; trial_ends_at: string | null; subscription_ends_at: string | null; email: string | null; phone: string | null;
  message_credits: number; usage: Record<string, number>; limits: Record<string, number>; limit_overrides: Record<string, number>;
  owner: { name: string; email: string | null; phone: string | null; last_login_at: string | null } | null;
  attention: Attn[]; created_at: string; went_live_at?: string | null; setup_state?: Record<string, unknown> | null;
  features_enabled: string[]; plan_features: string[]; overrides: { feature: string; enabled: boolean; note: string }[];
  invoices: Invoice[];
  setup?: { live: boolean; went_live_at: string | null; done: number; total: number; required_done: number; required_total: number;
    steps: { key: string; title: string; description: string; required: boolean; done: boolean }[] } | null;
  branches: { id: number; name: string; area: string; code: string; is_active: boolean; members: number }[];
  staff: { name: string; role: string; is_active: boolean; last_login_at: string | null }[];
  theme?: ThemeAdmin;
  white_label?: WhiteLabelAdmin;
  messaging?: MessagingAdmin;
};
export type Feature = { key: string; name: string; category: string; description?: string; is_globally_enabled: boolean };
export type Plan = { id: number; code: string; name: string; price_monthly: number; price_yearly: number; limits: Record<string, number>; features: string[] };
type Ctx = { x: Detail; reload: () => void; features: Feature[]; plans: Plan[]; setTab: (t: string) => void; openPayment: () => void };

const patchGym = (id: number, body: object) => api(`/platform/tenants/${id}`, { org: false, method: "PATCH", body });
const cleanName = (n: string) => n.replace(/\s*\(coming soon\)/i, "");
const soon = (n: string) => /coming soon/i.test(n);
const featureHelp = (f: Feature) => f.description || FEATURE_HELP[f.key] || "";
const isoPlus = (d: string | null, days: number) => {
  const base = d && new Date(d) > new Date() ? new Date(d) : new Date();
  base.setDate(base.getDate() + days);
  return base.toISOString().slice(0, 10);
};

function useAction() {
  const { toast } = useFeedback();
  const [busy, setBusy] = useState<string | null>(null);
  const run = async (key: string, fn: () => Promise<unknown>, ok?: string) => {
    setBusy(key);
    try { await fn(); if (ok) toast(ok); return true; } catch (e) { toast(errText(e), "error"); return false; } finally { setBusy(null); }
  };
  return { busy, run };
}

function Row({ label, children, help }: { label: string; children: React.ReactNode; help?: string }) {
  return (
    <div className="flex items-center justify-between gap-4 py-2.5 text-sm">
      <span className="flex items-center gap-1.5 text-slate-500">{label}{help && <Help text={help} />}</span>
      <span className="text-right font-semibold text-slate-900">{children}</span>
    </div>
  );
}

/* ---------------- Summary ---------------- */
export function SummaryTab({ x, setTab, openPayment }: Ctx) {
  const m = statusMeta(x.status);
  const trial = x.status === "trial";
  const date = trial ? x.trial_ends_at : x.subscription_ends_at;
  const rel = relDays(date);
  const idx = STATUS_ORDER.indexOf(x.status as (typeof STATUS_ORDER)[number]);
  const tiles = [
    { k: "max_members", icon: Users, tab: "limits" },
    { k: "max_branches", icon: GitBranch, tab: "branches" },
    { k: "max_staff", icon: ShieldCheck, tab: "branches" },
  ];
  return (
    <div className="grid gap-6 lg:grid-cols-3">
      <div className="space-y-6 lg:col-span-2">
        {x.setup && !x.setup.live && <SetupPanel s={x.setup} />}
        <Panel title="Where this gym stands">
          <div className="flex flex-wrap items-center gap-3">
            <StatusPill status={x.status} />
            <span className="text-sm text-slate-600">{m.long}</span>
          </div>
          <div className="mt-5 grid grid-cols-4 gap-1.5">
            {STATUS_ORDER.slice(0, 4).map((s, i) => (
              <div key={s}>
                <div className={cx("h-1.5 rounded-full transition", i === idx ? ({ trial: "bg-sky-500", active: "bg-emerald-500", past_due: "bg-amber-500", suspended: "bg-rose-500" } as Record<string, string>)[s] : i < idx ? "bg-slate-300" : "bg-slate-100")} />
                <div className={cx("mt-1.5 text-xs font-semibold", i === idx ? "text-slate-900" : "text-slate-400")}>{STATUS[s].label}</div>
              </div>
            ))}
          </div>
          <div className="mt-5 grid gap-3 sm:grid-cols-2">
            <div className="rounded-xl bg-slate-50 p-4">
              <div className="text-xs font-semibold uppercase tracking-wider text-slate-400">{trial ? "Free trial ends" : "Paid until"}</div>
              <div className={cx("mt-1 text-lg font-bold", rel && rel.days < 0 ? "text-rose-600" : rel && rel.days <= 7 ? "text-amber-700" : "text-slate-900")}>{fmtDate(date)}</div>
              {rel && <div className="text-xs text-slate-500">{rel.text}</div>}
            </div>
            <div className="rounded-xl bg-slate-50 p-4">
              <div className="flex items-center gap-1 text-xs font-semibold uppercase tracking-wider text-slate-400">Worth to Manima <Help text="What this gym pays per month on its current plan. Yearly plans are divided by 12." /></div>
              <div className="mt-1 text-lg font-bold text-slate-900">{rupees(Number(x.monthly_value))}<span className="text-sm font-medium text-slate-400"> / month</span></div>
              <div className="text-xs text-slate-500">{x.plan_name} plan, billed {x.billing_cycle}</div>
            </div>
          </div>
          <div className="mt-5 flex flex-wrap gap-2">
            <Btn size="sm" onClick={openPayment}><CreditCard className="h-4 w-4" />Record payment</Btn>
            <Btn size="sm" variant="secondary" onClick={() => setTab("billing")}>Change plan or status</Btn>
            <Btn size="sm" variant="secondary" onClick={() => setTab("features")}>Turn features on/off</Btn>
          </div>
        </Panel>

        <div className="grid gap-4 sm:grid-cols-3">
          {tiles.map(({ k, icon: Icon, tab }) => {
            const used = x.usage[k] ?? 0, lim = x.limits[k] ?? -1;
            return (
              <button key={k} onClick={() => setTab(tab)} className="group rounded-2xl bg-white p-4 text-left shadow-sm ring-1 ring-slate-200/70 transition hover:-translate-y-0.5 hover:shadow-md">
                <div className="flex items-center justify-between text-[13px] font-medium text-slate-500"><span className="flex items-center gap-1.5"><Icon className="h-4 w-4" />{LIMITS[k].label}</span><ArrowRight className="h-3.5 w-3.5 opacity-0 transition group-hover:opacity-100" /></div>
                <div className="mt-2 text-2xl font-extrabold text-slate-900"><span className="adm-num">{used}</span><span className="text-sm font-medium text-slate-400"> / {lim < 0 ? "no limit" : lim}</span></div>
                <UsageBar used={used} limit={lim} className="mt-3" />
              </button>
            );
          })}
        </div>
        {x.setup?.live && <SetupPanel s={x.setup} />}
      </div>

      <div className="space-y-6">
        <Panel title="Owner">
          {x.owner ? (
            <div className="divide-y divide-slate-100">
              <Row label="Name">{x.owner.name}</Row>
              <Row label="Mobile">{x.owner.phone ? <a className="text-brand-600 hover:underline" href={`tel:${x.owner.phone}`}>{x.owner.phone}</a> : "—"}</Row>
              <Row label="Email">{x.owner.email ? <a className="break-all text-brand-600 hover:underline" href={`mailto:${x.owner.email}`}>{x.owner.email}</a> : "—"}</Row>
              <Row label="Last logged in">{timeAgo(x.owner.last_login_at)}</Row>
            </div>
          ) : <p className="text-sm text-slate-500">No owner account found.</p>}
        </Panel>
        <Panel title="Quick facts">
          <div className="divide-y divide-slate-100">
            <Row label="Type">{x.type === "multi" ? "Many branches" : "One gym"}</Row>
            <Row label="Message credits" help="Used for SMS and WhatsApp reminders. 1 credit = 1 message.">{x.message_credits.toLocaleString("en-IN")}</Row>
            <Row label="Features switched on">{x.features_enabled.length}</Row>
            <Row label="Special feature changes" help="Features you switched on or off for this gym only, different from its plan.">{x.overrides.length || "None"}</Row>
          </div>
        </Panel>
      </div>
    </div>
  );
}

function SetupPanel({ s }: { s: NonNullable<Detail["setup"]> }) {
  const pct = s.total ? Math.round((s.done / s.total) * 100) : 0;
  return (
    <Panel title="Gym setup" subtitle={s.live ? `Started on ${fmtDate(s.went_live_at)}. Members, payments and check-ins are open.`
      : `Not started yet. The owner must finish ${s.required_total - s.required_done} more required step${s.required_total - s.required_done === 1 ? "" : "s"}, then press "Start your gym".`}
      action={s.live ? <Pill tone="green" dot>Live</Pill> : <Pill tone="amber" dot>Setting up</Pill>}>
      <div className="mb-4 flex items-center gap-3">
        <div className="h-2 flex-1 overflow-hidden rounded-full bg-slate-100"><div className="adm-grow h-full rounded-full bg-gradient-to-r from-brand-500 to-amber-400" style={{ width: `${pct}%` }} /></div>
        <span className="adm-num text-sm font-bold text-slate-700">{s.done}/{s.total}</span>
      </div>
      <ul className="grid gap-2 sm:grid-cols-2">
        {s.steps.map((st) => (
          <li key={st.key} className="flex items-start gap-2.5 text-sm">
            <span className={cx("mt-0.5 grid h-5 w-5 shrink-0 place-items-center rounded-full", st.done ? "bg-emerald-500 text-white" : "ring-2 ring-inset ring-slate-200")}>
              {st.done && <Check className="h-3 w-3" />}
            </span>
            <span><span className={cx("font-medium", st.done ? "text-slate-500 line-through decoration-slate-300" : "text-slate-800")}>{st.title}</span>
              {!st.required && <span className="ml-1.5 text-xs text-slate-400">optional</span>}</span>
          </li>
        ))}
      </ul>
      {!s.live && <p className="mt-4 text-xs text-slate-500">Stuck? Use <b>Support access</b> to open their app and finish setup together.</p>}
    </Panel>
  );
}

/* ---------------- Payment dialog ---------------- */
export function PaymentDialog({ open, onClose, x, reload, plans }: Ctx & { open: boolean; onClose: () => void }) {
  const { busy, run } = useAction();
  const yearly = x.billing_cycle === "yearly";
  const plan = plans.find((p) => p.code === x.plan);
  const unit = Number(plan ? (yearly ? plan.price_yearly : plan.price_monthly) : 0);
  const [periods, setPeriods] = useState(1);
  const [amount, setAmount] = useState<string>("");
  const [method, setMethod] = useState("upi");
  const [ref, setRef] = useState("");
  const total = amount === "" ? unit * periods : Number(amount);
  const start = x.subscription_ends_at && new Date(x.subscription_ends_at) > new Date() ? new Date(x.subscription_ends_at) : new Date();
  const end = new Date(start);
  if (yearly) end.setFullYear(end.getFullYear() + periods); else end.setMonth(end.getMonth() + periods);
  const save = () => run("pay", async () => {
    await api(`/platform/tenants/${x.id}/payments`, { org: false, body: { periods, amount: total, method, reference: ref || null } });
    reload(); onClose(); setPeriods(1); setAmount(""); setRef("");
  }, `Payment of ${rupees(total)} recorded`);
  return (
    <Dialog open={open} onClose={onClose} title="Record a payment" description={`Use this when ${x.name} has paid Manima for their subscription.`}
      footer={<><Btn variant="ghost" onClick={onClose}>Cancel</Btn><Btn loading={busy === "pay"} onClick={save}><Check className="h-4 w-4" />Save payment</Btn></>}>
      <div className="space-y-5">
        <FormField label={yearly ? "How many years did they pay for?" : "How many months did they pay for?"}>
          <div className="flex items-center gap-3">
            <Btn type="button" variant="secondary" size="sm" aria-label="Fewer" onClick={() => setPeriods(Math.max(1, periods - 1))}><Minus className="h-4 w-4" /></Btn>
            <span className="adm-num w-10 text-center text-2xl font-extrabold">{periods}</span>
            <Btn type="button" variant="secondary" size="sm" aria-label="More" onClick={() => setPeriods(Math.min(36, periods + 1))}><Plus className="h-4 w-4" /></Btn>
            <span className="text-sm text-slate-500">{yearly ? (periods > 1 ? "years" : "year") : (periods > 1 ? "months" : "month")} of {x.plan_name}</span>
          </div>
        </FormField>
        <div className="grid gap-4 sm:grid-cols-2">
          <FormField label="Amount received (₹)" help={`Plan price: ${rupees(unit * periods)}. Change it if you gave a discount.`}>
            <TextInput type="number" min={0} value={amount === "" ? unit * periods : amount} onChange={(e) => setAmount(e.target.value)} />
          </FormField>
          <FormField label="Paid by">
            <SelectInput value={method} onChange={(e) => setMethod(e.target.value)}>
              <option value="upi">UPI</option><option value="bank">Bank transfer</option><option value="cash">Cash</option><option value="cheque">Cheque</option><option value="manual">Other</option>
            </SelectInput>
          </FormField>
        </div>
        <FormField label="Reference (optional)" help="UTR / transaction number, so you can find it later."><TextInput value={ref} onChange={(e) => setRef(e.target.value)} /></FormField>
        <Callout tone="success" title={`Paid until will move to ${fmtDate(end.toISOString())}`}>
          The gym becomes <b>Active</b>{plan?.limits.monthly_message_credits ? ` and gets ${(plan.limits.monthly_message_credits * periods * (yearly ? 12 : 1)).toLocaleString("en-IN")} free message credits` : ""}.
        </Callout>
      </div>
    </Dialog>
  );
}

/* ---------------- Plan & billing ---------------- */
export function BillingTab({ x, reload, plans, openPayment }: Ctx) {
  const { confirm } = useFeedback();
  const { busy, run } = useAction();
  const changePlan = async (p: Plan) => {
    if (p.code === x.plan) return;
    const up = Number(p.price_monthly) > Number(plans.find((q) => q.code === x.plan)?.price_monthly ?? 0);
    const gain = p.features.filter((f) => !x.plan_features.includes(f)).length;
    const lose = x.plan_features.filter((f) => !p.features.includes(f)).length;
    if (!(await confirm({
      title: `${up ? "Upgrade" : "Move"} ${x.name} to ${p.name}?`,
      body: `${up ? "They gain" : "They will have"} ${gain ? `${gain} more feature${gain > 1 ? "s" : ""}` : "the same features"}${lose ? ` and lose ${lose}` : ""}. New price: ${rupees(Number(p.price_monthly))}/month. This takes effect right away.`,
      confirm: `Yes, switch to ${p.name}`,
    }))) return;
    run("plan", async () => { await patchGym(x.id, { plan_code: p.code }); reload(); }, `Now on ${p.name}`);
  };
  const changeCycle = (v: "monthly" | "yearly") => run("cycle", async () => { await patchGym(x.id, { billing_cycle: v }); reload(); }, `Billing set to ${v}`);
  const changeStatus = async (s: string) => {
    if (s === x.status) return;
    const danger = s === "suspended" || s === "cancelled";
    if (!(await confirm({ title: `Change status to "${STATUS[s].label}"?`, body: STATUS[s].long, danger, confirm: danger ? `Yes, mark ${STATUS[s].label.toLowerCase()}` : "Yes, change status" }))) return;
    run("status", async () => { await patchGym(x.id, { status: s }); reload(); }, `Status changed to ${STATUS[s].label}`);
  };
  const extend = (field: "trial_ends_at" | "subscription_ends_at", days: number) =>
    run(field + days, async () => { await patchGym(x.id, { [field]: isoPlus(x[field], days) }); reload(); }, `Extended by ${days} days`);

  return (
    <div className="grid gap-6 lg:grid-cols-3">
      <div className="space-y-6 lg:col-span-2">
        <Panel title="Plan" subtitle="Changing the plan changes features and limits immediately."
          action={<Segmented size="sm" value={x.billing_cycle} onChange={changeCycle} options={[{ value: "monthly", label: "Monthly" }, { value: "yearly", label: "Yearly" }]} />}>
          <div className="grid gap-3 sm:grid-cols-3">
            {plans.map((p) => {
              const cur = p.code === x.plan;
              return (
                <button key={p.code} disabled={busy === "plan"} onClick={() => changePlan(p)}
                  className={cx("relative rounded-2xl p-4 text-left transition", cur ? "bg-gradient-to-br from-brand-50 to-amber-50 ring-2 ring-brand-500" : "ring-1 ring-inset ring-slate-200 hover:-translate-y-0.5 hover:shadow-md")}>
                  {cur && <span className="absolute right-3 top-3"><Pill tone="orange">Current</Pill></span>}
                  <div className="text-lg font-extrabold">{p.name}</div>
                  <div className="mt-1 text-xl font-bold">{rupees(Number(x.billing_cycle === "yearly" ? p.price_yearly : p.price_monthly))}<span className="text-xs font-medium text-slate-400"> / {x.billing_cycle === "yearly" ? "year" : "month"}</span></div>
                  <ul className="mt-3 space-y-1 text-xs text-slate-600">
                    <li>{p.limits.max_members < 0 ? "Unlimited" : p.limits.max_members} members</li>
                    <li>{p.limits.max_branches < 0 ? "Unlimited" : p.limits.max_branches} branch{p.limits.max_branches === 1 ? "" : "es"}</li>
                    <li>{p.features.length} features</li>
                  </ul>
                  {!cur && <div className="mt-3 text-xs font-semibold text-brand-600">Switch to {p.name} →</div>}
                </button>
              );
            })}
          </div>
        </Panel>

        <Panel title="Status" subtitle="Normally this changes by itself when trials end or payments are recorded. Change it by hand only when needed.">
          <div className="grid gap-2 sm:grid-cols-2">
            {STATUS_ORDER.map((s) => (
              <button key={s} disabled={busy === "status"} onClick={() => changeStatus(s)}
                className={cx("flex items-start gap-3 rounded-xl p-3.5 text-left transition", s === x.status ? "bg-slate-50 ring-2 ring-slate-900" : "ring-1 ring-inset ring-slate-200 hover:bg-slate-50")}>
                <span className={cx("mt-0.5 grid h-4 w-4 shrink-0 place-items-center rounded-full ring-2", s === x.status ? "bg-slate-900 ring-slate-900" : "ring-slate-300")}>
                  {s === x.status && <span className="h-1.5 w-1.5 rounded-full bg-white" />}
                </span>
                <span><span className="flex items-center gap-2 text-sm font-semibold"><StatusPill status={s} /></span><span className="mt-1 block text-xs text-slate-500">{STATUS[s].short}</span></span>
              </button>
            ))}
          </div>
        </Panel>

        <Panel title="Payment history" pad={false}>
          {x.invoices.filter((i) => i.kind !== "credits").length ? (
            <ul className="divide-y divide-slate-100 pt-2">
              {x.invoices.filter((i) => i.kind !== "credits").map((i) => (
                <li key={i.id} className="flex items-center gap-4 px-5 py-3 text-sm">
                  <span className="grid h-9 w-9 place-items-center rounded-xl bg-emerald-50 text-emerald-600"><Receipt className="h-4 w-4" /></span>
                  <div className="flex-1"><div className="font-semibold">Subscription</div><div className="text-xs text-slate-500">Paid {fmtDate(i.paid_at)} · covers {fmtDate(i.period_start)} to {fmtDate(i.period_end)}</div></div>
                  <b className="adm-num">{rupees(Number(i.amount))}</b>
                </li>
              ))}
            </ul>
          ) : <EmptyState icon={<Receipt className="h-6 w-6" />} title="No payments yet" text="When the gym pays you, record it here to keep them active." action={<Btn size="sm" onClick={openPayment}>Record first payment</Btn>} />}
        </Panel>
      </div>

      <div className="space-y-6">
        <Panel title="Dates">
          <div className="space-y-5">
            <div>
              <div className="flex items-center justify-between text-sm"><span className="text-slate-500">Free trial ends</span><b>{fmtDate(x.trial_ends_at)}</b></div>
              <div className="mt-2 flex gap-2">
                {[7, 14].map((d) => <Btn key={d} size="sm" variant="secondary" loading={busy === "trial_ends_at" + d} onClick={() => extend("trial_ends_at", d)}><CalendarPlus className="h-3.5 w-3.5" />+{d} days</Btn>)}
              </div>
            </div>
            <div className="border-t border-slate-100 pt-5">
              <div className="flex items-center justify-between text-sm"><span className="text-slate-500">Paid until</span><b>{fmtDate(x.subscription_ends_at)}</b></div>
              <div className="mt-2 flex gap-2">
                {[7, 30].map((d) => <Btn key={d} size="sm" variant="secondary" loading={busy === "subscription_ends_at" + d} onClick={() => extend("subscription_ends_at", d)}><CalendarPlus className="h-3.5 w-3.5" />+{d} days free</Btn>)}
              </div>
              <p className="mt-2 text-xs text-slate-500">Free extensions don&apos;t create a payment. Use <b>Record payment</b> when money is received.</p>
            </div>
          </div>
        </Panel>
        <Panel title="Got paid?"><p className="text-sm text-slate-500">Record it and the gym is marked Active with a new paid-until date.</p><Btn className="mt-4 w-full" onClick={openPayment}><CreditCard className="h-4 w-4" />Record payment</Btn></Panel>
      </div>
    </div>
  );
}

/* ---------------- Features ---------------- */
export function FeaturesTab({ x, reload, features }: Ctx) {
  const { busy, run } = useAction();
  const [q, setQ] = useState("");
  const enabled = new Set(x.features_enabled), inPlan = new Set(x.plan_features);
  const override = Object.fromEntries(x.overrides.map((o) => [o.feature, o.enabled]));
  const groups = useMemo(() => {
    const g: Record<string, Feature[]> = {};
    features.filter((f) => !q || (f.name + " " + featureHelp(f)).toLowerCase().includes(q.toLowerCase()))
      .forEach((f) => (g[f.category] ??= []).push(f));
    return sortCategories(Object.entries(g));
  }, [features, q]);
  const toggle = (f: Feature, on: boolean) => run(f.key, async () => {
    const back = on === inPlan.has(f.key);
    await api(`/platform/tenants/${x.id}/features/${f.key}`, { org: false, method: back ? "DELETE" : "PUT", body: back ? undefined : { enabled: on } });
    reload();
  }, `${cleanName(f.name)} turned ${on ? "on" : "off"} for ${x.name}`);
  const reset = (f: Feature) => run(f.key, async () => {
    await api(`/platform/tenants/${x.id}/features/${f.key}`, { org: false, method: "DELETE" }); reload();
  }, `${cleanName(f.name)} is back to the plan default`);

  return (
    <div className="space-y-6">
      <Callout tone="info" title="How features work">
        Each plan comes with a set of features. You can switch any feature on or off for <b>this gym only</b>, for example to give a free extra or to let them try something.
        Changes made here are marked <Pill tone="violet">Special for this gym</Pill>. New integrations are off by default; switch them on per gym when ready.
      </Callout>
      <div className="relative max-w-sm">
        <Search className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
        <TextInput className="pl-10" placeholder="Search features" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search features" />
      </div>
      {groups.map(([cat, list]) => {
        const c = categoryMeta(cat);
        return (
          <Panel key={cat} title={c.label} subtitle={c.help} pad={false}>
            <ul className="divide-y divide-slate-100 pt-2">
              {list.map((f) => {
                const on = enabled.has(f.key), ov = f.key in override, globalOff = !f.is_globally_enabled;
                return (
                  <li key={f.key} className={cx("flex items-center gap-4 px-5 py-4 transition", on ? "" : "bg-slate-50/50")}>
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className={cx("font-semibold", on ? "text-slate-900" : "text-slate-600")}>{cleanName(f.name)}</span>
                        {soon(f.name) && <Pill tone="slate">Coming soon</Pill>}
                        {globalOff ? <Pill tone="red">Off for every gym</Pill>
                          : ov ? <Pill tone="violet">Special for this gym</Pill>
                          : inPlan.has(f.key) ? <Pill tone="green">In {x.plan_name} plan</Pill>
                          : <Pill tone="slate">Not in plan</Pill>}
                      </div>
                      {featureHelp(f) && <p className="mt-0.5 text-sm text-slate-500">{featureHelp(f)}</p>}
                      {ov && !globalOff && (
                        <button onClick={() => reset(f)} className="mt-1 inline-flex items-center gap-1 text-xs font-semibold text-slate-500 hover:text-slate-900">
                          <RotateCcw className="h-3 w-3" />Back to plan default ({inPlan.has(f.key) ? "on" : "off"})
                        </button>
                      )}
                      {globalOff && <p className="mt-0.5 text-xs text-rose-600">Switched off for everyone on the &ldquo;Features for everyone&rdquo; page.</p>}
                    </div>
                    <Toggle on={on} disabled={busy === f.key || globalOff} onChange={(v) => toggle(f, v)} label={`${cleanName(f.name)} for ${x.name}`} />
                  </li>
                );
              })}
            </ul>
          </Panel>
        );
      })}
    </div>
  );
}

/* ---------------- Limits ---------------- */
export function LimitsTab({ x, reload, plans }: Ctx) {
  const { busy, run } = useAction();
  const plan = plans.find((p) => p.code === x.plan);
  const [draft, setDraft] = useState<Record<string, string>>(
    Object.fromEntries(Object.entries(x.limit_overrides ?? {}).map(([k, v]) => [k, String(v)])));
  const keys = Object.keys(LIMITS);
  const dirty = JSON.stringify(Object.fromEntries(Object.entries(draft).filter(([, v]) => v !== "").map(([k, v]) => [k, Number(v)]))) !== JSON.stringify(x.limit_overrides ?? {});
  const save = () => run("limits", async () => {
    const lo = Object.fromEntries(Object.entries(draft).filter(([, v]) => v !== "").map(([k, v]) => [k, Number(v)]));
    await patchGym(x.id, { limit_overrides: lo }); reload();
  }, "Limits saved");

  return (
    <div className="space-y-6">
      <Callout tone="info">Limits come from the <b>{x.plan_name}</b> plan. Set a custom number to give this gym more (or less) without changing their plan. Leave it on &ldquo;Plan default&rdquo; otherwise.</Callout>
      <Panel pad={false}>
        <ul className="divide-y divide-slate-100">
          {keys.map((k) => {
            const def = plan?.limits[k] ?? -1;
            const custom = draft[k] !== undefined && draft[k] !== "";
            const eff = custom ? Number(draft[k]) : def;
            const used = k === "monthly_message_credits" ? undefined : x.usage[k];
            return (
              <li key={k} className="grid gap-4 px-5 py-5 sm:grid-cols-[minmax(0,1fr)_minmax(0,260px)] sm:items-center">
                <div>
                  <div className="flex items-center gap-2 font-semibold text-slate-900">{LIMITS[k].label}{custom && <Pill tone="violet">Custom</Pill>}</div>
                  <p className="text-sm text-slate-500">{LIMITS[k].help}</p>
                  {used !== undefined && (
                    <div className="mt-3 max-w-xs">
                      <div className="mb-1 flex justify-between text-xs"><span className="font-semibold text-slate-700">{used} used</span><span className="text-slate-400">{eff < 0 ? "no limit" : `of ${eff}`}</span></div>
                      <UsageBar used={used} limit={eff} />
                    </div>
                  )}
                </div>
                <div className="space-y-2">
                  <Segmented size="sm" value={custom ? (eff < 0 ? "unl" : "num") : "plan"}
                    onChange={(v) => setDraft({ ...draft, [k]: v === "plan" ? "" : v === "unl" ? "-1" : String(def < 0 ? 100 : def) })}
                    options={[{ value: "plan", label: `Plan (${def < 0 ? "∞" : def})` }, { value: "num", label: "Custom" }, { value: "unl", label: "Unlimited" }]} />
                  {custom && eff >= 0 && <TextInput type="number" min={0} aria-label={`${LIMITS[k].label} custom limit`} value={draft[k]} onChange={(e) => setDraft({ ...draft, [k]: e.target.value })} />}
                </div>
              </li>
            );
          })}
        </ul>
        <div className="flex items-center justify-end gap-2 border-t border-slate-100 bg-slate-50/60 px-5 py-4">
          {dirty && <span className="mr-auto text-sm text-amber-700">You have unsaved changes</span>}
          <Btn variant="ghost" disabled={!dirty} onClick={() => setDraft(Object.fromEntries(Object.entries(x.limit_overrides ?? {}).map(([k, v]) => [k, String(v)])))}>Undo</Btn>
          <Btn disabled={!dirty} loading={busy === "limits"} onClick={save}><Check className="h-4 w-4" />Save limits</Btn>
        </div>
      </Panel>
    </div>
  );
}

/* ---------------- Message credits ---------------- */
export function MessagesTab({ x, reload }: Ctx) {
  const { confirm } = useFeedback();
  const { busy, run } = useAction();
  const [custom, setCustom] = useState({ credits: "", amount: "" });
  const add = async (credits: number, amount: number) => {
    if (!(await confirm({ title: `Add ${credits.toLocaleString("en-IN")} credits?`, body: `Record that ${x.name} paid ${rupees(amount)} for ${credits.toLocaleString("en-IN")} message credits. Their new balance will be ${(x.message_credits + credits).toLocaleString("en-IN")}.`, confirm: "Add credits" }))) return;
    run("credits", async () => { await api(`/platform/tenants/${x.id}/credits`, { org: false, body: { credits, amount } }); reload(); setCustom({ credits: "", amount: "" }); }, `${credits.toLocaleString("en-IN")} credits added`);
  };
  const history = x.invoices.filter((i) => i.kind === "credits");
  return (
    <div className="grid gap-6 lg:grid-cols-3">
      <div className="space-y-6 lg:col-span-2">
        {x.messaging && <MessagingSafetyPanel key={JSON.stringify(x.messaging.off) + x.messaging.off_reason} id={x.id} name={x.name} m={x.messaging} onSaved={reload} />}
        {x.messaging && <Panel title="Blocked messages" subtitle="Messages the filter stopped before they went out." pad={false}><div className="pt-2"><BlockList blocks={x.messaging.blocked} /></div></Panel>}
        <div className="relative overflow-hidden rounded-2xl bg-gradient-to-br from-slate-900 to-slate-800 p-6 text-white shadow-lg">
          <MessageSquare className="absolute -right-4 -top-4 h-32 w-32 text-white/5" />
          <div className="text-sm font-medium text-slate-300">Message credits left</div>
          <div className="mt-1 text-4xl font-extrabold tracking-tight adm-num">{x.message_credits.toLocaleString("en-IN")}</div>
          <p className="mt-2 max-w-md text-sm text-slate-300">Each SMS or WhatsApp reminder uses 1 credit. Email reminders are free. Paid plans get free credits every month they pay.</p>
        </div>
        <Panel title="Sell a credit pack" subtitle="Pick the pack the gym paid for.">
          <div className="grid gap-3 sm:grid-cols-3">
            {CREDIT_PACKS.map((p) => (
              <button key={p.credits} disabled={busy === "credits"} onClick={() => add(p.credits, p.price)}
                className="group rounded-2xl p-4 text-left ring-1 ring-inset ring-slate-200 transition hover:-translate-y-0.5 hover:shadow-md hover:ring-brand-300">
                <Sparkles className="h-5 w-5 text-brand-500" />
                <div className="mt-2 text-xl font-extrabold">{p.credits.toLocaleString("en-IN")}</div>
                <div className="text-sm text-slate-500">credits for <b className="text-slate-800">{rupees(p.price)}</b></div>
                <div className="mt-2 text-xs font-semibold text-brand-600 opacity-0 transition group-hover:opacity-100">Add this pack →</div>
              </button>
            ))}
          </div>
          <div className="mt-5 grid items-end gap-3 border-t border-slate-100 pt-5 sm:grid-cols-[1fr_1fr_auto]">
            <FormField label="Custom credits"><TextInput type="number" min={1} value={custom.credits} onChange={(e) => setCustom({ ...custom, credits: e.target.value })} /></FormField>
            <FormField label="₹ received"><TextInput type="number" min={0} value={custom.amount} onChange={(e) => setCustom({ ...custom, amount: e.target.value })} /></FormField>
            <Btn variant="secondary" disabled={!Number(custom.credits)} onClick={() => add(Number(custom.credits), Number(custom.amount || 0))}>Add</Btn>
          </div>
        </Panel>
      </div>
      <Panel title="Credit history" pad={false}>
        {history.length ? (
          <ul className="divide-y divide-slate-100 pt-2">
            {history.map((i) => (
              <li key={i.id} className="flex items-center justify-between px-5 py-3 text-sm">
                <div><div className="font-semibold">+{i.credits.toLocaleString("en-IN")} credits</div><div className="text-xs text-slate-500">{fmtDate(i.paid_at)}</div></div>
                <b className="adm-num">{rupees(Number(i.amount))}</b>
              </li>
            ))}
          </ul>
        ) : <EmptyState icon={<MessageSquare className="h-6 w-6" />} title="No packs bought yet" />}
      </Panel>
    </div>
  );
}

/* ---------------- Branches & staff ---------------- */
export function BranchesTab({ x }: Ctx) {
  return (
    <div className="space-y-6">
      <Panel title={`Branches (${x.branches.length})`} subtitle={x.type === "multi" ? "This gym runs several locations." : "A single-location gym."}>
        {x.branches.length ? (
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {x.branches.map((b) => (
              <div key={b.id} className="rounded-xl p-4 ring-1 ring-inset ring-slate-200">
                <div className="flex items-start justify-between gap-2">
                  <div><div className="font-semibold">{b.name}</div><div className="text-sm text-slate-500">{b.area}</div></div>
                  {b.is_active ? <Pill tone="green" dot>Open</Pill> : <Pill tone="slate">Closed</Pill>}
                </div>
                <div className="mt-3 flex items-center justify-between text-sm"><span className="text-slate-500">Members</span><b className="adm-num">{b.members}</b></div>
                <div className="flex items-center justify-between text-sm"><span className="flex items-center gap-1 text-slate-500">Check-in code <Help text="The code printed on this branch's QR poster." /></span><code className="rounded bg-slate-100 px-1.5 text-xs">{b.code}</code></div>
              </div>
            ))}
          </div>
        ) : <EmptyState icon={<GitBranch className="h-6 w-6" />} title="No branches yet" text="The owner adds branches during setup." />}
      </Panel>
      <Panel title={`Staff logins (${x.staff.length})`} pad={false}>
        <ul className="divide-y divide-slate-100 pt-2">
          {x.staff.map((s, i) => (
            <li key={i} className="flex items-center gap-4 px-5 py-3 text-sm">
              <div className="flex-1"><div className="font-semibold">{s.name}</div><div className="text-xs text-slate-500">Last login {timeAgo(s.last_login_at)}</div></div>
              <Pill tone={s.role === "owner" ? "orange" : "slate"}>{ROLE[s.role] ?? s.role}</Pill>
              {!s.is_active && <Pill tone="red">Disabled</Pill>}
            </li>
          ))}
        </ul>
      </Panel>
    </div>
  );
}

/* ---------------- Activity ---------------- */
type Audit = { id: number; action: string; entity: string; entity_id: string; data: Record<string, unknown>; at: string; user_name: string | null };
export function ActivityTab({ x, features }: Ctx) {
  const list = useLoad<Audit[]>(() => api("/platform/audit", { org: false, params: { org_id: x.id, limit: 100 } }), [x.id]);
  const fname = (k: string) => cleanName(features.find((f) => f.key === k)?.name ?? k);
  return (
    <Panel title="Everything Manima changed for this gym" subtitle="Newest first. Every change by an admin is recorded here automatically.">
      {!list.data ? <div className="h-40" /> : list.data.length ? (
        <ol className="relative space-y-5 pl-7 before:absolute before:left-[11px] before:top-2 before:h-[calc(100%-16px)] before:w-px before:bg-slate-200">
          {list.data.map((a) => (
            <li key={a.id} className="relative">
              <span className="absolute -left-7 top-0.5 grid h-6 w-6 place-items-center rounded-full bg-white ring-1 ring-slate-200">
                {a.action.startsWith("support") ? <Eye className="h-3 w-3 text-violet-500" /> : a.action.startsWith("saas") ? <CreditCard className="h-3 w-3 text-emerald-500" /> : <History className="h-3 w-3 text-slate-400" />}
              </span>
              <div className="text-sm font-medium text-slate-900">{auditSentence(a, fname)}</div>
              <div className="text-xs text-slate-500">{a.user_name ?? "System"} · {fmtDate(a.at)} at {fmtTime(a.at)}</div>
            </li>
          ))}
        </ol>
      ) : <EmptyState icon={<History className="h-6 w-6" />} title="No changes yet" />}
    </Panel>
  );
}

/* ---------------- Support access ---------------- */
export function SupportTab({ x }: Ctx) {
  const { busy, run } = useAction();
  const [reason, setReason] = useState("");
  const open = () => run("support", async () => {
    await api(`/platform/tenants/${x.id}/support-session`, { org: false, body: { reason } });
    auth.setOrg(x.id); window.location.href = "/app";
  });
  return (
    <div className="grid gap-6 lg:grid-cols-3">
      <Panel className="lg:col-span-2" title="Open this gym's app as Manima support">
        <div className="space-y-4 text-sm text-slate-600">
          <p>You will see Gymozo exactly as <b>{x.owner?.name ?? "the owner"}</b> sees it, with owner-level access. Use this to help them with setup, fix a mistake, or check a problem they reported.</p>
          <ul className="space-y-2">
            {[
              [ShieldCheck, "Every visit and every change is recorded in the Activity log."],
              [Ban, "Don't change member data or payments unless the owner asked you to."],
              [ArrowRight, "To come back, open the Manima control room (/admin) from the menu or address bar."],
            ].map(([I, t], i) => { const Icon = I as typeof Ban; return <li key={i} className="flex gap-2.5"><Icon className="mt-0.5 h-4 w-4 shrink-0 text-slate-400" />{t as string}</li>; })}
          </ul>
          <FormField label="Why are you opening it? (optional)" help="Saved in the Activity log so the team knows why."><TextInput value={reason} onChange={(e) => setReason(e.target.value)} placeholder="e.g. Owner called about QR check-in" /></FormField>
          <Btn variant="dark" loading={busy === "support"} onClick={open}><LifeBuoy className="h-4 w-4" />Open {x.name} as support</Btn>
          {x.status === "suspended" && <Callout tone="warn">This gym is paused. You can still open it as support, but the owner can&apos;t until they pay.</Callout>}
        </div>
      </Panel>
      <Panel title="Recent support visits"><SupportVisits id={x.id} /></Panel>
    </div>
  );
}

function SupportVisits({ id }: { id: number }) {
  const list = useLoad<Audit[]>(() => api("/platform/audit", { org: false, params: { org_id: id, limit: 200 } }), [id]);
  const v = (list.data ?? []).filter((a) => a.action === "support.open").slice(0, 8);
  if (!list.data) return null;
  return v.length ? (
    <ul className="space-y-3 text-sm">{v.map((a) => (
      <li key={a.id}><div className="font-medium">{a.user_name ?? "Admin"}</div><div className="text-xs text-slate-500">{timeAgo(a.at)}{a.data?.reason ? ` · ${a.data.reason}` : ""}</div></li>
    ))}</ul>
  ) : <p className="text-sm text-slate-500">No one from Manima has opened this gym yet.</p>;
}
