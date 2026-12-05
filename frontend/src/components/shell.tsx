"use client";
import { AnimatePresence, motion } from "framer-motion";
import { ArrowRight, IdCard, Lock, LogOut, Menu, Rocket, X } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState, type ComponentType, type ReactNode } from "react";
import { Logo } from "./brand";
import { GymMark, StaffIdCard } from "./id-card";
import { useBrandedDocument } from "@/lib/brand";
import { ProgressRing } from "./motion";
import { Modal, cx } from "./ui";
import { ROLE_LABEL } from "@/lib/session";
import { useSession } from "@/lib/session";
import { PAGE_ENTER, PAGE_SHOW, useThemeMotion } from "@/lib/theme";

export type NavItem = {
  href: string; label: string; icon: ComponentType<{ className?: string }>;
  feature?: string; roles?: string[];
  /** Permission behind the page. If the owner gave this person that permission on top of their role, they see the
   * page even outside `roles`; if the owner took it away, they don't (custom staff permissions). */
  perm?: string;
  /** Shown only when at least one of these optional features is on (a page that groups several tools). */
  anyFeature?: string[];
  /** Section heading the item is grouped under in the sidebar. */
  group?: string;
  /** Short plain-language hint shown under the label. */
  hint?: string;
  /** Only usable after the gym has finished setup and gone live. */
  needsLive?: boolean;
  /** Optional feature (off by default): hide the item entirely until Manima turns it on. */
  optional?: boolean;
};

export type SetupProgress = { done: number; total: number; live: boolean } | null;

