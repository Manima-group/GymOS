"use client";
/** Member app pack (feature member_engage): types, weekly streak, milestones and nudges. */
import { motion } from "framer-motion";
import { Check, Flame, Medal, Target, Trophy } from "lucide-react";
import { useState } from "react";
import { cx, useSubmit } from "./ui";
import { api } from "@/lib/api";

export type Milestone = { key: string; kind: "visits" | "streak"; value: number; title: string };
export type Plan = { id: number; name: string; duration_days: number; visit_limit: number | null; price: number;
  admission_fee: number; per_month: number; description: string };
export type Boost = {
  member_id: number; org_id: number; gym: string; branch: { id: number; name: string; code: string };
  streak: { goal: number; this_week: number; week_days: boolean[]; current: number; best: number; days_left_in_week: number };
  totals: { visits: number; this_month: number; last_visit: string | null; days_since: number | null };
  milestones: Milestone[];
  next_milestone: { kind: string; value: number; title: string; have: number; left: number; progress: number } | null;
  crowd: { inside: number; level: "quiet" | "moderate" | "busy"; hours: { hour: number; avg: number }[]; now_hour: number;
    quiet_hour: number | null; busy_hour: number | null; has_history: boolean };
  nudges: { kind: string; tone: string; text: string }[];
  workout: { plan_title: string; day_index: number; day_count: number; title: string;
    items: { name: string; sets?: string | number; reps?: string | number; rest?: string; notes?: string }[] } | null;
  renew: { plans: Plan[]; pay_online: boolean; current_plan_id: number | null;
    requested: { id: number; plan_id: number; at: string } | null;
    upcoming: { plan_name: string; start_date: string; end_date: string; amount_due: number } | null };
};

const DAY_LETTERS = ["M", "T", "W", "T", "F", "S", "S"];

export function StreakCard({ b, onChange }: { b: Boost; onChange: () => void }) {
  const s = b.streak;
  const [editing, setEditing] = useState(false);
  const { busy, run } = useSubmit();
  const today = 7 - s.days_left_in_week;  // the gym's day, not the phone's
  const met = s.this_week >= s.goal;
  const setGoal = (g: number) => run(async () => {
    await api("/me/goal", { method: "PUT", org: false, body: { member_id: b.member_id, weekly_goal: g } });
    setEditing(false);
    onChange();
  });
  return (
    <section className="rounded-3xl bg-white p-5 shadow-soft ring-1 ring-slate-200/70">
      <div className="flex items-start justify-between gap-3">
        <div className="flex items-center gap-3">
          <div className={cx("grid h-14 w-14 place-items-center rounded-2xl",
            s.current ? "bg-gradient-to-br from-amber-400 to-brand-600 text-white shadow-glow" : "bg-slate-100 text-slate-400")}>
            <Flame className="h-7 w-7" />
          </div>
          <div>
            <div className="font-display text-3xl font-bold leading-none">
              {s.current}<span className="ml-1 text-base font-semibold text-slate-500">{s.current === 1 ? "week" : "weeks"}</span>
            </div>
            <div className="mt-1 text-xs text-slate-500">workout streak · best {s.best}</div>
          </div>
        </div>
        <button onClick={() => setEditing((e) => !e)} aria-expanded={editing}
          className="flex items-center gap-1 rounded-full bg-slate-100 px-3 py-1.5 text-xs font-semibold text-slate-600 hover:bg-slate-200">
          <Target className="h-3.5 w-3.5" />Goal {s.goal}× a week
        </button>
      </div>
      {editing && (
        <div className="mt-4 rounded-2xl bg-slate-50 p-3">
          <div className="mb-2 text-xs font-semibold text-slate-500">Workouts per week</div>
          <div className="flex gap-1.5">
            {[1, 2, 3, 4, 5, 6, 7].map((g) => (
              <button key={g} disabled={busy} onClick={() => setGoal(g)}
                className={cx("h-9 flex-1 rounded-xl text-sm font-bold transition",
                  g === s.goal ? "bg-brand-500 text-white" : "bg-white text-slate-700 ring-1 ring-slate-200 hover:ring-brand-300")}>{g}</button>
            ))}
          </div>
        </div>
      )}
      <div className="mt-5 flex justify-between">
        {DAY_LETTERS.map((d, i) => (
          <motion.div key={i} initial={{ scale: 0.6, opacity: 0 }} animate={{ scale: 1, opacity: 1 }} transition={{ delay: 0.04 * i }}
            className={cx("grid h-9 w-9 place-items-center rounded-full text-xs font-bold",
              s.week_days[i] ? "bg-brand-500 text-white"
                : i === today ? "bg-white text-brand-600 ring-2 ring-brand-300"
                  : "bg-slate-50 text-slate-400 ring-1 ring-slate-200")}>
            {s.week_days[i] ? <Check className="h-4 w-4" strokeWidth={3} /> : d}
          </motion.div>
        ))}
      </div>
      <div className="mt-4">
        <div className="mb-1.5 flex justify-between text-xs">
          <span className="font-semibold text-slate-700">{met ? "Goal done this week" : `${s.this_week} of ${s.goal} this week`}</span>
          <span className="text-slate-400">{s.days_left_in_week} {s.days_left_in_week === 1 ? "day" : "days"} left</span>
        </div>
        <div className="h-2 overflow-hidden rounded-full bg-slate-100">
          <motion.div className="h-full rounded-full bg-gradient-to-r from-amber-400 to-brand-500"
            initial={{ width: 0 }} animate={{ width: `${Math.min(100, (s.this_week / s.goal) * 100)}%` }} transition={{ duration: 0.7 }} />
        </div>
      </div>
    </section>
  );
}

