"use client";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { AlertTriangle, Building2, ChevronLeft, ChevronRight, GitBranch, Plus, Search, SearchX } from "lucide-react";
import {
  Avatar, Btn, Dialog, EmptyState, FormField, PageTitle, Panel, Pill, SelectInput, Skeleton, StatusPill, TextInput, Tip,
  UsageBar, errText, rupees, useFeedback,
} from "@/components/admin/kit";
import { STATUS, STATUS_ORDER, relDays } from "@/components/admin/copy";
import { cx, useLoad } from "@/components/ui";
import { api, fmtDate } from "@/lib/api";

type Attn = { level: "danger" | "warn" | "info"; text: string };
type T = {
  id: number; name: string; type: string; status: string; plan: string; plan_name: string; phone: string; email: string;
  usage: Record<string, number>; limits: Record<string, number>; trial_ends_at: string | null; subscription_ends_at: string | null;
  owner: { name: string; phone: string | null } | null; attention: Attn[]; monthly_value: number; went_live_at?: string | null;
};
type Plan = { code: string; name: string; price_monthly: number; price_yearly: number; limits: Record<string, number>; features: string[] };
const SIZE = 20;

export default function TenantsPage() {
  return <Suspense fallback={<Skeleton className="h-96 rounded-2xl" />}><Tenants /></Suspense>;
}

function Tenants() {
  const router = useRouter();
  const sp = useSearchParams();
  const [q, setQ] = useState(sp.get("q") ?? "");
  const [query, setQuery] = useState(q);
  const [status, setStatus] = useState(sp.get("status") ?? "");
  const [plan, setPlan] = useState("");
  const [page, setPage] = useState(1);
  const [adding, setAdding] = useState(sp.get("new") === "1");

  useEffect(() => { const t = setTimeout(() => { setQuery(q); setPage(1); }, 250); return () => clearTimeout(t); }, [q]);
  useEffect(() => { setQ(sp.get("q") ?? ""); setStatus(sp.get("status") ?? ""); }, [sp]);

  const list = useLoad<{ total: number; counts: Record<string, number>; items: T[] }>(
    () => api("/platform/tenants", { org: false, params: { q: query, status, plan, page, size: SIZE } }), [query, status, plan, page]);
  const plans = useLoad<Plan[]>(() => api("/platform/plans", { org: false }));
  const counts = list.data?.counts ?? {};
  const all = Object.values(counts).reduce((a, b) => a + b, 0);
  const pages = Math.max(1, Math.ceil((list.data?.total ?? 0) / SIZE));

  const chips = [{ k: "", label: "All gyms", n: all }, ...STATUS_ORDER.map((k) => ({ k, label: STATUS[k].label, n: counts[k] ?? 0 }))];

  return (
    <>
      <PageTitle title="Gyms" subtitle="Every gym that uses Gymozo. Click a gym to see everything about it and make changes."
        action={<Btn onClick={() => setAdding(true)}><Plus className="h-4 w-4" />Add a gym</Btn>} />

      <div className="adm-fade-up mb-4 flex gap-2 overflow-x-auto pb-1 [scrollbar-width:none]">
        {chips.map((c) => (
          <button key={c.k} onClick={() => { setStatus(c.k); setPage(1); }}
            className={cx("flex shrink-0 items-center gap-2 rounded-full px-3.5 py-1.5 text-sm font-semibold transition",
              status === c.k ? "bg-slate-900 text-white shadow-sm" : "bg-white text-slate-600 ring-1 ring-inset ring-slate-200 hover:bg-slate-50")}>
            {c.label}
            <span className={cx("adm-num rounded-full px-1.5 text-xs", status === c.k ? "bg-white/20" : "bg-slate-100 text-slate-500")}>{c.n}</span>
          </button>
        ))}
      </div>

      <Panel className="adm-fade-up" pad={false}>
        <div className="flex flex-col gap-3 border-b border-slate-100 p-4 sm:flex-row sm:items-center">
          <div className="relative flex-1">
            <Search className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
            <TextInput aria-label="Search gyms" className="pl-10" placeholder="Search by gym name, phone or email" value={q} onChange={(e) => setQ(e.target.value)} />
          </div>
          <SelectInput aria-label="Plan" value={plan} onChange={(e) => { setPlan(e.target.value); setPage(1); }} className="sm:w-44">
            <option value="">Any plan</option>
            {plans.data?.map((p) => <option key={p.code} value={p.code}>{p.name}</option>)}
          </SelectInput>
        </div>

        {list.loading && !list.data ? (
          <div className="space-y-3 p-4">{[0, 1, 2, 3, 4].map((i) => <Skeleton key={i} className="h-16" />)}</div>
        ) : list.data?.items.length ? (
          <>
            <div className="hidden grid-cols-[minmax(0,2.2fr)_minmax(0,1fr)_minmax(0,1.2fr)_minmax(0,1.3fr)_24px] gap-4 border-b border-slate-100 px-5 py-2.5 text-xs font-semibold uppercase tracking-wider text-slate-400 md:grid">
              <span>Gym</span><span>Plan</span><span>Members used</span><span>Next date</span><span />
            </div>
            <ul className={cx("adm-stagger divide-y divide-slate-100 transition-opacity", list.loading && "opacity-60")}>
              {list.data.items.map((t) => <GymRow key={t.id} t={t} />)}
            </ul>
            {pages > 1 && (
              <div className="flex items-center justify-between border-t border-slate-100 px-5 py-3 text-sm text-slate-500">
                <span>Page {page} of {pages} · {list.data.total} gyms</span>
                <div className="flex gap-2">
                  <Btn variant="secondary" size="sm" disabled={page <= 1} onClick={() => setPage(page - 1)}><ChevronLeft className="h-4 w-4" />Back</Btn>
                  <Btn variant="secondary" size="sm" disabled={page >= pages} onClick={() => setPage(page + 1)}>Next<ChevronRight className="h-4 w-4" /></Btn>
                </div>
              </div>
            )}
          </>
        ) : all === 0 ? (
          <EmptyState icon={<Building2 className="h-6 w-6" />} title="No gyms yet" text="Add the first gym. They start on a free trial unless they have already paid."
            action={<Btn onClick={() => setAdding(true)}><Plus className="h-4 w-4" />Add a gym</Btn>} />
        ) : (
          <EmptyState icon={<SearchX className="h-6 w-6" />} title="No gyms match" text="Try a different name or clear the filters."
            action={<Btn variant="secondary" onClick={() => { setQ(""); setStatus(""); setPlan(""); }}>Clear filters</Btn>} />
        )}
      </Panel>

      <AddGym open={adding} onClose={() => setAdding(false)} plans={plans.data ?? []} onCreated={(id) => router.push(`/admin/tenants/${id}`)} />
    </>
  );
}

