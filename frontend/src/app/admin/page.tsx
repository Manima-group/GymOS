"use client";
import Link from "next/link";
import { ArrowRight, BadgeIndianRupee, Building2, CalendarClock, CheckCircle2, ChevronRight, CircleAlert, Info, PartyPopper, TrendingUp, Users } from "lucide-react";
import { Avatar, Btn, EmptyState, Help, Kpi, PageSkeleton, PageTitle, Panel, Pill, StatusPill, rupees } from "@/components/admin/kit";
import { STATUS, STATUS_ORDER, timeAgo } from "@/components/admin/copy";
import { ErrorBox, cx, useLoad } from "@/components/ui";
import { api } from "@/lib/api";
import { useSession } from "@/lib/session";

type Item = { level: "danger" | "warn" | "info"; code: string; text: string };
type Row = { id: number; name: string; status: string; plan: string; items: Item[] };
type Dash = {
  tenants_total: number; by_status: Record<string, number>; by_plan: Record<string, number>; mrr: number; arr: number;
  collected_this_month: number; members_total: number; needs_attention: Row[];
  recent_signups: { id: number; name: string; status: string; plan: string; created_at: string }[];
};

const LEVEL = {
  danger: { icon: CircleAlert, cls: "bg-rose-50 text-rose-600 ring-rose-100", label: "Urgent" },
  warn: { icon: CalendarClock, cls: "bg-amber-50 text-amber-600 ring-amber-100", label: "This week" },
  info: { icon: Info, cls: "bg-sky-50 text-sky-600 ring-sky-100", label: "Good to know" },
};
const BAR: Record<string, string> = { trial: "bg-sky-400", active: "bg-emerald-500", past_due: "bg-amber-400", suspended: "bg-rose-500", cancelled: "bg-slate-300" };

function greeting() {
  const h = new Date().getHours();
  return h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
}

