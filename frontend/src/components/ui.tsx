"use client";
/**
 * Gymozo design system. Every screen (gym app, member app, admin console) builds from these pieces,
 * so buttons, inputs, cards and dialogs look and behave the same everywhere.
 */
import { AnimatePresence, motion } from "framer-motion";
import { AlertCircle, ArrowRight, Inbox, Loader2, Lock, X } from "lucide-react";
import Link from "next/link";
import { createPortal } from "react-dom";
import {
  forwardRef, useEffect, useState, type ButtonHTMLAttributes, type ComponentType, type InputHTMLAttributes, type ReactNode,
  type SelectHTMLAttributes, type TextareaHTMLAttributes,
} from "react";
import { ApiError } from "@/lib/api";

export const cx = (...c: (string | false | null | undefined)[]) => c.filter(Boolean).join(" ");

/* ---------------- Buttons ---------------- */
type Variant = "primary" | "secondary" | "ghost" | "danger" | "dark" | "soft";
type BtnProps = ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; loading?: boolean; size?: "sm" | "md" | "lg" };

const VARIANT: Record<Variant, string> = {
  primary: "bg-gradient-to-b from-brand-500 to-brand-600 text-[var(--brand-contrast)] shadow-glow hover:from-brand-600 hover:to-brand-700 hover:-translate-y-px ring-1 ring-inset ring-white/10",
  secondary: "bg-white text-slate-800 ring-1 ring-inset ring-slate-200 shadow-soft hover:bg-brand-50 hover:text-brand-700 hover:ring-brand-300",
  ghost: "text-slate-600 hover:bg-brand-50 hover:text-brand-700",
  danger: "bg-red-600 text-white shadow-sm hover:bg-red-700",
  dark: "bg-ink text-white shadow-lift hover:bg-ink-3 hover:shadow-glow",
  soft: "bg-brand-50 text-brand-700 ring-1 ring-inset ring-brand-100 hover:bg-brand-100 hover:ring-brand-200",
};
const SIZE = { sm: "h-9 px-3 text-sm gap-1.5 rounded-lg", md: "h-11 px-4 text-sm gap-2 rounded-xl", lg: "h-13 px-6 text-base gap-2.5 rounded-2xl" };

export function buttonClass({ variant = "primary", size = "md", className }: { variant?: Variant; size?: "sm" | "md" | "lg"; className?: string } = {}) {
  return cx("inline-flex select-none items-center justify-center font-semibold transition-all duration-200 active:scale-[0.97]",
    "disabled:pointer-events-none disabled:opacity-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 focus-visible:ring-offset-2",
    SIZE[size], VARIANT[variant], className);
}

export function Button({ variant = "primary", loading, size = "md", className, children, disabled, ...p }: BtnProps) {
  return (
    <button {...p} disabled={disabled || loading} className={buttonClass({ variant, size, className })}>
      {loading && <Loader2 className="h-4 w-4 animate-spin" />}
      {children}
    </button>
  );
}

/** A link that looks like a button. */
export function LinkButton({ href, variant = "primary", size = "md", className, children }: { href: string; variant?: Variant; size?: "sm" | "md" | "lg"; className?: string; children: ReactNode }) {
  return <Link href={href} className={buttonClass({ variant, size, className })}>{children}</Link>;
}

/* ---------------- Form fields ---------------- */
export function Field({ label, hint, children, optional }: { label: string; hint?: string; children: ReactNode; optional?: boolean }) {
  return (
    <label className="block space-y-1.5">
      <span className="flex items-center gap-1.5 text-sm font-semibold text-slate-700">
        {label}{optional && <span className="text-xs font-normal text-slate-400">optional</span>}
      </span>
      {children}
      {hint && <span className="block text-xs text-slate-500">{hint}</span>}
    </label>
  );
}

/** Callers may pass their own width (w-40, w-56…); then the default full width is dropped. */
const width = (c?: string) => (c && /(^|\s)(w-|max-w-|min-w-)/.test(c) ? "" : "w-full");
const inputCls = "rounded-xl border-0 bg-white px-3.5 py-2.5 text-[15px] text-slate-900 shadow-soft ring-1 ring-inset ring-slate-200 transition placeholder:text-slate-400 hover:ring-slate-300 focus:outline-none focus:ring-2 focus:ring-brand-500 disabled:bg-slate-50 disabled:text-slate-500";
export const Input = forwardRef<HTMLInputElement, InputHTMLAttributes<HTMLInputElement>>(function Input(p, ref) {
  return <input ref={ref} {...p} className={cx(inputCls, width(p.className), "h-11", p.className)} />;
});
export const Select = (p: SelectHTMLAttributes<HTMLSelectElement>) => <select {...p} className={cx(inputCls, width(p.className), "h-11 pr-8", p.className)} />;
export const Textarea = (p: TextareaHTMLAttributes<HTMLTextAreaElement>) => <textarea rows={3} {...p} className={cx(inputCls, "w-full", p.className)} />;

