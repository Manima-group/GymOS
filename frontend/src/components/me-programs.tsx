"use client";
import { AnimatePresence, motion } from "framer-motion";
import { Apple, CalendarDays, Dumbbell } from "lucide-react";
import { useState } from "react";
import { ProgressChips, type MeasureRow, type Progress } from "./member-programs";
import { PlanContent, type PlanContentT } from "./plan-view";
import { toast } from "./toast";
import { Badge, Button, Card, cx, useLoad, useSubmit } from "./ui";
import { api, fmtDate, fmtTime } from "@/lib/api";

type MyClass = { id: number; name: string; gym: string; trainer_name: string | null; starts_at: string; duration_minutes: number; spots_left: number; my_booking: string | null };

/** Member app: book group classes for the next 7 days. Renders nothing if the gym doesn't run classes. */
export function MyClasses() {
  const list = useLoad<MyClass[]>(() => api("/me/classes", { org: false, params: { days: 7 } }), []);
  const [day, setDay] = useState<string | null>(null);
  if (!list.data?.length) return null;
  const key = (c: MyClass) => new Date(c.starts_at).toLocaleDateString("en-CA");
  const days = [...new Set(list.data.map(key))];
  const sel = day && days.includes(day) ? day : days[0];
  return (
    <Card title="Classes" subtitle="Tap to book your seat">
      <div className="-mx-1 mb-3 flex gap-1.5 overflow-x-auto px-1 pb-1">
        {days.map((d) => {
          const dt = new Date(d);
          return (
            <button key={d} onClick={() => setDay(d)} className={cx("flex min-w-14 flex-col items-center rounded-2xl px-3 py-2 text-xs font-semibold transition", d === sel ? "bg-slate-900 text-white" : "bg-slate-100 text-slate-600")}>
              {dt.toLocaleDateString("en-IN", { weekday: "short" })}<span className="font-display text-lg">{dt.getDate()}</span>
            </button>
          );
        })}
      </div>
      <ul className="space-y-2">
        <AnimatePresence mode="popLayout">
          {list.data.filter((c) => key(c) === sel).map((c) => <ClassRow key={c.id} c={c} onChange={list.reload} />)}
        </AnimatePresence>
      </ul>
    </Card>
  );
}

function ClassRow({ c, onChange }: { c: MyClass; onChange: () => void }) {
  const { busy, run } = useSubmit();
  const mine = c.my_booking === "booked" || c.my_booking === "waitlisted";
  return (
    <motion.li layout initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} className="flex items-center gap-3 rounded-2xl bg-slate-50 p-3">
      <div className="grid h-11 w-11 shrink-0 place-items-center rounded-xl bg-white text-center text-[11px] font-bold leading-tight shadow-soft">{fmtTime(c.starts_at)}</div>
      <div className="min-w-0 flex-1">
        <div className="truncate font-semibold">{c.name}</div>
        <div className="truncate text-xs text-slate-500">{c.duration_minutes} min{c.trainer_name ? ` · ${c.trainer_name}` : ""} · {c.spots_left ? `${c.spots_left} seats left` : "Full"}</div>
      </div>
      {mine ? (
        <div className="flex flex-col items-end gap-1">
          <Badge tone={c.my_booking === "booked" ? "green" : "amber"}>{c.my_booking === "booked" ? "Booked" : "Waitlist"}</Badge>
          <button className="text-xs font-semibold text-slate-500" disabled={busy} onClick={() => run(async () => { await api(`/me/classes/${c.id}/cancel`, { method: "POST", org: false }); toast.info("Booking cancelled"); onChange(); })}>Cancel</button>
        </div>
      ) : (
        <Button size="sm" loading={busy} variant={c.spots_left ? "primary" : "secondary"} onClick={() => run(async () => {
          try { const r = await api(`/me/classes/${c.id}/book`, { method: "POST", org: false }); toast.success(r.message); onChange(); }
          catch (e) { toast.error("Couldn't book", (e as Error).message); }
        })}>{c.spots_left ? "Book" : "Join waitlist"}</Button>
      )}
    </motion.li>
  );
}

type MPlan = { kind: string; title: string; notes: string; content: PlanContentT; assigned_by_name: string | null; start_date: string } | null;
type MyPlansT = { org_id: number; gym: string; workout: MPlan; diet: MPlan; measurements: MeasureRow[]; progress: Progress };

/** Member app: today's workout, diet chart and progress. Renders nothing if the gym doesn't use plans. */
export function MyPlans() {
  const list = useLoad<MyPlansT[]>(() => api("/me/plans", { org: false }), []);
  const [tab, setTab] = useState<"workout" | "diet">("workout");
  const g = list.data?.find((x) => x.workout || x.diet || x.measurements.length);
  if (!g) return null;
  const plan = g[tab] ?? g.workout ?? g.diet;
  const k = plan?.kind as "workout" | "diet" | undefined;
  return (
    <>
      {plan && (
        <Card title="My plan" action={g.workout && g.diet && (
          <div className="flex rounded-xl bg-slate-100 p-1 text-xs font-semibold">
            {([["workout", Dumbbell, "Workout"], ["diet", Apple, "Diet"]] as const).map(([v, I, l]) => (
              <button key={v} onClick={() => setTab(v)} className={cx("inline-flex items-center gap-1 rounded-lg px-2.5 py-1.5", k === v ? "bg-white shadow-soft" : "text-slate-500")}><I className="h-3.5 w-3.5" />{l}</button>
            ))}
          </div>
        )}>
          <div className="mb-3"><div className="font-semibold">{plan.title}</div><div className="text-xs text-slate-500">From {fmtDate(plan.start_date)}{plan.assigned_by_name ? ` · by ${plan.assigned_by_name}` : ""}</div></div>
          {plan.notes && <p className="mb-3 rounded-xl bg-amber-50 px-3 py-2 text-sm text-amber-900">{plan.notes}</p>}
          <PlanContent kind={plan.kind} content={plan.content} compact />
        </Card>
      )}
      {g.measurements.length > 0 && (
        <Card title="My progress" subtitle={`Last measured ${fmtDate(g.measurements[0].measured_on)}`}>
          {Object.keys(g.progress).length ? <ProgressChips progress={g.progress} /> : (
            <p className="flex items-center gap-2 text-sm text-slate-500"><CalendarDays className="h-4 w-4" />Weight {g.measurements[0].weight_kg ? `${Number(g.measurements[0].weight_kg)} kg` : "—"}. Your next check will show your progress.</p>
          )}
        </Card>
      )}
    </>
  );
}
