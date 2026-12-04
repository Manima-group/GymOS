"use client";
import { motion } from "framer-motion";
import { AlertTriangle, CalendarRange, ListTodo, TrendingDown, TrendingUp, Wallet } from "lucide-react";
import { useState } from "react";
import { DropoffList, ForecastView, TodoList, type Dropoff, type Forecast, type Today } from "@/components/insights";
import { PageHeader } from "@/components/shell";
import { Tabs } from "@/components/tabs";
import { ErrorBox, Skeleton, cx, useLoad } from "@/components/ui";
import { api, fmtDate, inr } from "@/lib/api";

type Week = { week_start: string; week_end: string; collected: number; collected_prev: number; collected_change_pct: number | null; checkins: number;
  busiest_hour_label: string; new_members: number; renewals: number; top_plan: string | null; dropping_off: number; overdue: number; anomalies: string[]; text: string };

export default function Insights() {
  const [tab, setTab] = useState<"today" | "dropoffs" | "money" | "week">("today");
  const today = useLoad<Today>(() => api("/insights/today"));
  const drops = useLoad<{ count: number; items: Dropoff[] }>(() => api("/insights/dropoffs"));
  return (
    <>
      <PageHeader title="Insights" subtitle="Who to contact today, who is slipping away, and the money coming in. Built from your own check-ins and payments." />
      <Tabs id="insights" value={tab} onChange={setTab} tabs={[
        { key: "today", label: "Today", icon: ListTodo, count: today.data?.count },
        { key: "dropoffs", label: "Going quiet", icon: TrendingDown, count: drops.data?.count },
        { key: "money", label: "Money ahead", icon: Wallet },
        { key: "week", label: "Last week", icon: CalendarRange },
      ]} />
      <motion.div key={tab} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.25 }}>
        {tab === "today" && (today.data ? <TodoList data={today.data} onChange={today.reload} /> : <Loading error={today.error} />)}
        {tab === "dropoffs" && (drops.data ? <DropoffList items={drops.data.items} /> : <Loading error={drops.error} />)}
        {tab === "money" && <Money />}
        {tab === "week" && <LastWeek />}
      </motion.div>
    </>
  );
}

function Loading({ error }: { error: unknown }) {
  return error ? <ErrorBox error={error} /> : <div className="space-y-2">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-16 rounded-2xl" />)}</div>;
}

function Money() {
  const [days, setDays] = useState(30);
  const f = useLoad<Forecast>(() => api("/insights/forecast", { params: { days } }), [days]);
  return (
    <>
      <div className="mb-4 flex gap-2">
        {[30, 60, 90].map((d) => (
          <button key={d} onClick={() => setDays(d)} className={cx("rounded-full px-3.5 py-1.5 text-sm font-semibold ring-1 transition",
            days === d ? "bg-brand-500 text-white ring-brand-500" : "bg-white text-slate-600 ring-slate-200 hover:ring-slate-300")}>Next {d} days</button>
        ))}
      </div>
      {f.data ? <ForecastView f={f.data} /> : <Loading error={f.error} />}
    </>
  );
}

function LastWeek() {
  const w = useLoad<Week>(() => api("/insights/weekly"));
  if (!w.data) return <Loading error={w.error} />;
  const x = w.data;
  const up = (x.collected_change_pct ?? 0) >= 0;
  const tiles = [
    { label: "Check-ins", value: x.checkins }, { label: "New members", value: x.new_members },
    { label: "Renewals", value: x.renewals }, { label: "Busiest", value: x.busiest_hour_label || "—" },
  ];
  return (
    <div className="grid gap-6 lg:grid-cols-[1fr_360px]">
      <div className="space-y-4">
        <div className="rounded-3xl bg-white p-6 shadow-soft ring-1 ring-slate-200/70">
          <div className="text-sm text-slate-500">{fmtDate(x.week_start)} – {fmtDate(x.week_end)}</div>
          <div className="mt-1 flex flex-wrap items-baseline gap-3">
            <span className="font-display text-4xl font-bold">{inr(x.collected)}</span>
            {x.collected_change_pct !== null && (
              <span className={cx("inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-sm font-semibold", up ? "bg-emerald-50 text-emerald-700" : "bg-red-50 text-red-700")}>
                {up ? <TrendingUp className="h-4 w-4" /> : <TrendingDown className="h-4 w-4" />}{Math.abs(x.collected_change_pct)}%
              </span>
            )}
          </div>
          <div className="text-sm text-slate-500">collected · {inr(x.collected_prev)} the week before</div>
          <div className="mt-6 grid grid-cols-2 gap-3 sm:grid-cols-4">
            {tiles.map((t) => <div key={t.label} className="rounded-2xl bg-slate-50 p-3.5"><div className={cx("font-display font-bold", typeof t.value === "string" ? "whitespace-nowrap pt-1.5 text-lg" : "text-2xl")}>{t.value}</div><div className="text-xs text-slate-500">{t.label}</div></div>)}
          </div>
          {x.top_plan && <p className="mt-4 text-sm text-slate-600">Best-selling plan: <b>{x.top_plan}</b></p>}
        </div>
        {(x.anomalies.length > 0 || x.dropping_off > 0 || Number(x.overdue) > 0) && (
          <div className="rounded-3xl bg-amber-50 p-5 ring-1 ring-amber-200">
            <div className="flex items-center gap-2 font-semibold text-amber-900"><AlertTriangle className="h-4 w-4" />Worth a look</div>
            <ul className="mt-2 space-y-1 text-sm text-amber-900">
              {x.dropping_off > 0 && <li>• {x.dropping_off} members are going quiet</li>}
              {Number(x.overdue) > 0 && <li>• {inr(x.overdue)} is overdue</li>}
              {x.anomalies.map((a) => <li key={a}>• {a}</li>)}
            </ul>
          </div>
        )}
      </div>
      <div>
        <div className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-400">Sent to you every Monday</div>
        <div className="rounded-3xl bg-[#e7ddd3] p-4">
          <div className="ml-auto max-w-[300px] rounded-2xl rounded-tr-sm bg-[#d9fdd3] p-3 text-sm leading-relaxed text-slate-800 shadow-sm">
            <b>Gym-OS weekly report</b><br />{x.text}
            <div className="mt-1 text-right text-[10px] text-slate-500">Mon 9:00 AM ✓✓</div>
          </div>
        </div>
      </div>
    </div>
  );
}