/** Input with a fixed prefix such as ₹ or +91. */
export function AffixInput({ prefix, suffix, ...p }: InputHTMLAttributes<HTMLInputElement> & { prefix?: ReactNode; suffix?: ReactNode }) {
  return (
    <div className="relative">
      {prefix && <span className="pointer-events-none absolute inset-y-0 left-3.5 flex items-center text-sm font-medium text-slate-500">{prefix}</span>}
      <Input {...p} className={cx(prefix ? (typeof prefix === "string" && prefix.length > 1 ? "pl-12" : "pl-8") : "", suffix ? "pr-14" : "", p.className)} />
      {suffix && <span className="pointer-events-none absolute inset-y-0 right-3.5 flex items-center text-sm text-slate-500">{suffix}</span>}
    </div>
  );
}

/** On/off switch. */
export function Toggle({ checked, onChange, label, description, disabled }: { checked: boolean; onChange: (v: boolean) => void; label?: ReactNode; description?: ReactNode; disabled?: boolean }) {
  return (
    <label className={cx("flex cursor-pointer items-start gap-3", disabled && "cursor-not-allowed opacity-60")}>
      <button type="button" role="switch" aria-checked={checked} disabled={disabled} onClick={() => onChange(!checked)}
        className={cx("relative mt-0.5 inline-flex h-6 w-11 shrink-0 items-center rounded-full transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 focus-visible:ring-offset-2",
          checked ? "bg-brand-500" : "bg-slate-300")}>
        <motion.span layout transition={{ type: "spring", stiffness: 600, damping: 35 }}
          className={cx("block h-5 w-5 rounded-full bg-white shadow", checked ? "ml-[22px]" : "ml-0.5")} />
      </button>
      {(label || description) && (
        <span className="min-w-0">
          {label && <span className="block text-sm font-semibold text-slate-800">{label}</span>}
          {description && <span className="block text-xs text-slate-500">{description}</span>}
        </span>
      )}
    </label>
  );
}

/** Big tappable choice cards (e.g. "Single gym" / "Multiple branches"). */
export function ChoiceCards<T extends string>({ value, onChange, options, columns = 2 }: {
  value: T; onChange: (v: T) => void; columns?: 2 | 3 | 4;
  options: { value: T; label: string; description?: string; icon?: ComponentType<{ className?: string }>; disabled?: boolean }[];
}) {
  return (
    <div className={cx("grid gap-3", columns === 2 ? "grid-cols-2" : columns === 3 ? "grid-cols-1 sm:grid-cols-3" : "grid-cols-2 sm:grid-cols-4")}>
      {options.map((o) => {
        const on = o.value === value;
        return (
          <button type="button" key={o.value} disabled={o.disabled} onClick={() => onChange(o.value)}
            className={cx("relative flex flex-col items-start gap-1.5 rounded-2xl p-4 text-left transition-all duration-200 disabled:opacity-40",
              on ? "bg-brand-50 ring-2 ring-brand-500" : "bg-white ring-1 ring-slate-200 hover:ring-slate-300 hover:shadow-soft")}>
            {o.icon && <o.icon className={cx("h-6 w-6", on ? "text-brand-600" : "text-slate-400")} />}
            <span className={cx("text-sm font-semibold", on ? "text-brand-800" : "text-slate-800")}>{o.label}</span>
            {o.description && <span className="text-xs text-slate-500">{o.description}</span>}
            {on && <motion.span layoutId={undefined} initial={{ scale: 0 }} animate={{ scale: 1 }} className="absolute right-3 top-3 h-2.5 w-2.5 rounded-full bg-brand-500" />}
          </button>
        );
      })}
    </div>
  );
}

/* ---------------- Surfaces ---------------- */
export function Card({ title, subtitle, action, children, className }: { title?: ReactNode; subtitle?: ReactNode; action?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={cx("rounded-3xl bg-white p-5 shadow-soft ring-1 ring-slate-200/70 sm:p-6", className)}>
      {(title || action) && (
        <div className="mb-5 flex items-start justify-between gap-3">
          <div>
            {title && <h2 className="text-base font-bold text-slate-900">{title}</h2>}
            {subtitle && <p className="mt-0.5 text-sm text-slate-500">{subtitle}</p>}
          </div>
          {action}
        </div>
      )}
      {children}
    </section>
  );
}

