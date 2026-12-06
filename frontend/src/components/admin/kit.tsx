"use client";
/** Building blocks for the Manima admin console: pills, tooltips, tabs, toggles, dialogs, toasts, KPIs. */
import { CheckCircle2, ChevronLeft, ChevronRight, CircleAlert, HelpCircle, Info, X } from "lucide-react";
import {
  createContext, useCallback, useContext, useEffect, useId, useRef, useState, type ReactNode,
} from "react";
import { cx, Portal, useScrollLock } from "@/components/ui";
import { statusMeta, type Tone } from "./copy";

/* ---------------- Pills ---------------- */
const PILL: Record<Tone, string> = {
  green: "bg-emerald-50 text-emerald-700 ring-emerald-600/15",
  blue: "bg-sky-50 text-sky-700 ring-sky-600/15",
  amber: "bg-amber-50 text-amber-800 ring-amber-600/20",
  red: "bg-rose-50 text-rose-700 ring-rose-600/15",
  slate: "bg-slate-100 text-slate-600 ring-slate-500/15",
  orange: "bg-brand-50 text-brand-700 ring-brand-600/15",
  violet: "bg-violet-50 text-violet-700 ring-violet-600/15",
};
const DOT: Record<Tone, string> = {
  green: "bg-emerald-500", blue: "bg-sky-500", amber: "bg-amber-500", red: "bg-rose-500",
  slate: "bg-slate-400", orange: "bg-brand-500", violet: "bg-violet-500",
};

export function Pill({ tone = "slate", dot, children, className }: { tone?: Tone; dot?: boolean; children: ReactNode; className?: string }) {
  return (
    <span className={cx("inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 py-0.5 text-xs font-semibold ring-1 ring-inset", PILL[tone], className)}>
      {dot && <span className={cx("h-1.5 w-1.5 rounded-full", DOT[tone])} />}
      {children}
    </span>
  );
}

export function StatusPill({ status, help = false }: { status: string; help?: boolean }) {
  const m = statusMeta(status);
  const pill = <Pill tone={m.tone} dot>{m.label}</Pill>;
  return help && m.long ? <Tip text={m.long}>{pill}</Tip> : pill;
}

/* ---------------- Tooltip ---------------- */
export function Tip({ text, children, side = "top" }: { text: ReactNode; children: ReactNode; side?: "top" | "bottom" }) {
  const id = useId();
  return (
    <span className="group/tip relative inline-flex" tabIndex={0} aria-describedby={id}>
      {children}
      <span role="tooltip" id={id}
        className={cx("pointer-events-none absolute left-1/2 z-50 w-max max-w-64 -translate-x-1/2 rounded-lg bg-slate-900 px-3 py-2 text-xs font-normal leading-relaxed text-white opacity-0 shadow-xl transition duration-150",
          "group-hover/tip:opacity-100 group-focus-visible/tip:opacity-100",
          side === "top" ? "bottom-full mb-2 translate-y-1 group-hover/tip:translate-y-0" : "top-full mt-2 -translate-y-1 group-hover/tip:translate-y-0")}>
        {text}
      </span>
    </span>
  );
}

/** A small (?) icon that explains a term in plain words. */
export function Help({ text, side }: { text: ReactNode; side?: "top" | "bottom" }) {
  return (
    <Tip text={text} side={side}>
      <HelpCircle className="h-3.5 w-3.5 cursor-help text-slate-400 transition hover:text-slate-600" aria-label="What does this mean?" />
    </Tip>
  );
}