function GymRow({ t }: { t: T }) {
  const trial = t.status === "trial";
  const date = trial ? t.trial_ends_at : t.subscription_ends_at;
  const rel = relDays(date);
  const worst = t.attention.find((a) => a.level === "danger") ?? t.attention.find((a) => a.level === "warn") ?? t.attention[0];
  const used = t.usage.max_members ?? 0, lim = t.limits.max_members ?? -1;
  return (
    <li>
      <Link href={`/admin/tenants/${t.id}`} className="group grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 gap-y-2 px-5 py-4 transition hover:bg-slate-50/80 md:grid-cols-[minmax(0,2.2fr)_minmax(0,1fr)_minmax(0,1.2fr)_minmax(0,1.3fr)_24px]">
        <div className="flex min-w-0 items-center gap-3">
          <Avatar name={t.name} />
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <span className="truncate font-semibold text-slate-900 group-hover:text-brand-700">{t.name}</span>
              <StatusPill status={t.status} />
              {t.went_live_at === null && <Tip text="Owner hasn't finished setup and started the gym yet"><Pill tone="amber">Setting up</Pill></Tip>}
              {t.type === "multi" && <Tip text="Runs more than one branch"><GitBranch className="h-3.5 w-3.5 text-slate-400" /></Tip>}
            </div>
            <div className="truncate text-[13px] text-slate-500">{t.owner?.name ?? "No owner"} · {t.owner?.phone ?? t.phone}</div>
            {worst && (
              <div className={cx("mt-1 flex items-center gap-1 text-xs font-medium",
                worst.level === "danger" ? "text-rose-600" : worst.level === "warn" ? "text-amber-700" : "text-sky-700")}>
                <AlertTriangle className="h-3 w-3" />{worst.text}
              </div>
            )}
          </div>
        </div>
        <div className="justify-self-end md:justify-self-start">
          <Pill tone="orange">{t.plan_name}</Pill>
          <div className="mt-1 hidden text-xs text-slate-500 md:block">{rupees(Number(t.monthly_value))}/mo</div>
        </div>
        <div className="col-span-2 md:col-span-1">
          <div className="mb-1 flex justify-between text-xs"><span className="adm-num font-semibold text-slate-700">{used} members</span><span className="text-slate-400">{lim < 0 ? "no limit" : `of ${lim}`}</span></div>
          <UsageBar used={used} limit={lim} />
        </div>
        <div className="hidden text-sm md:block">
          <div className="text-xs text-slate-400">{trial ? "Trial ends" : "Paid until"}</div>
          <div className={cx("font-medium", rel && rel.days < 0 ? "text-rose-600" : rel && rel.days <= 7 ? "text-amber-700" : "text-slate-800")}>
            {fmtDate(date)} {rel && <span className="text-xs font-normal text-slate-400">({rel.text})</span>}
          </div>
        </div>
        <ChevronRight className="hidden h-5 w-5 text-slate-300 transition group-hover:translate-x-0.5 group-hover:text-slate-500 md:block" />
      </Link>
    </li>
  );
}

