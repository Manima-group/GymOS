"use client";
import { motion } from "framer-motion";
import { CalendarCheck, Check, CreditCard, Home, Lock, ShoppingBag, Users } from "lucide-react";
import { useId, useState } from "react";
import { cx } from "./ui";
import { MOTIONS, PAGE_ENTER, PAGE_SHOW, PRESETS, resolve, themeVars, type Colors, type GymTheme, type Motion } from "@/lib/theme";

/** A small working copy of the app in the given theme: click the menu to feel the motion. */
export function ThemePreview({ theme, className }: { theme: GymTheme; className?: string }) {
  const r = resolve(theme);
  const vars = themeVars(r) as React.CSSProperties;
  const [page, setPage] = useState("Members");
  const uid = useId();
  const items: [string, typeof Home][] = [["Home", Home], ["Check-ins", CalendarCheck], ["Members", Users], ["Payments", CreditCard], ["Shop", ShoppingBag]];
  return (
    <div style={vars} className={cx("grid overflow-hidden rounded-2xl ring-1 ring-slate-200 sm:grid-cols-[190px_minmax(0,1fr)]", className)}>
      <div className="sidebar-blue flex flex-col gap-0.5 p-3">
        <div className="mb-2 flex items-center gap-2 px-2 py-1 text-sm font-bold text-white">
          <span className="grid h-6 w-6 place-items-center rounded-lg bg-brand-500 text-[var(--brand-contrast)] shadow-glow"><Check className="h-3.5 w-3.5" /></span>Your gym
        </div>
        {items.map(([label, Icon]) => {
          const on = page === label;
          return (
            <button key={label} type="button" onClick={() => setPage(label)}
              className={cx("side-link group relative flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-sm font-medium transition-all", on && "is-active font-semibold")}>
              {on && <motion.span layoutId={`pv-${uid}`} className="side-active absolute inset-0 overflow-hidden rounded-lg" transition={{ type: "spring", stiffness: 500, damping: 38 }}><span key={page} className="side-active-fx" /></motion.span>}
              <Icon className="side-icon relative h-4 w-4" /><span className="relative">{label}</span>
            </button>
          );
        })}
      </div>
      <div className="min-w-0 space-y-3 p-4" style={{ background: "var(--app-canvas)" }}>
        <motion.div key={page + r.motion} initial={PAGE_ENTER[r.motion]} animate={PAGE_SHOW} transition={{ duration: 0.5, ease: [0.22, 1, 0.36, 1] }} className="space-y-3">
          <div className="flex items-center justify-between gap-2">
            <div className="font-display text-lg font-bold text-ink">{page}</div>
            <span className="rounded-lg bg-gradient-to-b from-brand-500 to-brand-600 px-3 py-1.5 text-xs font-semibold text-[var(--brand-contrast)] shadow-glow">+ Add</span>
          </div>
          <div className="grid grid-cols-2 gap-2">
            {[["Active", "412"], ["Collected", "₹18,400"]].map(([l, v]) => (
              <div key={l} className="rounded-xl bg-white p-3 shadow-soft"><div className="text-xs text-slate-500">{l}</div><div className="font-display text-lg font-bold text-ink">{v}</div></div>
            ))}
          </div>
          <div className="flex items-center gap-2 rounded-xl bg-white p-3 shadow-soft">
            <span className="grid h-7 w-7 place-items-center rounded-full bg-brand-50 text-xs font-bold text-brand-700">A</span>
            <span className="flex-1 text-sm font-medium">Anil Reddy</span>
            <span className="rounded-full bg-brand-50 px-2 py-0.5 text-xs font-semibold text-brand-700">Active</span>
          </div>
        </motion.div>
      </div>
    </div>
  );
}

