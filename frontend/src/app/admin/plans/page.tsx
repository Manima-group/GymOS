"use client";
import { useMemo, useState } from "react";
import { Check, Infinity as InfinityIcon } from "lucide-react";
import { Btn, Callout, FormField, PageSkeleton, PageTitle, Panel, Pill, TextInput, Toggle, errText, rupees, useFeedback } from "@/components/admin/kit";
import { FEATURE_HELP, LIMITS, categoryMeta, sortCategories } from "@/components/admin/copy";
import { cx, useLoad } from "@/components/ui";
import { api } from "@/lib/api";

type P = { id: number; code: string; name: string; price_monthly: number; price_yearly: number; limits: Record<string, number>; features: string[] };
type F = { key: string; name: string; category: string; description?: string };
const clean = (n: string) => n.replace(/\s*\(coming soon\)/i, "");

export default function AdminPlans() {
  const plans = useLoad<P[]>(() => api("/platform/plans", { org: false }));
  const feats = useLoad<F[]>(() => api("/platform/features", { org: false }));
  const [sel, setSel] = useState<string | null>(null);
  if (!plans.data || !feats.data) return <PageSkeleton />;
  const cur = plans.data.find((p) => p.code === sel) ?? plans.data[0];
  return (
    <>
      <PageTitle title="Plans & prices" subtitle="What each plan costs and what it includes. Changes apply right away to every gym on that plan." />
      <div className="adm-stagger mb-6 grid gap-3 sm:grid-cols-3">
        {plans.data.map((p) => (
          <button key={p.code} onClick={() => setSel(p.code)}
            className={cx("rounded-2xl bg-white p-5 text-left shadow-sm transition hover:-translate-y-0.5 hover:shadow-md", cur.code === p.code ? "ring-2 ring-brand-500" : "ring-1 ring-slate-200/70")}>
            <div className="flex items-center justify-between"><span className="text-lg font-extrabold">{p.name}</span>{cur.code === p.code && <Pill tone="orange">Editing</Pill>}</div>
            <div className="mt-1 text-2xl font-extrabold">{rupees(Number(p.price_monthly))}<span className="text-sm font-medium text-slate-400"> / month</span></div>
            <div className="mt-1 text-xs text-slate-500">{rupees(Number(p.price_yearly))} / year · {p.features.length} features</div>
          </button>
        ))}
      </div>
      <PlanEditor key={cur.id} plan={cur} features={feats.data} onSaved={plans.reload} />
    </>
  );
}

function PlanEditor({ plan, features, onSaved }: { plan: P; features: F[]; onSaved: () => void }) {
  const { toast, confirm } = useFeedback();
  const [p, setP] = useState(plan);
  const [busy, setBusy] = useState(false);
  const dirty = JSON.stringify(p) !== JSON.stringify(plan);
  const groups = useMemo(() => {
    const g: Record<string, F[]> = {};
    features.forEach((f) => (g[f.category] ??= []).push(f));
    return sortCategories(Object.entries(g));
  }, [features]);
  const toggle = (k: string, on: boolean) => setP({ ...p, features: on ? [...p.features, k] : p.features.filter((x) => x !== k) });
  const setLimit = (k: string, v: number) => setP({ ...p, limits: { ...p.limits, [k]: v } });
  const save = async () => {
    if (!(await confirm({ title: `Save changes to ${p.name}?`, body: "Every gym on this plan gets the new prices, features and limits immediately.", confirm: "Save plan" }))) return;
    setBusy(true);
    try {
      await api(`/platform/plans/${p.id}`, { org: false, method: "PATCH", body: { price_monthly: p.price_monthly, price_yearly: p.price_yearly, limits: p.limits, features: p.features } });
      toast(`${p.name} plan saved`); onSaved();
    } catch (e) { toast(errText(e), "error"); } finally { setBusy(false); }
  };

  return (
    <div className="adm-fade-up grid gap-6 lg:grid-cols-3">
      <div className="space-y-6">
        <Panel title="Price">
          <div className="grid grid-cols-2 gap-3">
            <FormField label="Per month (₹)"><TextInput type="number" min={0} value={p.price_monthly} onChange={(e) => setP({ ...p, price_monthly: Number(e.target.value) })} /></FormField>
            <FormField label="Per year (₹)" help={Number(p.price_monthly) ? `${Math.round((1 - Number(p.price_yearly) / (Number(p.price_monthly) * 12)) * 100)}% cheaper than monthly` : undefined}>
              <TextInput type="number" min={0} value={p.price_yearly} onChange={(e) => setP({ ...p, price_yearly: Number(e.target.value) })} />
            </FormField>
          </div>
        </Panel>
        <Panel title="Limits">
          <div className="space-y-4">
            {Object.keys(LIMITS).map((k) => {
              const v = p.limits[k] ?? 0, unl = v < 0;
              return (
                <div key={k}>
                  <div className="mb-1.5 flex items-center justify-between">
                    <span className="text-[13px] font-semibold text-slate-700">{LIMITS[k].label}</span>
                    {k !== "monthly_message_credits" && (
                      <button type="button" onClick={() => setLimit(k, unl ? 100 : -1)}
                        className={cx("inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-semibold transition", unl ? "bg-brand-50 text-brand-700" : "text-slate-400 hover:text-slate-700")}>
                        <InfinityIcon className="h-3 w-3" />Unlimited
                      </button>
                    )}
                  </div>
                  {unl ? <div className="rounded-xl bg-slate-50 px-3.5 py-2.5 text-sm text-slate-500">No limit</div>
                    : <TextInput type="number" min={0} value={v} onChange={(e) => setLimit(k, Number(e.target.value))} />}
                </div>
              );
            })}
          </div>
        </Panel>
        <div className="sticky bottom-4 z-10">
          <Btn className="w-full" size="lg" disabled={!dirty} loading={busy} onClick={save}><Check className="h-4 w-4" />{dirty ? `Save ${p.name}` : "No changes"}</Btn>
        </div>
      </div>
      <div className="space-y-6 lg:col-span-2">
        <Callout tone="info">Switch on what <b>{p.name}</b> includes. To give one gym something extra, use the Features tab on that gym instead.</Callout>
        {groups.map(([cat, list]) => (
          <Panel key={cat} title={categoryMeta(cat).label} pad={false}>
            <ul className="divide-y divide-slate-100 pt-2">
              {list.map((f) => (
                <li key={f.key} className="flex items-center gap-4 px-5 py-3">
                  <div className="min-w-0 flex-1">
                    <div className="text-sm font-semibold">{clean(f.name)}</div>
                    <div className="text-xs text-slate-500">{f.description || FEATURE_HELP[f.key]}</div>
                  </div>
                  <Toggle on={p.features.includes(f.key)} onChange={(v) => toggle(f.key, v)} label={`${clean(f.name)} in ${p.name}`} />
                </li>
              ))}
            </ul>
          </Panel>
        ))}
      </div>
    </div>
  );
}