/* ---------------- Panels ---------------- */
export function Panel({ title, subtitle, action, children, className, pad = true }: {
  title?: ReactNode; subtitle?: ReactNode; action?: ReactNode; children: ReactNode; className?: string; pad?: boolean;
}) {
  return (
    <section className={cx("rounded-2xl bg-white shadow-[0_1px_2px_rgba(15,23,42,.04),0_4px_16px_-8px_rgba(15,23,42,.08)] ring-1 ring-slate-200/70", className)}>
      {(title || action) && (
        <header className={cx("flex flex-wrap items-start justify-between gap-3", pad ? "px-5 pt-5" : "px-5 pt-5 pb-1")}>
          <div className="min-w-0">
            {title && <h2 className="text-[15px] font-bold tracking-tight text-slate-900">{title}</h2>}
            {subtitle && <p className="mt-0.5 text-sm text-slate-500">{subtitle}</p>}
          </div>
          {action}
        </header>
      )}
      <div className={cx(pad && "p-5", pad && !!(title || action) && "pt-4")}>{children}</div>
    </section>
  );
}

export function PageTitle({ title, subtitle, action, eyebrow }: { title: ReactNode; subtitle?: ReactNode; action?: ReactNode; eyebrow?: ReactNode }) {
  return (
    <div className="adm-fade-up mb-7 flex flex-wrap items-end justify-between gap-4">
      <div className="min-w-0">
        {eyebrow && <div className="mb-1 text-xs font-semibold uppercase tracking-[.14em] text-brand-600">{eyebrow}</div>}
        <h1 className="text-[26px] font-extrabold leading-tight tracking-tight text-slate-900 sm:text-[30px]">{title}</h1>
        {subtitle && <p className="mt-1.5 max-w-2xl text-[15px] text-slate-500">{subtitle}</p>}
      </div>
      {action && <div className="flex flex-wrap gap-2">{action}</div>}
    </div>
  );
}