function AddGym({ open, onClose, plans, onCreated }: { open: boolean; onClose: () => void; plans: Plan[]; onCreated: (id: number) => void }) {
  const { toast } = useFeedback();
  const empty = { gym_name: "", owner_name: "", email: "", phone: "", password: "", area: "", plan_code: "basic", org_type: "single", activate: false };
  const [f, setF] = useState(empty);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const set = (k: keyof typeof empty) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setF({ ...f, [k]: e.target.value });

  const submit = async (e: React.FormEvent) => {
    e.preventDefault(); setBusy(true); setErr("");
    try {
      const t = await api("/platform/tenants", { org: false, body: f });
      toast(`${f.gym_name} added`); setF(empty); onClose(); onCreated(t.id);
    } catch (x) { setErr(errText(x)); } finally { setBusy(false); }
  };

  return (
    <Dialog open={open} onClose={onClose} wide title="Add a gym" description="The owner gets a login with the temporary password. They can change it later."
      footer={<><Btn type="button" variant="ghost" onClick={onClose}>Cancel</Btn><Btn form="add-gym" loading={busy}><Plus className="h-4 w-4" />Add gym</Btn></>}>
      <form id="add-gym" onSubmit={submit} className="space-y-6">
        <fieldset className="grid gap-4 sm:grid-cols-2">
          <legend className="mb-3 text-xs font-bold uppercase tracking-wider text-slate-400">The gym</legend>
          <FormField label="Gym name"><TextInput value={f.gym_name} onChange={set("gym_name")} required placeholder="e.g. Power Fit Gym" /></FormField>
          <FormField label="Area / locality" help="Shown on the check-in QR poster."><TextInput value={f.area} onChange={set("area")} required placeholder="e.g. Kukatpally" /></FormField>
          <FormField label="How many branches?" className="sm:col-span-2">
            <div className="grid grid-cols-2 gap-2">
              {[["single", "One gym", "A single location"], ["multi", "Many branches", "Chain with 2+ locations"]].map(([v, t, s]) => (
                <button key={v} type="button" onClick={() => setF({ ...f, org_type: v })}
                  className={cx("rounded-xl p-3 text-left ring-1 ring-inset transition", f.org_type === v ? "bg-brand-50 ring-2 ring-brand-500" : "ring-slate-200 hover:bg-slate-50")}>
                  <div className="text-sm font-semibold">{t}</div><div className="text-xs text-slate-500">{s}</div>
                </button>
              ))}
            </div>
          </FormField>
        </fieldset>
        <fieldset className="grid gap-4 sm:grid-cols-2">
          <legend className="mb-3 text-xs font-bold uppercase tracking-wider text-slate-400">The owner</legend>
          <FormField label="Owner's name"><TextInput value={f.owner_name} onChange={set("owner_name")} required /></FormField>
          <FormField label="Mobile number"><TextInput inputMode="tel" value={f.phone} onChange={set("phone")} required placeholder="10-digit mobile" /></FormField>
          <FormField label="Email"><TextInput type="email" value={f.email} onChange={set("email")} required /></FormField>
          <FormField label="Temporary password" help="At least 8 characters. Share it with the owner."><TextInput type="text" minLength={8} value={f.password} onChange={set("password")} required /></FormField>
        </fieldset>
        <fieldset>
          <legend className="mb-3 text-xs font-bold uppercase tracking-wider text-slate-400">Plan</legend>
          <div className="grid gap-2 sm:grid-cols-3">
            {plans.map((p) => (
              <button key={p.code} type="button" onClick={() => setF({ ...f, plan_code: p.code })}
                className={cx("rounded-xl p-3.5 text-left ring-1 ring-inset transition", f.plan_code === p.code ? "bg-brand-50 ring-2 ring-brand-500" : "ring-slate-200 hover:bg-slate-50")}>
                <div className="font-bold">{p.name}</div>
                <div className="text-sm text-slate-600">{rupees(Number(p.price_monthly))}<span className="text-xs text-slate-400">/month</span></div>
                <div className="mt-1 text-xs text-slate-500">{p.limits.max_members < 0 ? "Unlimited" : `Up to ${p.limits.max_members}`} members · {p.features.length} features</div>
              </button>
            ))}
          </div>
          <label className="mt-4 flex cursor-pointer items-start gap-3 rounded-xl bg-slate-50 p-3.5 text-sm">
            <input type="checkbox" className="mt-0.5 h-4 w-4 accent-orange-500" checked={f.activate} onChange={(e) => setF({ ...f, activate: e.target.checked })} />
            <span><b className="font-semibold">They have already paid</b><span className="block text-slate-500">Skip the free trial and mark them Active for one month.</span></span>
          </label>
        </fieldset>
        {err && <div className="rounded-xl bg-rose-50 p-3 text-sm text-rose-700">{err}</div>}
      </form>
    </Dialog>
  );
}
