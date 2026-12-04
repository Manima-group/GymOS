"use client";
/** Member app: how busy the gym is now, and today's workout from the member's plan. */
import { motion } from "framer-motion";
import { Dumbbell, Users } from "lucide-react";
import { cx } from "./ui";
import type { Boost } from "./me-boost";

const hourLabel = (h: number) => `${h % 12 || 12} ${h < 12 ? "AM" : "PM"}`;

const LEVEL = {
  quiet: { text: "Quiet now", tone: "bg-emerald-50 text-emerald-700 ring-emerald-200", bar: "bg-emerald-500" },
  moderate: { text: "A few people", tone: "bg-amber-50 text-amber-800 ring-amber-200", bar: "bg-amber-500" },
  busy: { text: "Busy now", tone: "bg-red-50 text-red-700 ring-red-200", bar: "bg-red-500" },
} as const;

export function CrowdCard({ b }: { b: Boost }) {
  const c = b.crowd;
  const lv = LEVEL[c.level];
  const peak = Math.max(1, ...c.hours.map((h) => h.avg));
  return (
    <section className="rounded-3xl bg-white p-5 shadow-soft ring-1 ring-slate-200/70">
      <div className="flex items-center justify-between gap-3">
        <div className="flex items-center gap-2 font-semibold"><Users className="h-4 w-4 text-slate-500" />How busy is the gym?</div>
        <span className={cx("rounded-full px-2.5 py-1 text-xs font-semibold ring-1", lv.tone)}>{lv.text}</span>
      </div>
      <p className="mt-1 text-xs text-slate-500">{b.branch.name} · about {c.inside} {c.inside === 1 ? "person" : "people"} checked in during the last 90 minutes</p>
      {c.has_history ? (
        <>
          <div className="mt-4 flex h-24 items-end gap-[3px]" role="img" aria-label="Usual check-ins by hour for today">
            {c.hours.map((h, i) => (
              <div key={h.hour} className="flex h-full flex-1 items-end">
                <motion.div initial={{ height: 0 }} animate={{ height: `${Math.max(4, (h.avg / peak) * 100)}%` }} transition={{ delay: 0.02 * i, duration: 0.4 }}
                  className={cx("w-full rounded-t-[3px]", h.hour === c.now_hour ? lv.bar : h.hour === c.quiet_hour ? "bg-emerald-300" : "bg-slate-200")} />
              </div>
            ))}
          </div>
          <div className="mt-1 flex justify-between text-[10px] text-slate-400"><span>5 AM</span><span>12 PM</span><span>10 PM</span></div>
          <div className="mt-3 grid grid-cols-2 gap-2 text-xs">
            {c.quiet_hour !== null && <div className="rounded-xl bg-emerald-50 p-2.5 text-emerald-800">Quietest later today<b className="block text-sm">{hourLabel(c.quiet_hour)}</b></div>}
            {c.busy_hour !== null && <div className="rounded-xl bg-slate-50 p-2.5 text-slate-700">Usually busiest<b className="block text-sm">{hourLabel(c.busy_hour)}</b></div>}
          </div>
        </>
      ) : <p className="mt-3 text-sm text-slate-500">The usual busy hours show here after a few weeks of check-ins.</p>}
    </section>
  );
}

export function WorkoutToday({ b }: { b: Boost }) {
  const w = b.workout;
  if (!w) return null;
  return (
    <section className="overflow-hidden rounded-3xl bg-white shadow-soft ring-1 ring-slate-200/70">
      <div className="flex items-center gap-3 bg-ink p-5 text-white">
        <div className="grid h-11 w-11 place-items-center rounded-2xl bg-white/10"><Dumbbell className="h-5 w-5" /></div>
        <div className="min-w-0">
          <div className="text-xs uppercase tracking-wider text-white/60">Today&apos;s workout · day {w.day_index + 1} of {w.day_count}</div>
          <div className="truncate font-display text-lg font-bold">{w.title}</div>
        </div>
      </div>
      <ul className="divide-y divide-slate-100 px-5">
        {w.items.map((it, i) => (
          <li key={i} className="flex items-center justify-between gap-3 py-3 text-sm">
            <span className="font-medium text-slate-800">{it.name}</span>
            <span className="shrink-0 text-slate-500">{[it.sets, it.reps].filter(Boolean).join(" × ")}</span>
          </li>
        ))}
      </ul>
      <div className="px-5 pb-4 text-xs text-slate-400">From {w.plan_title}. The next day comes up after each gym visit.</div>
    </section>
  );
}