/* ---------------- Numbers ---------------- */
export function CountUp({ value, format = (n) => Math.round(n).toLocaleString("en-IN"), ms = 900 }: {
  value: number; format?: (n: number) => string; ms?: number;
}) {
  const [n, setN] = useState(0);
  const from = useRef(0);
  useEffect(() => {
    const reduce = typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    if (reduce) { setN(value); return; }
    const start = performance.now(), a = from.current;
    let raf = 0;
    const step = (t: number) => {
      const p = Math.min(1, (t - start) / ms), e = 1 - Math.pow(1 - p, 3);
      setN(a + (value - a) * e);
      if (p < 1) raf = requestAnimationFrame(step); else from.current = value;
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [value, ms]);
  return <span className="adm-num">{format(n)}</span>;
}

export const rupees = (n: number) => "₹" + Math.round(n).toLocaleString("en-IN");

export function Kpi({ label, value, format, help, icon, sub, accent = "orange" }: {
  label: string; value: number; format?: (n: number) => string; help?: string; icon: ReactNode; sub?: ReactNode;
  accent?: "orange" | "green" | "blue" | "violet";
}) {
  const a = { orange: "from-brand-500 to-amber-400", green: "from-emerald-500 to-teal-400", blue: "from-sky-500 to-indigo-400", violet: "from-violet-500 to-fuchsia-400" }[accent];
  return (
    <div className="group relative overflow-hidden rounded-2xl bg-white p-5 shadow-[0_1px_2px_rgba(15,23,42,.04),0_4px_16px_-8px_rgba(15,23,42,.08)] ring-1 ring-slate-200/70 transition hover:-translate-y-0.5 hover:shadow-lg">
      <div className={cx("absolute -right-6 -top-6 h-20 w-20 rounded-full bg-gradient-to-br opacity-10 transition group-hover:opacity-20", a)} />
      <div className="flex items-center gap-2 text-[13px] font-medium text-slate-500">
        <span className={cx("grid h-7 w-7 place-items-center rounded-lg bg-gradient-to-br text-white shadow-sm", a)}>{icon}</span>
        {label}
        {help && <Help text={help} />}
      </div>
      <div className="mt-3 text-[28px] font-extrabold tracking-tight text-slate-900"><CountUp value={value} format={format} /></div>
      {sub && <div className="mt-1 text-xs text-slate-500">{sub}</div>}
    </div>
  );
}

export function UsageBar({ used, limit, className }: { used: number; limit: number; className?: string }) {
  const unlimited = limit < 0;
  const pct = unlimited ? Math.min(100, used ? 12 : 0) : limit === 0 ? 100 : Math.min(100, (used / limit) * 100);
  const tone = unlimited ? "bg-slate-300" : limit <= 1 ? "bg-emerald-500" : pct >= 100 ? "bg-rose-500" : pct >= 90 ? "bg-amber-500" : "bg-emerald-500";
  return (
    <div className={cx("h-1.5 w-full overflow-hidden rounded-full bg-slate-100", className)}
      role="progressbar" aria-valuenow={used} aria-valuemax={unlimited ? undefined : limit}>
      <div className={cx("adm-grow h-full rounded-full", tone)} style={{ width: `${pct}%` }} />
    </div>
  );
}

/* ---------------- Inputs ---------------- */
export function Toggle({ on, onChange, disabled, label }: { on: boolean; onChange: (v: boolean) => void; disabled?: boolean; label: string }) {
  return (
    <button type="button" role="switch" aria-checked={on} aria-label={label} disabled={disabled} onClick={() => onChange(!on)}
      className={cx("relative h-7 w-12 shrink-0 rounded-full transition-colors duration-200 focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-50",
        on ? "bg-emerald-500" : "bg-slate-300")}>
      <span className={cx("absolute top-1 grid h-5 w-5 place-items-center rounded-full bg-white shadow-md transition-all duration-200 ease-[cubic-bezier(.2,.8,.2,1)]",
        on ? "left-6" : "left-1")} />
    </button>
  );
}

export function Segmented<T extends string>({ value, onChange, options, size = "md" }: {
  value: T; onChange: (v: T) => void; options: { value: T; label: ReactNode }[]; size?: "sm" | "md";
}) {
  return (
    <div className="inline-flex rounded-xl bg-slate-100 p-1" role="radiogroup">
      {options.map((o) => (
        <button key={o.value} type="button" role="radio" aria-checked={value === o.value} onClick={() => onChange(o.value)}
          className={cx("rounded-lg font-semibold transition", size === "sm" ? "px-3 py-1 text-xs" : "px-4 py-1.5 text-sm",
            value === o.value ? "bg-white text-slate-900 shadow-sm" : "text-slate-500 hover:text-slate-800")}>
          {o.label}
        </button>
      ))}
    </div>
  );
}

/* ---------------- Tabs ---------------- */
export type TabDef = { id: string; label: string; icon?: React.ComponentType<{ className?: string }>; badge?: ReactNode };
export function Tabs({ tabs, value, onChange }: { tabs: TabDef[]; value: string; onChange: (id: string) => void }) {
  const refs = useRef<Record<string, HTMLButtonElement | null>>({});
  const box = useRef<HTMLDivElement>(null);
  const [bar, setBar] = useState({ left: 0, width: 0 });
  const [more, setMore] = useState({ left: false, right: false });
  // when the tabs don't fit, show arrows on the side(s) with hidden tabs, so it's clear there are more
  const measure = () => {
    const el = box.current;
    if (el) setMore({ left: el.scrollLeft > 4, right: el.scrollLeft + el.clientWidth < el.scrollWidth - 4 });
  };
  useEffect(() => {
    const el = refs.current[value];
    if (el) {
      setBar({ left: el.offsetLeft, width: el.offsetWidth });
      el.scrollIntoView?.({ block: "nearest", inline: "nearest", behavior: "smooth" });
    }
    measure();
  }, [value, tabs.length]);
  useEffect(() => {
    measure();
    window.addEventListener("resize", measure);
    return () => window.removeEventListener("resize", measure);
  }, []);
  const scroll = (dir: number) => box.current?.scrollBy({ left: dir * Math.max(200, (box.current?.clientWidth ?? 400) * 0.6), behavior: "smooth" });
  const arrow = "absolute top-0 z-10 flex h-full items-center px-1.5 pb-1";
  return (
    <div className="relative -mx-4 sm:mx-0">
      <div ref={box} onScroll={measure}
        className="overflow-x-auto px-4 sm:px-0 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
        <div role="tablist" className="relative flex min-w-max gap-1 border-b border-slate-200">
          {tabs.map((t) => (
            <button key={t.id} ref={(el) => { refs.current[t.id] = el; }} role="tab" aria-selected={value === t.id} onClick={() => onChange(t.id)}
              className={cx("flex items-center gap-2 whitespace-nowrap px-3.5 pb-3 pt-2 text-sm font-semibold transition",
                value === t.id ? "text-slate-900" : "text-slate-500 hover:text-slate-800")}>
              {t.icon && <t.icon className="h-4 w-4" />}
              {t.label}
              {t.badge}
            </button>
          ))}
          <span className="absolute -bottom-px h-0.5 rounded-full bg-brand-500 transition-all duration-300 ease-[cubic-bezier(.2,.8,.2,1)]"
            style={{ left: bar.left, width: bar.width }} />
        </div>
      </div>
      {more.left && (
        <div className={cx(arrow, "left-0 bg-gradient-to-r from-[#f6f7f9] from-60% to-transparent pr-6")}>
          <button type="button" aria-label="Show earlier tabs" onClick={() => scroll(-1)}
            className="grid h-8 w-8 place-items-center rounded-full bg-white text-slate-700 shadow-md ring-1 ring-slate-200 transition hover:text-brand-600">
            <ChevronLeft className="h-4 w-4" />
          </button>
        </div>
      )}
      {more.right && (
        <div className={cx(arrow, "right-0 bg-gradient-to-l from-[#f6f7f9] from-60% to-transparent pl-6")}>
          <button type="button" aria-label="Show more tabs" onClick={() => scroll(1)}
            className="grid h-8 w-8 place-items-center rounded-full bg-white text-slate-700 shadow-md ring-1 ring-slate-200 transition hover:text-brand-600">
            <ChevronRight className="h-4 w-4" />
          </button>
        </div>
      )}
    </div>
  );
}

/* ---------------- Misc ---------------- */
export function Avatar({ name, size = "md" }: { name: string; size?: "sm" | "md" | "lg" }) {
  const initials = name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]?.toUpperCase()).join("") || "?";
  const hue = [...name].reduce((h, c) => (h * 31 + c.charCodeAt(0)) % 360, 7);
  return (
    <span className={cx("grid shrink-0 place-items-center rounded-xl font-bold text-white shadow-sm",
      size === "sm" ? "h-8 w-8 text-xs" : size === "lg" ? "h-14 w-14 text-lg" : "h-10 w-10 text-sm")}
      style={{ background: `linear-gradient(135deg, hsl(${hue} 70% 55%), hsl(${(hue + 40) % 360} 75% 45%))` }}>
      {initials}
    </span>
  );
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={cx("adm-skeleton rounded-lg", className)} />;
}

