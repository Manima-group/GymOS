"use client";
import { motion } from "framer-motion";
import { Check, Copy, MapPin, ShieldCheck } from "lucide-react";
import { useState } from "react";
import { cx } from "./ui";
import { ROLE_LABEL, type StaffOrg } from "@/lib/session";

/** The gym's logo, or its first letter on a tile in the gym's colour. */
export function GymMark({ name, logoUrl, color, className }: { name: string; logoUrl?: string | null; color?: string | null; className?: string }) {
  if (logoUrl) {
    return <img src={logoUrl} alt="" className={cx("shrink-0 rounded-2xl bg-white object-contain p-1 ring-1 ring-slate-200", className)} />;
  }
  return (
    <span style={color ? { background: color } : undefined}
      className={cx("grid shrink-0 place-items-center rounded-2xl bg-gradient-to-br from-brand-400 to-brand-600 font-display font-bold text-white shadow-glow", className)}>
      {(name.trim()[0] ?? "G").toUpperCase()}
    </span>
  );
}

function CopyId({ value, tone = "dark" }: { value: string; tone?: "dark" | "light" }) {
  const [done, setDone] = useState(false);
  return (
    <button type="button" aria-label={`Copy ${value}`} title="Copy"
      onClick={() => navigator.clipboard?.writeText(value).then(() => { setDone(true); setTimeout(() => setDone(false), 1500); })}
      className={cx("rounded-lg p-1.5 transition", tone === "dark" ? "text-slate-400 hover:bg-white/10 hover:text-white" : "text-slate-400 hover:bg-slate-100 hover:text-slate-700")}>
      {done ? <Check className="h-3.5 w-3.5 text-emerald-400" /> : <Copy className="h-3.5 w-3.5" />}
    </button>
  );
}

/**
 * Staff ID card: gym, role and branch at a glance. It identifies the person; it doesn't grant anything.
 * What each role can do is always checked by the server.
 */
export function StaffIdCard({ org, name }: { org: StaffOrg; name: string }) {
  const branch = org.branch_name ?? (org.type === "multi" ? "All branches" : "Main branch");
  return (
    <motion.div initial={{ opacity: 0, y: 12, rotateX: 8 }} animate={{ opacity: 1, y: 0, rotateX: 0 }} transition={{ duration: 0.45, ease: [0.22, 1, 0.36, 1] }}
      className="relative mx-auto aspect-[1.586] w-full max-w-sm overflow-hidden rounded-[22px] bg-ink p-5 text-white shadow-lift ring-1 ring-white/10">
      <div className="pointer-events-none absolute -right-16 -top-20 h-56 w-56 rounded-full bg-brand-500/30 blur-3xl" />
      <div className="pointer-events-none absolute -bottom-24 -left-10 h-48 w-48 rounded-full bg-fuchsia-500/10 blur-3xl" />
      <div className="relative flex h-full flex-col">
        <div className="flex items-center gap-3">
          <GymMark name={org.name} logoUrl={org.logo_url} className="h-9 w-9 rounded-xl text-sm" />
          <div className="min-w-0 flex-1">
            <div className="truncate text-sm font-bold">{org.name}</div>
            <div className="font-mono text-[11px] tracking-[0.18em] text-brand-300">{org.gym_code}</div>
          </div>
          <span className="inline-flex items-center gap-1 rounded-full bg-white/10 px-2.5 py-1 text-[10px] font-semibold uppercase tracking-[0.14em] text-slate-200 ring-1 ring-white/10">
            <ShieldCheck className="h-3 w-3 text-brand-300" />Staff
          </span>
        </div>
        <div className="mt-auto">
          <div className="truncate font-display text-xl font-bold leading-tight">{name}</div>
          <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-slate-300">
            <span className="rounded-md bg-brand-500/20 px-2 py-0.5 font-semibold text-brand-200">{ROLE_LABEL[org.role] ?? org.role}</span>
            <span className="inline-flex items-center gap-1"><MapPin className="h-3 w-3" />{branch}</span>
          </div>
          <div className="mt-3 flex items-end justify-between gap-2 border-t border-white/10 pt-3">
            <div>
              <div className="text-[10px] font-semibold uppercase tracking-[0.16em] text-slate-500">Staff ID</div>
              <div className="font-mono text-base font-bold tracking-wider">{org.staff_id ?? "Manima support"}</div>
            </div>
            {org.staff_id && <CopyId value={org.staff_id} />}
          </div>
        </div>
      </div>
    </motion.div>
  );
}

/** Member ID chip used on member pages: POWERFIT-M00012 with a copy button. */
export function MemberIdChip({ id }: { id: string }) {
  return (
    <span className="inline-flex items-center gap-1 rounded-lg bg-slate-100 py-0.5 pl-2 pr-0.5 font-mono text-xs font-semibold tracking-wide text-slate-700 ring-1 ring-slate-200">
      {id}<CopyId value={id} tone="light" />
    </span>
  );
}
