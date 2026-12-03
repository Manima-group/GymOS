"use client";
import { motion } from "framer-motion";
import type { ComponentType } from "react";
import { cx } from "./ui";

/** Pill tabs with a sliding highlight. */
export function Tabs<T extends string>({ value, onChange, tabs, id }: {
  value: T; onChange: (v: T) => void; id: string;
  tabs: { key: T; label: string; icon?: ComponentType<{ className?: string }>; count?: number }[];
}) {
  return (
    <div className="mb-6 flex gap-1 overflow-x-auto rounded-2xl bg-white p-1 shadow-soft ring-1 ring-slate-200/70 sm:inline-flex">
      {tabs.map((t) => (
        <button key={t.key} onClick={() => onChange(t.key)}
          className={cx("relative inline-flex shrink-0 items-center gap-2 rounded-xl px-4 py-2 text-sm font-semibold transition-colors",
            value === t.key ? "text-white" : "text-slate-600 hover:bg-brand-50 hover:text-brand-700")}>
          {value === t.key && <motion.span layoutId={`tab-${id}`} className="absolute inset-0 rounded-xl bg-ink" transition={{ type: "spring", stiffness: 500, damping: 38 }} />}
          {t.icon && <t.icon className="relative h-4 w-4" />}
          <span className="relative">{t.label}</span>
          {t.count !== undefined && <span className={cx("relative rounded-full px-1.5 text-xs", value === t.key ? "bg-white/20" : "bg-slate-100")}>{t.count}</span>}
        </button>
      ))}
    </div>
  );
}