export function Milestones({ b }: { b: Boost }) {
  const n = b.next_milestone;
  return (
    <section className="rounded-3xl bg-white p-5 shadow-soft ring-1 ring-slate-200/70">
      <div className="flex items-center justify-between">
        <h3 className="font-semibold">Milestones</h3>
        <span className="text-xs text-slate-500">{b.totals.visits} workouts in total</span>
      </div>
      {n && (
        <div className="mt-3 rounded-2xl bg-slate-50 p-3">
          <div className="flex justify-between text-sm"><span className="font-semibold">Next: {n.title}</span>
            <span className="text-slate-500">{n.left} to go</span></div>
          <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-white">
            <motion.div className="h-full rounded-full bg-emerald-500" initial={{ width: 0 }}
              animate={{ width: `${Math.round(n.progress * 100)}%` }} transition={{ duration: 0.7 }} />
          </div>
        </div>
      )}
      {b.milestones.length > 0 ? (
        <div className="-mx-1 mt-3 flex gap-2 overflow-x-auto px-1 pb-1">
          {[...b.milestones].reverse().map((m) => (
            <div key={m.key} className="flex w-20 shrink-0 flex-col items-center gap-1.5 rounded-2xl bg-amber-50 p-2.5 text-center ring-1 ring-amber-100">
              {m.kind === "streak" ? <Flame className="h-6 w-6 text-brand-500" /> : m.value >= 50 ? <Trophy className="h-6 w-6 text-amber-500" /> : <Medal className="h-6 w-6 text-amber-500" />}
              <span className="text-[11px] font-semibold leading-tight text-amber-900">{m.title}</span>
            </div>
          ))}
        </div>
      ) : <p className="mt-3 text-sm text-slate-500">Your first check-in earns your first badge.</p>}
    </section>
  );
}

const NUDGE_TONE: Record<string, string> = {
  red: "bg-red-50 text-red-800 ring-red-100", amber: "bg-amber-50 text-amber-900 ring-amber-100",
  brand: "bg-brand-50 text-brand-800 ring-brand-100", green: "bg-emerald-50 text-emerald-800 ring-emerald-100",
  slate: "bg-slate-50 text-slate-700 ring-slate-200",
};

export function Nudges({ b }: { b: Boost }) {
  const list = b.nudges.filter((n) => n.kind !== "dues");  // the membership card already shows dues
  if (!list.length) return null;
  return (
    <div className="space-y-2">
      {list.map((n) => (
        <div key={n.kind + n.text} className={cx("rounded-2xl px-4 py-3 text-sm font-medium ring-1", NUDGE_TONE[n.tone] ?? NUDGE_TONE.slate)}>{n.text}</div>
      ))}
    </div>
  );
}