export function Stat({ label, value, hint, icon, tone = "slate", href }: { label: string; value: ReactNode; hint?: string; icon?: ReactNode; tone?: "slate" | "brand" | "green" | "amber" | "red" | "blue"; href?: string }) {
  const iconTone = { slate: "bg-slate-100 text-slate-600", brand: "bg-brand-50 text-brand-600", green: "bg-emerald-50 text-emerald-600",
    amber: "bg-amber-50 text-amber-600", red: "bg-red-50 text-red-600", blue: "bg-blue-50 text-blue-600" }[tone];
  const body = (
    <motion.div whileHover={{ y: -2 }} transition={{ type: "spring", stiffness: 400, damping: 28 }}
      className="group h-full rounded-3xl bg-white p-5 shadow-soft ring-1 ring-slate-200/70 transition-shadow hover:shadow-lift">
      <div className="flex items-center justify-between">
        <span className="text-sm font-medium text-slate-500">{label}</span>
        {icon && <span className={cx("grid h-9 w-9 place-items-center rounded-xl", iconTone)}>{icon}</span>}
      </div>
      <div className="mt-3 font-display text-3xl font-bold tracking-tight text-slate-900">{value}</div>
      {hint && <div className="mt-1 text-xs text-slate-500">{hint}</div>}
    </motion.div>
  );
  return href ? <Link href={href} className="block">{body}</Link> : body;
}

const badgeTone = {
  green: "bg-emerald-50 text-emerald-700 ring-emerald-200",
  red: "bg-red-50 text-red-700 ring-red-200",
  amber: "bg-amber-50 text-amber-800 ring-amber-200",
  slate: "bg-slate-100 text-slate-700 ring-slate-200",
  blue: "bg-blue-50 text-blue-700 ring-blue-200",
  orange: "bg-brand-50 text-brand-700 ring-brand-200",
};
export function Badge({ tone = "slate", children, dot }: { tone?: keyof typeof badgeTone; children: ReactNode; dot?: boolean }) {
  return (
    <span className={cx("inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-semibold ring-1 ring-inset", badgeTone[tone])}>
      {dot && <span className="h-1.5 w-1.5 rounded-full bg-current" />}{children}
    </span>
  );
}

const STATUS_LABEL: Record<string, string> = { past_due: "Payment due", front_desk: "Front desk" };
export const statusLabel = (s?: string) => (s ? STATUS_LABEL[s] ?? s.charAt(0).toUpperCase() + s.slice(1).replaceAll("_", " ") : "");

export function statusTone(s?: string): keyof typeof badgeTone {
  return ({ active: "green", trial: "blue", past_due: "amber", frozen: "blue", expired: "red", suspended: "red",
    cancelled: "slate", new: "orange", contacted: "blue", converted: "green", lost: "slate" } as const)[s ?? ""] ?? "slate";
}

/* ---------------- Dialog ---------------- */
/**
 * Renders children at the end of <body>. Pop-ups must sit outside the page's animated wrapper: a transform or
 * filter on an ancestor turns `position: fixed` into "fixed to that wrapper", which put dialogs off screen.
 */
export function Portal({ children }: { children: ReactNode }) {
  const [ready, setReady] = useState(false);
  useEffect(() => setReady(true), []);
  return ready ? createPortal(children, document.body) : null;
}

/** Stops the page behind an open pop-up from scrolling, and keeps it where it was. */
export function useScrollLock(active: boolean) {
  useEffect(() => {
    if (!active) return;
    const html = document.documentElement;
    const prevOverflow = html.style.overflow;
    const prevPad = html.style.paddingRight;
    const gap = window.innerWidth - html.clientWidth;
    html.style.overflow = "hidden";
    if (gap > 0) html.style.paddingRight = `${gap}px`;
    return () => { html.style.overflow = prevOverflow; html.style.paddingRight = prevPad; };
  }, [active]);
}