/** Pick one of the ready-made themes (and "Custom colors" when it exists). */
export function ThemeCards({ value, onChange, allowed, custom, disabled }: {
  value: string; onChange: (id: string) => void; allowed?: string[]; custom?: Colors | null; disabled?: boolean;
}) {
  const list = [...PRESETS.map((p) => ({ id: p.id, name: p.name, colors: p.colors, motion: p.motion })),
    ...(custom ? [{ id: "custom", name: "Custom colors", colors: custom, motion: null as Motion | null }] : [])];
  return (
    <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
      {list.map((t) => {
        const locked = !!allowed && !allowed.includes(t.id);
        const on = value === t.id;
        return (
          <button key={t.id} type="button" disabled={disabled || locked} onClick={() => onChange(t.id)}
            className={cx("relative rounded-2xl bg-white p-3 text-left ring-1 transition-all duration-200 disabled:cursor-not-allowed",
              on ? "ring-2 ring-brand-500 shadow-soft" : "ring-slate-200 hover:-translate-y-0.5 hover:shadow-soft hover:ring-brand-300", locked && "opacity-45 hover:translate-y-0")}>
            <div className="flex h-9 overflow-hidden rounded-lg">
              <span className="flex-[1.6]" style={{ background: t.colors.menu }} /><span className="flex-1" style={{ background: t.colors.accent }} /><span className="flex-1 ring-1 ring-inset ring-slate-200" style={{ background: t.colors.tint }} />
            </div>
            <div className="mt-2 flex items-center gap-1.5 text-sm font-semibold">{t.name}{locked && <Lock className="h-3.5 w-3.5 text-slate-400" />}</div>
            <div className="text-xs text-slate-500">{t.motion ? MOTIONS.find((m) => m.id === t.motion)?.name + " motion" : "Set by Manima"}</div>
            {on && <span className="absolute right-2.5 top-2.5 grid h-5 w-5 place-items-center rounded-full bg-brand-500 text-[var(--brand-contrast)]"><Check className="h-3 w-3" /></span>}
          </button>
        );
      })}
    </div>
  );
}

export function MotionPicker({ value, onChange }: { value: Motion; onChange: (m: Motion) => void }) {
  return (
    <div className="flex flex-wrap gap-1.5">
      {MOTIONS.map((m) => (
        <button key={m.id} type="button" onClick={() => onChange(m.id)}
          className={cx("rounded-xl px-3 py-1.5 text-sm font-semibold ring-1 transition", value === m.id ? "bg-ink text-white ring-ink" : "bg-white text-slate-600 ring-slate-200 hover:bg-brand-50 hover:text-brand-700 hover:ring-brand-300")}>{m.name}</button>
      ))}
    </div>
  );
}

/** Three color pickers with hex fields. */
export function ColorTriple({ value, onChange }: { value: Colors; onChange: (c: Colors) => void }) {
  const rows: [keyof Colors, string, string][] = [["menu", "Menu color", "Sidebar background"], ["accent", "Highlight color", "Buttons, selected page, icons"], ["tint", "Background tint", "Soft page background"]];
  return (
    <div className="grid gap-2">
      {rows.map(([k, label, hint]) => (
        <label key={k} className="flex items-center gap-3 rounded-2xl bg-white p-3 ring-1 ring-slate-200">
          <input type="color" value={value[k]} onChange={(e) => onChange({ ...value, [k]: e.target.value })} aria-label={label}
            className="h-11 w-11 shrink-0 cursor-pointer rounded-xl border-0 bg-transparent p-0" />
          <span className="min-w-0">
            <span className="block text-sm font-semibold">{label}</span>
            <span className="block text-xs text-slate-500">{hint}</span>
            <input value={value[k]} onChange={(e) => /^#[0-9a-fA-F]{0,6}$/.test(e.target.value) && onChange({ ...value, [k]: e.target.value })}
              className="mt-1 w-24 rounded-md bg-slate-50 px-1.5 py-0.5 font-mono text-xs ring-1 ring-slate-200" aria-label={`${label} hex`} />
          </span>
        </label>
      ))}
    </div>
  );
}