export function Shell({ nav, title, children, extra, setup }: { nav: NavItem[]; title: string; children: ReactNode; extra?: ReactNode; setup?: SetupProgress }) {
  const path = usePathname();
  const { me, org, has, logout } = useSession();
  const allowed = (n: NavItem) => {
    if (!org) return !n.roles;
    if (org.role === "owner") return !n.roles || n.roles.includes("owner");
    if (n.perm && org.removed_permissions?.includes(n.perm)) return false;
    if (n.perm && org.extra_permissions?.includes(n.perm)) return true;
    return !n.roles || n.roles.includes(org.role);
  };
  const [open, setOpen] = useState(false);
  const [idOpen, setIdOpen] = useState(false);
  const motionStyle = useThemeMotion();
  const brand = org?.white_label ? org.brand ?? null : null;
  useBrandedDocument(brand);
  const visible = nav.filter((n) => allowed(n) && !(n.anyFeature && !n.anyFeature.some(has)) && !(n.optional && n.feature && !has(n.feature)));
  const groups = visible.reduce<Record<string, NavItem[]>>((acc, n) => ((acc[n.group ?? ""] ??= []).push(n), acc), {});
  const notLive = !!setup && !setup.live;

  const sidebar = (
    <nav className="flex h-full flex-col overflow-y-auto px-3 py-5">
      {brand ? (
        <Link href="/app" className="mb-6 flex items-center gap-3 px-2">
          <GymMark name={brand.app_name} logoUrl={brand.logo_url} color={brand.accent} className="h-11 w-11 rounded-xl text-lg" />
          <span className="min-w-0">
            <span className="block truncate font-display text-lg font-bold leading-tight text-white">{brand.app_name}</span>
            <span className="side-muted block text-xs">Staff app</span>
          </span>
        </Link>
      ) : <Logo href="/app" tone="light" className="mb-6 px-2" />}
      {notLive && setup && (
        <Link href="/app/setup" onClick={() => setOpen(false)}
          className="group mb-5 flex items-center gap-3 rounded-2xl bg-gradient-to-br from-brand-500/30 to-brand-500/10 p-3 ring-1 ring-brand-300/40 transition hover:ring-brand-400/60">
          <ProgressRing value={setup.done / Math.max(1, setup.total)} size={44} stroke={5} className="text-brand-400">
            <span className="text-xs font-bold text-white">{setup.done}/{setup.total}</span>
          </ProgressRing>
          <div className="min-w-0 flex-1">
            <div className="text-sm font-semibold text-white">Finish setup</div>
            <div className="text-xs text-brand-200/80">Then start your gym</div>
          </div>
          <ArrowRight className="h-4 w-4 text-brand-300 transition group-hover:translate-x-0.5" />
        </Link>
      )}
      {!title ? null : <span className="sr-only">{title}</span>}
      <div className="space-y-5">
        {Object.entries(groups).map(([g, items]) => (
          <div key={g}>
            {g && <div className="side-group mb-1.5 px-3 text-[12px] font-semibold uppercase tracking-[0.12em]">{g}</div>}
            <div className="space-y-0.5">
              {items.map((n) => {
                const planLocked = n.feature && !has(n.feature);
                const setupLocked = n.needsLive && notLive;
                const active = n.href === path || (n.href !== "/app" && n.href !== "/admin" && path.startsWith(n.href));
                return (
                  <Link key={n.href} href={n.href} onClick={() => setOpen(false)} title={n.hint} aria-current={active ? "page" : undefined}
                    className={cx("side-link group relative flex items-center gap-3 rounded-xl px-3 py-2.5 text-[15px] font-medium transition-all duration-200",
                      "focus:outline-none focus-visible:ring-2 focus-visible:ring-white/70", active && "is-active font-semibold", setupLocked && !active && "opacity-60")}>
                    {active && (
                      <motion.span layoutId="nav-active" className="side-active absolute inset-0 overflow-hidden rounded-xl" transition={{ type: "spring", stiffness: 500, damping: 38 }}>
                        <span key={path} className="side-active-fx" />
                      </motion.span>
                    )}
                    <n.icon className="side-icon relative h-[18px] w-[18px] shrink-0 transition-colors" />
                    <span className="relative flex-1">{n.label}</span>
                    {(planLocked || setupLocked) && <Lock className="side-icon relative h-3.5 w-3.5 opacity-70" aria-label={setupLocked ? "Opens after setup" : "Upgrade to unlock"} />}
                  </Link>
                );
              })}
            </div>
          </div>
        ))}
      </div>
      <div className="mt-auto space-y-3 pt-6">
        {extra}
        <div className="side-card flex items-center gap-3 rounded-2xl p-3">
          <span className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-gradient-to-br from-brand-400 to-brand-600 text-sm font-bold text-white">
            {(me?.full_name ?? "?").slice(0, 1).toUpperCase()}
          </span>
          <button type="button" onClick={() => { setIdOpen(true); setOpen(false); }} title="Show my staff ID card" className="group min-w-0 flex-1 text-left">
            <div className="truncate text-sm font-semibold text-white">{me?.full_name}</div>
            <div className="flex items-center gap-1 side-muted truncate text-xs group-hover:text-brand-300">
              <IdCard className="h-3 w-3 shrink-0" />
              <span className="truncate">{org ? `${ROLE_LABEL[org.role] ?? org.role}${org.gym_code ? ` · ${org.gym_code}` : ""}` : me?.email ?? me?.phone}</span>
            </div>
          </button>
          <button onClick={logout} aria-label="Log out" title="Log out" className="side-muted rounded-lg p-1.5 transition hover:bg-white/10 hover:text-white">
            <LogOut className="h-4 w-4" />
          </button>
        </div>
        {!brand && <div className="side-muted px-2 text-xs opacity-80">Powered by Manima AI Tech Solutions</div>}
      </div>
    </nav>
  );

  return (
    <div className="min-h-screen lg:pl-72">
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-72 sidebar-blue lg:block">{sidebar}</aside>
      <AnimatePresence>
        {open && (
          <div className="fixed inset-0 z-40 lg:hidden">
            <motion.div className="absolute inset-0 bg-ink/60 backdrop-blur-sm" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={() => setOpen(false)} />
            <motion.aside className="sidebar-blue absolute inset-y-0 left-0 w-72 shadow-2xl" initial={{ x: -300 }} animate={{ x: 0 }} exit={{ x: -300 }}
              transition={{ type: "spring", stiffness: 400, damping: 40 }}>{sidebar}</motion.aside>
          </div>
        )}
      </AnimatePresence>
      <header className="sticky top-0 z-20 flex items-center gap-3 border-b border-slate-200/70 bg-white/80 px-4 py-3 backdrop-blur-xl lg:hidden">
        <button aria-label="Menu" onClick={() => setOpen(!open)} className="rounded-xl p-1.5 hover:bg-slate-100">{open ? <X /> : <Menu />}</button>
        {brand && <GymMark name={brand.app_name} logoUrl={brand.logo_url} color={brand.accent} className="h-8 w-8 rounded-lg text-sm" />}
        <span className="flex-1 truncate font-display font-bold">{brand?.app_name ?? org?.name ?? "Gymozo"}</span>
        {notLive && <Link href="/app/setup" className="inline-flex items-center gap-1 rounded-full bg-brand-50 px-3 py-1 text-xs font-semibold text-brand-700"><Rocket className="h-3.5 w-3.5" />Setup {setup?.done}/{setup?.total}</Link>}
      </header>
      {org && me && (
        <Modal open={idOpen} onClose={() => setIdOpen(false)} title="My staff ID" subtitle="Show this at the desk or to your gym owner. Log in with your gym code.">
          <StaffIdCard org={org} name={me.full_name} />
          <p className="mt-4 text-center text-xs text-slate-500">This card identifies you. What you can open is set by your role and checked on every action.</p>
        </Modal>
      )}
      <main className="mx-auto max-w-6xl p-4 sm:p-6 lg:p-10">
        <motion.div key={path} initial={PAGE_ENTER[motionStyle]} animate={{ ...PAGE_SHOW, transitionEnd: { filter: "none", transform: "none" } }} transition={{ duration: motionStyle === "glide" ? 0.45 : 0.5, ease: [0.22, 1, 0.36, 1] }}>
          {children}
        </motion.div>
      </main>
    </div>
  );
}

