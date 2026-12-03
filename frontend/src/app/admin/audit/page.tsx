"use client";
import Link from "next/link";
import { useMemo, useState } from "react";
import { CreditCard, Eye, History, Search, Settings2, ToggleRight, Users } from "lucide-react";
import { EmptyState, PageSkeleton, PageTitle, Panel, SelectInput, TextInput } from "@/components/admin/kit";
import { auditSentence } from "@/components/admin/copy";
import { cx, useLoad } from "@/components/ui";
import { api, fmtDate, fmtTime } from "@/lib/api";

type A = { id: number; org_id: number | null; org_name: string | null; user_name: string | null; action: string; entity: string; entity_id: string; data: Record<string, unknown>; at: string };
type F = { key: string; name: string };

const KINDS: Record<string, { label: string; icon: typeof History; cls: string; match: (a: string) => boolean }> = {
  money: { label: "Payments & credits", icon: CreditCard, cls: "bg-emerald-50 text-emerald-600", match: (a) => a.startsWith("saas.") },
  features: { label: "Feature changes", icon: ToggleRight, cls: "bg-violet-50 text-violet-600", match: (a) => a.includes("feature") },
  support: { label: "Support visits", icon: Eye, cls: "bg-sky-50 text-sky-600", match: (a) => a.startsWith("support.") },
  staff: { label: "Done by gym staff", icon: Users, cls: "bg-amber-50 text-amber-600", match: (a) => /^(member|payment|subscription|branch|staff)\./.test(a) },
  gym: { label: "Gym settings", icon: Settings2, cls: "bg-slate-100 text-slate-500", match: (a) => a.startsWith("tenant.") && !a.includes("feature") },
};
const kindOf = (a: string) => Object.entries(KINDS).find(([, k]) => k.match(a))?.[0] ?? "gym";

export default function Audit() {
  const list = useLoad<A[]>(() => api("/platform/audit", { org: false, params: { limit: 300 } }));
  const feats = useLoad<F[]>(() => api("/platform/features", { org: false }));
  const [q, setQ] = useState("");
  const [kind, setKind] = useState("");
  const fname = (k: string) => (feats.data?.find((f) => f.key === k)?.name ?? k).replace(/\s*\(coming soon\)/i, "");
  const rows = useMemo(() => (list.data ?? []).filter((a) =>
    (!kind || kindOf(a.action) === kind) &&
    (!q || `${a.org_name} ${a.user_name} ${auditSentence(a, fname)}`.toLowerCase().includes(q.toLowerCase()))),
  // eslint-disable-next-line react-hooks/exhaustive-deps
  [list.data, feats.data, q, kind]);
  const byDay = useMemo(() => {
    const g: [string, A[]][] = [];
    rows.forEach((a) => { const d = fmtDate(a.at); const last = g[g.length - 1]; if (last && last[0] === d) last[1].push(a); else g.push([d, [a]]); });
    return g;
  }, [rows]);
  if (!list.data) return <PageSkeleton />;

  return (
    <>
      <PageTitle title="Activity log" subtitle="Every important change in Gym-OS, by the Manima team and by gym staff, in plain words. Newest first." />
      <Panel className="adm-fade-up" pad={false}>
        <div className="flex flex-col gap-3 border-b border-slate-100 p-4 sm:flex-row">
          <div className="relative flex-1">
            <Search className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
            <TextInput className="pl-10" placeholder="Search by gym, person or change" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search activity" />
          </div>
          <SelectInput className="sm:w-52" value={kind} onChange={(e) => setKind(e.target.value)} aria-label="Type of change">
            <option value="">All changes</option>
            {Object.entries(KINDS).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}
          </SelectInput>
        </div>
        {byDay.length ? byDay.map(([day, items]) => (
          <div key={day}>
            <div className="sticky top-[61px] z-[1] bg-slate-50/95 px-5 py-2 text-xs font-bold uppercase tracking-wider text-slate-400 backdrop-blur">{day}</div>
            <ul className="divide-y divide-slate-100">
              {items.map((a) => { const K = KINDS[kindOf(a.action)]; return (
                <li key={a.id} className="flex items-start gap-4 px-5 py-3.5">
                  <span className={cx("grid h-9 w-9 shrink-0 place-items-center rounded-xl", K.cls)}><K.icon className="h-4 w-4" /></span>
                  <div className="min-w-0 flex-1">
                    <div className="text-sm text-slate-900">
                      {a.org_id ? <Link href={`/admin/tenants/${a.org_id}`} className="font-semibold text-brand-700 hover:underline">{a.org_name ?? `Gym #${a.org_id}`}</Link> : <span className="font-semibold">All gyms</span>}
                      <span className="text-slate-400"> · </span>{auditSentence(a, fname)}
                    </div>
                    <div className="text-xs text-slate-500">by {a.user_name ?? "System"} at {fmtTime(a.at)}</div>
                  </div>
                </li>
              ); })}
            </ul>
          </div>
        )) : <EmptyState icon={<History className="h-6 w-6" />} title="Nothing found" text={q || kind ? "Try a different search." : "Changes will appear here."} />}
      </Panel>
    </>
  );
}