export function PageSkeleton() {
  return (
    <div className="space-y-6" aria-busy="true" aria-label="Loading">
      <Skeleton className="h-9 w-64" />
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-28 rounded-2xl" />)}</div>
      <Skeleton className="h-72 rounded-2xl" />
    </div>
  );
}

export function EmptyState({ icon, title, text, action }: { icon: ReactNode; title: string; text?: string; action?: ReactNode }) {
  return (
    <div className="adm-fade flex flex-col items-center px-6 py-12 text-center">
      <div className="grid h-12 w-12 place-items-center rounded-2xl bg-slate-100 text-slate-400">{icon}</div>
      <h3 className="mt-4 font-bold text-slate-900">{title}</h3>
      {text && <p className="mt-1 max-w-sm text-sm text-slate-500">{text}</p>}
      {action && <div className="mt-5">{action}</div>}
    </div>
  );
}

export function Callout({ tone = "info", title, children, action }: { tone?: "info" | "warn" | "danger" | "success"; title?: ReactNode; children?: ReactNode; action?: ReactNode }) {
  const t = {
    info: ["bg-sky-50 ring-sky-200 text-sky-900", Info, "text-sky-500"],
    warn: ["bg-amber-50 ring-amber-200 text-amber-900", CircleAlert, "text-amber-500"],
    danger: ["bg-rose-50 ring-rose-200 text-rose-900", CircleAlert, "text-rose-500"],
    success: ["bg-emerald-50 ring-emerald-200 text-emerald-900", CheckCircle2, "text-emerald-500"],
  }[tone] as [string, typeof Info, string];
  const Icon = t[1];
  return (
    <div className={cx("flex items-start gap-3 rounded-xl p-4 text-sm ring-1 ring-inset", t[0])}>
      <Icon className={cx("mt-0.5 h-4 w-4 shrink-0", t[2])} />
      <div className="min-w-0 flex-1">
        {title && <div className="font-semibold">{title}</div>}
        {children && <div className={cx(!!title && "mt-0.5", "opacity-90")}>{children}</div>}
      </div>
      {action}
    </div>
  );
}