export default function AdminHome() {
  const { me } = useSession();
  const d = useLoad<Dash>(() => api("/platform/dashboard", { org: false }));
  if (d.loading && !d.data) return <PageSkeleton />;
  if (d.error) return <ErrorBox error={d.error} />;
  const x = d.data!;
  const s = x.by_status;
  const paying = (s.active ?? 0) + (s.past_due ?? 0);
  const urgent = x.needs_attention.filter((r) => r.items.some((i) => i.level === "danger")).length;

  return (
    <>
      <PageTitle
        eyebrow={new Date().toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "long" })}
        title={`${greeting()}, ${me?.full_name?.split(" ")[0] ?? "there"}`}
        subtitle={urgent
          ? `${urgent} gym${urgent > 1 ? "s need" : " needs"} your attention today. Everything else is below.`
          : "All gyms are in good shape. Here is how Gym-OS is doing."}
        action={<Link href="/admin/tenants?new=1"><Btn><Building2 className="h-4 w-4" />Add a gym</Btn></Link>}
      />

      <div className="adm-stagger grid grid-cols-2 gap-3 sm:gap-4 lg:grid-cols-4">
        <Kpi label="Monthly income" value={Number(x.mrr)} format={rupees} icon={<TrendingUp className="h-4 w-4" />}
          help="What all paying gyms are worth to Manima every month (active + overdue gyms). Yearly plans are divided by 12."
          sub={<>About <b className="text-slate-700">{rupees(Number(x.arr))}</b> a year</>} />
        <Kpi label="Collected this month" value={Number(x.collected_this_month)} format={rupees} accent="green"
          icon={<BadgeIndianRupee className="h-4 w-4" />} help="Money you actually recorded as received this calendar month: subscriptions and message credits." />
        <Kpi label="Paying gyms" value={paying} accent="blue" icon={<Building2 className="h-4 w-4" />}
          help="Gyms on a paid plan right now, including ones whose payment is a few days late."
          sub={<>{s.trial ?? 0} more on free trial</>} />
        <Kpi label="Gym members" value={x.members_total} accent="violet" icon={<Users className="h-4 w-4" />}
          help="Total people that all gyms manage in Gym-OS." sub={<>across {x.tenants_total} gyms</>} />
      </div>

      <div className="mt-6 grid items-start gap-6 lg:grid-cols-3">
        <Panel className="adm-fade-up lg:col-span-2" pad={false}
          title={<span className="flex items-center gap-2">Needs your attention {x.needs_attention.length > 0 && <Pill tone="orange">{x.needs_attention.length}</Pill>}</span>}
          subtitle="Most urgent first. Click a gym to fix it."
          action={<Link href="/admin/tenants" className="text-sm font-semibold text-brand-600 hover:text-brand-700">All gyms →</Link>}>
          {x.needs_attention.length === 0 ? (
            <EmptyState icon={<PartyPopper className="h-6 w-6" />} title="Nothing needs you right now"
              text="No overdue payments, no trials ending this week and nobody is near their plan limits." />
          ) : (
            <ul className="adm-stagger divide-y divide-slate-100 pt-2">
              {x.needs_attention.map((r) => {
                const top = r.items[0];
                const L = LEVEL[top.level];
                return (
                  <li key={r.id}>
                    <Link href={`/admin/tenants/${r.id}`} className="group flex items-center gap-4 px-5 py-3.5 transition hover:bg-slate-50">
                      <span className={cx("grid h-10 w-10 shrink-0 place-items-center rounded-xl ring-1 ring-inset", L.cls)}><L.icon className="h-5 w-5" /></span>
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-semibold text-slate-900">{r.name}</span>
                          <StatusPill status={r.status} />
                        </div>
                        <div className="mt-0.5 truncate text-sm text-slate-600">{top.text}</div>
                        {r.items.length > 1 && <div className="text-xs text-slate-400">+ {r.items.length - 1} more: {r.items.slice(1).map((i) => i.text).join(" · ")}</div>}
                      </div>
                      <ChevronRight className="h-5 w-5 shrink-0 text-slate-300 transition group-hover:translate-x-0.5 group-hover:text-slate-500" />
                    </Link>
                  </li>
                );
              })}
            </ul>
          )}
        </Panel>

        <div className="space-y-6">
          <Panel className="adm-fade-up" title={<span className="flex items-center gap-1.5">Gyms by status <Help text="Every gym is always in exactly one of these stages. Click one to see those gyms." /></span>}>
            <div className="flex h-3 w-full overflow-hidden rounded-full bg-slate-100">
              {STATUS_ORDER.map((k) => x.tenants_total > 0 && (s[k] ?? 0) > 0 && (
                <div key={k} className={cx("adm-grow h-full", BAR[k])} style={{ width: `${((s[k] ?? 0) / x.tenants_total) * 100}%` }} />
              ))}
            </div>
            <ul className="mt-4 space-y-1">
              {STATUS_ORDER.map((k) => (
                <li key={k}>
                  <Link href={`/admin/tenants?status=${k}`} className="group flex items-center gap-3 rounded-lg px-2 py-1.5 text-sm transition hover:bg-slate-50">
                    <span className={cx("h-2.5 w-2.5 rounded-full", BAR[k])} />
                    <span className="flex-1">
                      <span className="font-medium text-slate-800">{STATUS[k].label}</span>
                      <span className="ml-2 text-xs text-slate-400">{STATUS[k].short}</span>
                    </span>
                    <span className="adm-num font-bold text-slate-900">{s[k] ?? 0}</span>
                    <ArrowRight className="h-3.5 w-3.5 text-slate-300 opacity-0 transition group-hover:opacity-100" />
                  </Link>
                </li>
              ))}
            </ul>
          </Panel>

          <Panel className="adm-fade-up" title="How a gym moves through Gym-OS">
            <ol className="relative space-y-4 pl-6 text-sm before:absolute before:left-[7px] before:top-1 before:h-[calc(100%-8px)] before:w-px before:bg-slate-200">
              {[
                ["Free trial", "Gym signs up or you add them. They use everything in their plan for free."],
                ["Active", "You record their first payment. They keep running until the paid-until date."],
                ["Payment overdue", "Paid period ended. A few grace days to pay before they are paused."],
                ["Paused", "Staff can't log in until you record a payment. Data stays safe."],
              ].map(([t, b], i) => (
                <li key={t} className="relative">
                  <span className={cx("absolute -left-6 top-0.5 grid h-3.5 w-3.5 place-items-center rounded-full ring-4 ring-white", ["bg-sky-400", "bg-emerald-500", "bg-amber-400", "bg-rose-500"][i])} />
                  <div className="font-semibold text-slate-800">{t}</div>
                  <div className="text-slate-500">{b}</div>
                </li>
              ))}
            </ol>
          </Panel>

          <Panel className="adm-fade-up" pad={false} title="Newest gyms">
            {x.recent_signups.length ? (
              <ul className="divide-y divide-slate-100 pt-2">
                {x.recent_signups.map((g) => (
                  <li key={g.id}>
                    <Link href={`/admin/tenants/${g.id}`} className="flex items-center gap-3 px-5 py-3 transition hover:bg-slate-50">
                      <Avatar name={g.name} size="sm" />
                      <div className="min-w-0 flex-1">
                        <div className="truncate text-sm font-semibold text-slate-900">{g.name}</div>
                        <div className="text-xs text-slate-500">{g.plan} · joined {timeAgo(g.created_at)}</div>
                      </div>
                      <StatusPill status={g.status} />
                    </Link>
                  </li>
                ))}
              </ul>
            ) : <EmptyState icon={<CheckCircle2 className="h-6 w-6" />} title="No gyms yet" text="Add your first gym to get started." />}
          </Panel>
        </div>
      </div>
    </>
  );
}
