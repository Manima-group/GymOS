"use client";
import { Plus, Trash2 } from "lucide-react";
import { Button, Input, cx } from "./ui";

export type Exercise = { name: string; sets?: string | number; reps?: string | number; rest?: string; notes?: string };
export type WorkoutContent = { days: { title: string; items: Exercise[] }[] };
export type DietContent = { meals: { title: string; time?: string; items: string[] }[] };
export type PlanContentT = Partial<WorkoutContent & DietContent>;
export type Template = { id: number; kind: "workout" | "diet"; name: string; level: string; goal: string; description: string; content: PlanContentT; is_active: boolean };

/** Read-only view of a workout (days → exercises) or diet (meals → items). */
export function PlanContent({ kind, content, compact }: { kind: string; content: PlanContentT; compact?: boolean }) {
  if (kind === "diet") return (
    <ol className={cx("grid gap-3", !compact && "sm:grid-cols-2")}>
      {(content.meals ?? []).map((m, i) => (
        <li key={i} className="rounded-2xl bg-slate-50 p-4">
          <div className="flex items-baseline justify-between gap-2"><span className="font-semibold">{m.title}</span>{m.time && <span className="text-xs text-slate-500">{m.time}</span>}</div>
          <ul className="mt-2 space-y-1 text-sm text-slate-600">{m.items.map((x, j) => <li key={j} className="flex gap-2"><span className="text-brand-500">•</span>{x}</li>)}</ul>
        </li>
      ))}
    </ol>
  );
  return (
    <ol className={cx("grid gap-3", !compact && "sm:grid-cols-2")}>
      {(content.days ?? []).map((d, i) => (
        <li key={i} className="rounded-2xl bg-slate-50 p-4">
          <div className="font-semibold">{d.title}</div>
          <table className="mt-2 w-full text-sm">
            <tbody>
              {d.items.map((x, j) => (
                <tr key={j} className="border-t border-slate-200/70 first:border-0">
                  <td className="py-1.5 pr-2">{x.name}{x.notes && <div className="text-xs text-slate-400">{x.notes}</div>}</td>
                  <td className="whitespace-nowrap py-1.5 text-right text-slate-500">{[x.sets && `${x.sets}×`, x.reps].filter(Boolean).join("")}{x.rest ? ` · ${x.rest}` : ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </li>
      ))}
    </ol>
  );
}

export const emptyContent = (kind: string): PlanContentT =>
  kind === "diet" ? { meals: [{ title: "Breakfast", time: "8:00 AM", items: [""] }] } : { days: [{ title: "Day 1", items: [{ name: "", sets: 3, reps: "12", rest: "60s" }] }] };

/** Simple editor: add days/meals and rows, no JSON for the gym owner. */
export function PlanEditor({ kind, value, onChange }: { kind: string; value: PlanContentT; onChange: (v: PlanContentT) => void }) {
  if (kind === "diet") {
    const meals = value.meals ?? [];
    const set = (i: number, m: DietContent["meals"][number]) => onChange({ meals: meals.map((x, k) => (k === i ? m : x)) });
    return (
      <div className="space-y-3">
        {meals.map((m, i) => (
          <div key={i} className="space-y-2 rounded-2xl bg-slate-50 p-3">
            <div className="flex gap-2">
              <Input aria-label="Meal" value={m.title} onChange={(e) => set(i, { ...m, title: e.target.value })} placeholder="Breakfast" />
              <Input aria-label="Time" value={m.time ?? ""} onChange={(e) => set(i, { ...m, time: e.target.value })} placeholder="8:00 AM" className="w-32" />
              <Button type="button" size="sm" variant="ghost" aria-label="Remove meal" onClick={() => onChange({ meals: meals.filter((_, k) => k !== i) })}><Trash2 className="h-4 w-4" /></Button>
            </div>
            {m.items.map((x, j) => (
              <div key={j} className="flex gap-2 pl-3">
                <Input aria-label="Food" value={x} onChange={(e) => set(i, { ...m, items: m.items.map((y, k) => (k === j ? e.target.value : y)) })} placeholder="2 idli with sambar" />
                <Button type="button" size="sm" variant="ghost" aria-label="Remove food" onClick={() => set(i, { ...m, items: m.items.filter((_, k) => k !== j) })}><Trash2 className="h-4 w-4" /></Button>
              </div>
            ))}
            <button type="button" className="pl-3 text-sm font-semibold text-brand-600" onClick={() => set(i, { ...m, items: [...m.items, ""] })}>+ Add food</button>
          </div>
        ))}
        <Button type="button" variant="secondary" size="sm" onClick={() => onChange({ meals: [...meals, { title: "", time: "", items: [""] }] })}><Plus className="h-4 w-4" />Add meal</Button>
      </div>
    );
  }
  const days = value.days ?? [];
  const set = (i: number, d: WorkoutContent["days"][number]) => onChange({ days: days.map((x, k) => (k === i ? d : x)) });
  return (
    <div className="space-y-3">
      {days.map((d, i) => (
        <div key={i} className="space-y-2 rounded-2xl bg-slate-50 p-3">
          <div className="flex gap-2">
            <Input aria-label="Day" value={d.title} onChange={(e) => set(i, { ...d, title: e.target.value })} placeholder="Day 1 – Chest & triceps" />
            <Button type="button" size="sm" variant="ghost" aria-label="Remove day" onClick={() => onChange({ days: days.filter((_, k) => k !== i) })}><Trash2 className="h-4 w-4" /></Button>
          </div>
          {d.items.map((x, j) => {
            const setX = (n: Exercise) => set(i, { ...d, items: d.items.map((y, k) => (k === j ? n : y)) });
            return (
              <div key={j} className="grid grid-cols-[1fr_4rem_5rem_5rem_auto] gap-2 pl-3">
                <Input aria-label="Exercise" value={x.name} onChange={(e) => setX({ ...x, name: e.target.value })} placeholder="Bench press" />
                <Input aria-label="Sets" value={x.sets ?? ""} onChange={(e) => setX({ ...x, sets: e.target.value })} placeholder="Sets" />
                <Input aria-label="Reps" value={x.reps ?? ""} onChange={(e) => setX({ ...x, reps: e.target.value })} placeholder="Reps" />
                <Input aria-label="Rest" value={x.rest ?? ""} onChange={(e) => setX({ ...x, rest: e.target.value })} placeholder="Rest" />
                <Button type="button" size="sm" variant="ghost" aria-label="Remove exercise" onClick={() => set(i, { ...d, items: d.items.filter((_, k) => k !== j) })}><Trash2 className="h-4 w-4" /></Button>
              </div>
            );
          })}
          <button type="button" className="pl-3 text-sm font-semibold text-brand-600" onClick={() => set(i, { ...d, items: [...d.items, { name: "", sets: 3, reps: "12", rest: "60s" }] })}>+ Add exercise</button>
        </div>
      ))}
      <Button type="button" variant="secondary" size="sm" onClick={() => onChange({ days: [...days, { title: `Day ${days.length + 1}`, items: [{ name: "", sets: 3, reps: "12", rest: "60s" }] }] })}><Plus className="h-4 w-4" />Add day</Button>
    </div>
  );
}

/** Drop empty rows before saving. */
export function cleanContent(kind: string, v: PlanContentT): PlanContentT {
  if (kind === "diet") return { meals: (v.meals ?? []).map((m) => ({ ...m, items: m.items.filter((x) => x.trim()) })).filter((m) => m.title.trim() && m.items.length) };
  return { days: (v.days ?? []).map((d) => ({ ...d, items: d.items.filter((x) => x.name.trim()) })).filter((d) => d.title.trim() && d.items.length) };
}