/* ---------------- Dialog ---------------- */
export function Dialog({ open, onClose, title, description, children, footer, wide }: {
  open: boolean; onClose: () => void; title: ReactNode; description?: ReactNode; children?: ReactNode; footer?: ReactNode; wide?: boolean;
}) {
  useEffect(() => {
    if (!open) return;
    const h = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, [open, onClose]);
  useScrollLock(open);
  if (!open) return null;
  return (
    <Portal>
    <div className="fixed inset-0 z-50 flex items-end justify-center sm:items-center sm:p-4">
      <div className="adm-fade absolute inset-0 bg-slate-900/50 backdrop-blur-[2px]" onClick={onClose} />
      <div role="dialog" aria-modal="true"
        className={cx("adm-sheet relative flex max-h-[92vh] w-full flex-col overflow-hidden rounded-t-3xl bg-white shadow-2xl sm:rounded-2xl", wide ? "sm:max-w-2xl" : "sm:max-w-md")}>
        <div className="flex items-start justify-between gap-4 px-6 pt-6">
          <div>
            <h3 className="text-lg font-bold tracking-tight text-slate-900">{title}</h3>
            {description && <p className="mt-1 text-sm text-slate-500">{description}</p>}
          </div>
          <button aria-label="Close" onClick={onClose} className="-mr-2 -mt-1 rounded-lg p-1.5 text-slate-400 transition hover:bg-slate-100 hover:text-slate-700"><X className="h-5 w-5" /></button>
        </div>
        {children && <div className="overflow-y-auto px-6 py-5">{children}</div>}
        {footer && <div className="flex flex-col-reverse gap-2 border-t border-slate-100 bg-slate-50/60 px-6 py-4 sm:flex-row sm:justify-end">{footer}</div>}
      </div>
    </div>
    </Portal>
  );
}

/* ---------------- Toasts + confirm ---------------- */
type Toast = { id: number; text: string; tone: "success" | "error" };
type ConfirmOpts = { title: string; body?: ReactNode; confirm?: string; danger?: boolean };
type FeedbackCtx = { toast: (text: string, tone?: Toast["tone"]) => void; confirm: (o: ConfirmOpts) => Promise<boolean> };
const Feedback = createContext<FeedbackCtx | null>(null);

export function FeedbackProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const [ask, setAsk] = useState<(ConfirmOpts & { resolve: (v: boolean) => void }) | null>(null);
  const toast = useCallback((text: string, tone: Toast["tone"] = "success") => {
    const id = Date.now() + Math.random();
    setToasts((t) => [...t, { id, text, tone }]);
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), 3500);
  }, []);
  const confirm = useCallback((o: ConfirmOpts) => new Promise<boolean>((resolve) => setAsk({ ...o, resolve })), []);
  const close = (v: boolean) => { ask?.resolve(v); setAsk(null); };
  return (
    <Feedback.Provider value={{ toast, confirm }}>
      {children}
      <Dialog open={!!ask} onClose={() => close(false)} title={ask?.title} description={ask?.body}
        footer={<>
          <button onClick={() => close(false)} className="rounded-xl px-4 py-2.5 text-sm font-semibold text-slate-600 transition hover:bg-slate-100">Cancel</button>
          <button autoFocus onClick={() => close(true)}
            className={cx("rounded-xl px-4 py-2.5 text-sm font-semibold text-white shadow-sm transition active:scale-[.98]",
              ask?.danger ? "bg-rose-600 hover:bg-rose-700" : "bg-slate-900 hover:bg-slate-800")}>{ask?.confirm ?? "Yes, continue"}</button>
        </>} />
      <div className="pointer-events-none fixed inset-x-0 bottom-4 z-[60] flex flex-col items-center gap-2 px-4 sm:bottom-6 sm:items-end sm:pr-6" aria-live="polite">
        {toasts.map((t) => (
          <div key={t.id} className={cx("adm-toast pointer-events-auto flex max-w-sm items-center gap-2.5 rounded-xl px-4 py-3 text-sm font-medium text-white shadow-2xl",
            t.tone === "success" ? "bg-slate-900" : "bg-rose-600")}>
            {t.tone === "success" ? <CheckCircle2 className="h-4 w-4 text-emerald-400" /> : <CircleAlert className="h-4 w-4" />}
            {t.text}
          </div>
        ))}
      </div>
    </Feedback.Provider>
  );
}