export function Modal({ open, onClose, title, subtitle, children, wide }: { open: boolean; onClose: () => void; title: string; subtitle?: string; children: ReactNode; wide?: boolean }) {
  useEffect(() => {
    if (!open) return;
    const h = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, [open, onClose]);
  useScrollLock(open);
  return (
    <Portal>
    <AnimatePresence>
      {open && (
        <motion.div className="fixed inset-0 z-50 flex items-end justify-center bg-ink/50 backdrop-blur-sm sm:items-center sm:p-4"
          initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={onClose}>
          <motion.div role="dialog" aria-modal="true" aria-label={title}
            initial={{ opacity: 0, y: 40, scale: 0.98 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0, y: 30, scale: 0.98 }}
            transition={{ type: "spring", stiffness: 380, damping: 34 }}
            className={cx("max-h-[92vh] w-full overflow-y-auto rounded-t-3xl bg-white p-6 shadow-lift sm:rounded-3xl", wide ? "sm:max-w-2xl" : "sm:max-w-lg")}
            onClick={(e) => e.stopPropagation()}>
            <div className="mb-5 flex items-start justify-between gap-4">
              <div>
                <h3 className="text-lg font-bold">{title}</h3>
                {subtitle && <p className="mt-0.5 text-sm text-slate-500">{subtitle}</p>}
              </div>
              <button aria-label="Close" onClick={onClose} className="rounded-xl p-1.5 text-slate-400 transition hover:bg-slate-100 hover:text-slate-700"><X className="h-5 w-5" /></button>
            </div>
            {children}
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
    </Portal>
  );
}

/* ---------------- States ---------------- */
export function Empty({ children, title, icon: Icon = Inbox, action }: { children?: ReactNode; title?: string; icon?: ComponentType<{ className?: string }>; action?: ReactNode }) {
  return (
    <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}
      className="flex flex-col items-center rounded-3xl border-2 border-dashed border-slate-200 bg-white/60 px-6 py-12 text-center">
      <span className="grid h-14 w-14 place-items-center rounded-2xl bg-brand-50 text-brand-500"><Icon className="h-7 w-7" /></span>
      {title && <h3 className="mt-4 text-base font-bold text-slate-900">{title}</h3>}
      {children && <div className="mt-1.5 max-w-sm text-sm text-slate-500">{children}</div>}
      {action && <div className="mt-5">{action}</div>}
    </motion.div>
  );
}

export function Spinner() {
  return <div className="flex justify-center p-10"><Loader2 className="h-6 w-6 animate-spin text-brand-500" /></div>;
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={cx("skeleton h-4", className)} />;
}

export function ErrorBox({ error }: { error: unknown }) {
  if (!error) return null;
  const e = error as ApiError;
  const upgrade = e.code === "feature_not_in_plan" || e.code === "limit_reached";
  const setup = e.code === "setup_incomplete";
  return (
    <motion.div initial={{ opacity: 0, y: -4 }} animate={{ opacity: 1, y: 0 }} role="alert"
      className={cx("flex gap-2.5 rounded-xl p-3.5 text-sm", upgrade || setup ? "bg-brand-50 text-brand-800" : "bg-red-50 text-red-700")}>
      {setup ? <Lock className="mt-0.5 h-4 w-4 shrink-0" /> : <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />}
      <div>
        {e.message}
        {upgrade && <span className="mt-1 block text-xs">Contact Manima to upgrade: business@manima.co.in</span>}
        {setup && <Link href="/app/setup" className="mt-1 inline-flex items-center gap-1 text-xs font-semibold underline">Go to setup <ArrowRight className="h-3 w-3" /></Link>}
      </div>
    </motion.div>
  );
}

/* ---------------- Tables ---------------- */
export function Table({ head, children }: { head: string[]; children: ReactNode }) {
  return (
    <div className="-mx-5 overflow-x-auto sm:-mx-6">
      <table className="w-full text-sm">
        <thead><tr className="border-b border-slate-100 text-left text-[12px] font-semibold uppercase tracking-wider text-slate-500">
          {head.map((h, i) => <th key={h + i} className="px-5 py-3 sm:px-6">{h}</th>)}
        </tr></thead>
        <tbody className="divide-y divide-slate-100 [&>tr]:transition-colors [&>tr:hover]:bg-brand-50/50">{children}</tbody>
      </table>
    </div>
  );
}

export const Td = ({ children, className }: { children?: ReactNode; className?: string }) =>
  <td className={cx("px-5 py-3.5 align-middle sm:px-6", className)}>{children}</td>;

/* ---------------- Data hooks ---------------- */
/** Small data-loading hook: returns { data, error, loading, reload }. */
export function useLoad<T>(fn: () => Promise<T>, deps: unknown[] = []) {
  const [state, set] = useState<{ data?: T; error?: unknown; loading: boolean }>({ loading: true });
  const [tick, setTick] = useState(0);
  useEffect(() => {
    let alive = true;
    set((s) => ({ ...s, loading: true }));
    fn().then((data) => alive && set({ data, loading: false })).catch((error) => alive && set({ error, loading: false }));
    return () => { alive = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, tick]);
  return { ...state, reload: () => setTick((t) => t + 1) };
}

/** Form submit helper with loading + error state. */
export function useSubmit() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const run = async (fn: () => Promise<unknown>) => {
    setBusy(true); setError(null);
    try { await fn(); return true; } catch (e) { setError(e); return false; } finally { setBusy(false); }
  };
  return { busy, error, run, setError };
}
