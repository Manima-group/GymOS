"use client";
import { useMemo, useState } from "react";
import { Search } from "lucide-react";
import { Callout, PageSkeleton, PageTitle, Panel, Pill, TextInput, Toggle, errText, useFeedback } from "@/components/admin/kit";
import { FEATURE_HELP, categoryMeta, sortCategories } from "@/components/admin/copy";
import { cx, useLoad } from "@/components/ui";
import { api } from "@/lib/api";

type F = { key: string; name: string; category: string; description?: string; is_globally_enabled: boolean };
const clean = (n: string) => n.replace(/\s*\(coming soon\)/i, "");

export default function GlobalFeatures() {
  const { toast, confirm } = useFeedback();
  const list = useLoad<F[]>(() => api("/platform/features", { org: false }));
  const [busy, setBusy] = useState<string | null>(null);
  const [q, setQ] = useState("");
  const groups = useMemo(() => {
    const g: Record<string, F[]> = {};
    (list.data ?? []).filter((f) => !q || clean(f.name).toLowerCase().includes(q.toLowerCase())).forEach((f) => (g[f.category] ??= []).push(f));
    return sortCategories(Object.entries(g));
  }, [list.data, q]);
  if (!list.data) return <PageSkeleton />;
  const off = list.data.filter((f) => !f.is_globally_enabled).length;

  const flip = async (f: F, on: boolean) => {
    if (!on && !(await confirm({
      title: `Turn off "${clean(f.name)}" for every gym?`,
      body: "No gym will be able to use it, whatever their plan, until you switch it back on. Use this only for emergencies, like a broken integration.",
      danger: true, confirm: "Turn off for everyone",
    }))) return;
    setBusy(f.key);
    try {
      await api(`/platform/features/${f.key}`, { org: false, method: "PATCH", body: { enabled: on } });
      toast(`${clean(f.name)} ${on ? "is back on" : "turned off"} for every gym`); list.reload();
    } catch (e) { toast(errText(e), "error"); } finally { setBusy(null); }
  };

  return (
    <>
      <PageTitle title="Features for everyone" subtitle="An emergency on/off switch for each feature across all gyms. Normally everything here stays on; plans and per-gym settings decide who gets what." />
      {off > 0 && <div className="mb-6"><Callout tone="warn" title={`${off} feature${off > 1 ? "s are" : " is"} switched off for every gym`}>Gyms can&apos;t use these even if their plan includes them.</Callout></div>}
      <div className="relative mb-6 max-w-sm">
        <Search className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
        <TextInput className="pl-10" placeholder="Search features" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search features" />
      </div>
      <div className="adm-stagger space-y-6">
        {groups.map(([cat, fs]) => (
          <Panel key={cat} title={categoryMeta(cat).label} subtitle={categoryMeta(cat).help} pad={false}>
            <ul className="divide-y divide-slate-100 pt-2">
              {fs.map((f) => (
                <li key={f.key} className={cx("flex items-center gap-4 px-5 py-4", !f.is_globally_enabled && "bg-rose-50/40")}>
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-semibold">{clean(f.name)}</span>
                      {/coming soon/i.test(f.name) && <Pill tone="slate">Coming soon</Pill>}
                      {f.is_globally_enabled ? <Pill tone="green" dot>On</Pill> : <Pill tone="red" dot>Off for everyone</Pill>}
                    </div>
                    <p className="mt-0.5 text-sm text-slate-500">{f.description || FEATURE_HELP[f.key]}</p>
                  </div>
                  <Toggle on={f.is_globally_enabled} disabled={busy === f.key} onChange={(v) => flip(f, v)} label={`${clean(f.name)} for every gym`} />
                </li>
              ))}
            </ul>
          </Panel>
        ))}
      </div>
    </>
  );
}