export function useFeedback() {
  const c = useContext(Feedback);
  if (!c) throw new Error("useFeedback outside FeedbackProvider");
  return c;
}

/** Turn any thrown API error into a readable message. */
export const errText = (e: unknown) => (e instanceof Error ? e.message : "Something went wrong. Please try again.");

/* ---------------- Buttons + fields ---------------- */
type BtnProps = React.ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "primary" | "dark" | "secondary" | "ghost" | "danger"; size?: "sm" | "md" | "lg"; loading?: boolean;
};
export function Btn({ variant = "primary", size = "md", loading, className, children, disabled, ...p }: BtnProps) {
  return (
    <button {...p} disabled={disabled || loading}
      className={cx("inline-flex items-center justify-center gap-2 whitespace-nowrap rounded-xl font-semibold transition duration-150 active:scale-[.98] disabled:pointer-events-none disabled:opacity-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 focus-visible:ring-offset-2",
        size === "sm" ? "px-3 py-1.5 text-[13px]" : size === "lg" ? "px-5 py-3 text-[15px]" : "px-4 py-2.5 text-sm",
        {
          primary: "bg-gradient-to-b from-brand-500 to-brand-600 text-white shadow-[0_1px_0_rgba(255,255,255,.25)_inset,0_6px_16px_-6px_rgba(234,88,12,.6)] hover:brightness-105",
          dark: "bg-slate-900 text-white shadow-sm hover:bg-slate-800",
          secondary: "bg-white text-slate-800 ring-1 ring-inset ring-slate-200 shadow-sm hover:bg-slate-50 hover:ring-slate-300",
          ghost: "text-slate-600 hover:bg-slate-100 hover:text-slate-900",
          danger: "bg-rose-600 text-white shadow-sm hover:bg-rose-700",
        }[variant], className)}>
      {loading && <span className="h-4 w-4 animate-spin rounded-full border-2 border-current border-r-transparent" />}
      {children}
    </button>
  );
}

const fieldCls = "w-full rounded-xl border-0 bg-white px-3.5 py-2.5 text-sm text-slate-900 shadow-sm ring-1 ring-inset ring-slate-200 transition placeholder:text-slate-400 hover:ring-slate-300 focus:outline-none focus:ring-2 focus:ring-brand-500";
export const TextInput = ({ className, ...p }: React.InputHTMLAttributes<HTMLInputElement>) => <input {...p} className={cx(fieldCls, className)} />;
export const SelectInput = ({ className, ...p }: React.SelectHTMLAttributes<HTMLSelectElement>) => <select {...p} className={cx(fieldCls, "pr-9", className)} />;

export function FormField({ label, help, children, className }: { label: ReactNode; help?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <label className={cx("block", className)}>
      <span className="mb-1.5 block text-[13px] font-semibold text-slate-700">{label}</span>
      {children}
      {help && <span className="mt-1.5 block text-xs leading-relaxed text-slate-500">{help}</span>}
    </label>
  );
}