export function PageHeader({ title, subtitle, action, eyebrow }: { title: string; subtitle?: string; action?: ReactNode; eyebrow?: ReactNode }) {
  return (
    <div className="mb-8 flex flex-wrap items-end justify-between gap-4">
      <div>
        {eyebrow && <div className="mb-1.5 text-sm font-semibold text-brand-600">{eyebrow}</div>}
        <h1 className="text-[28px] font-bold leading-tight tracking-tight text-slate-900 sm:text-3xl">{title}</h1>
        {subtitle && <p className="mt-1.5 max-w-2xl text-[15px] text-slate-500">{subtitle}</p>}
      </div>
      {action && <div className="flex flex-wrap items-center gap-2">{action}</div>}
    </div>
  );
}

export function Locked({ feature }: { feature: string }) {
  return (
    <div className="rounded-3xl bg-gradient-to-br from-brand-50 to-white p-10 text-center ring-1 ring-brand-100">
      <span className="mx-auto grid h-14 w-14 place-items-center rounded-2xl bg-white text-brand-600 shadow-soft"><Lock className="h-7 w-7" /></span>
      <h2 className="mt-4 text-lg font-bold text-slate-900">This isn&apos;t on your plan yet</h2>
      <p className="mx-auto mt-1 max-w-md text-sm text-slate-600">Upgrade to unlock <b>{feature.replaceAll("_", " ")}</b>. Contact Manima at business@manima.co.in.</p>
    </div>
  );
}

/** Shown in place of a page that only works after the gym has gone live. */
export function SetupRequired({ what }: { what: string }) {
  const { org } = useSession();
  const owner = org?.role === "owner";
  return (
    <div className="mx-auto max-w-xl rounded-3xl bg-white p-10 text-center shadow-soft ring-1 ring-slate-200/70">
      <span className="mx-auto grid h-16 w-16 place-items-center rounded-2xl bg-gradient-to-br from-brand-400 to-brand-600 text-white shadow-glow"><Rocket className="h-8 w-8" /></span>
      <h2 className="mt-5 text-2xl font-bold text-slate-900">Your gym isn&apos;t open yet</h2>
      <p className="mx-auto mt-2 max-w-sm text-[15px] text-slate-500">
        {owner ? <>Finish a few quick setup steps and press <b>Start your gym</b>. Then you can use {what}.</>
          : <>Your gym owner is still finishing setup. {what[0].toUpperCase() + what.slice(1)} will open as soon as the gym starts.</>}
      </p>
      {owner && <Link href="/app/setup" className="mt-6 inline-flex h-11 items-center gap-2 rounded-xl bg-gradient-to-b from-brand-500 to-brand-600 px-5 text-sm font-semibold text-white shadow-glow transition active:scale-[0.97]">Continue setup <ArrowRight className="h-4 w-4" /></Link>}
    </div>
  );
}
