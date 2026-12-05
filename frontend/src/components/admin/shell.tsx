"use client";
import Link from "next/link";
import { GymozoMark, Wordmark } from "@/components/brand";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useRef, useState, type ComponentType, type ReactNode } from "react";
import { Building2, History, LayoutDashboard, Layers, LogOut, Menu, MessageSquareWarning, Plug, Search, ShieldAlert, ShieldCheck, ToggleRight, X } from "lucide-react";
import { api } from "@/lib/api";
import { cx } from "@/components/ui";
import { useSession } from "@/lib/session";
import { Avatar, FeedbackProvider } from "./kit";

type Item = { href: string; label: string; hint: string; icon: ComponentType<{ className?: string }> };
const NAV: Item[] = [
  { href: "/admin", label: "Home", hint: "Money, alerts and what needs you today", icon: LayoutDashboard },
  { href: "/admin/tenants", label: "Gyms", hint: "Every gym using Gymozo", icon: Building2 },
  { href: "/admin/plans", label: "Plans & prices", hint: "Basic, Plus, Premium", icon: Layers },
  { href: "/admin/features", label: "Features for everyone", hint: "Switch a feature off for all gyms", icon: ToggleRight },
  { href: "/admin/messaging", label: "Message safety", hint: "Shared WhatsApp number: quality, limits, blocked messages", icon: MessageSquareWarning },
  { href: "/admin/integrations", label: "Integrations", hint: "SMS, WhatsApp, email and Razorpay status", icon: Plug },
  { href: "/admin/audit", label: "Activity log", hint: "Who changed what, and when", icon: History },
  { href: "/admin/security", label: "My security", hint: "Two-step login and sign out everywhere", icon: ShieldCheck },
];

export function AdminShell({ children }: { children: ReactNode }) {
  const path = usePathname();
  const router = useRouter();
  const { me, logout } = useSession();
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const [paused, setPaused] = useState<string | null>(null);
  useEffect(() => {  // shared WhatsApp number paused (quality dropped or Manima paused it): show it on every page
    api("/platform/messaging", { org: false }).then((r) => setPaused(r.paused)).catch(() => setPaused(null));
  }, [path]);
  const searchRef = useRef<HTMLInputElement>(null);

  useEffect(() => setOpen(false), [path]);
  useEffect(() => {
    const h = (e: KeyboardEvent) => {
      if ((e.key === "k" && (e.metaKey || e.ctrlKey)) || (e.key === "/" && !(e.target as HTMLElement)?.closest("input,textarea,select"))) {
        e.preventDefault(); searchRef.current?.focus();
      }
    };
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, []);

  const isActive = (href: string) => href === "/admin" ? path === "/admin" : path.startsWith(href);
  const go = (e: React.FormEvent) => { e.preventDefault(); router.push(`/admin/tenants${q.trim() ? `?q=${encodeURIComponent(q.trim())}` : ""}`); };

  const sidebar = (
    <nav className="flex h-full flex-col px-3 py-5">
      <Link href="/admin" className="mb-8 flex items-center gap-3 px-3">
        <GymozoMark tone="light" className="h-9 w-9" />
        <span>
          <span className="block text-[15px] font-extrabold tracking-tight text-white"><Wordmark tone="light" /></span>
          <span className="block text-xs font-medium text-slate-400">Manima control room</span>
        </span>
      </Link>
      <div className="space-y-1">
        {NAV.map((n) => {
          const active = isActive(n.href);
          return (
            <Link key={n.href} href={n.href} title={n.hint}
              className={cx("group relative flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition",
                active ? "bg-white/[.08] text-white" : "text-slate-400 hover:bg-white/[.04] hover:text-white")}>
              <span className={cx("absolute left-0 top-1/2 h-5 w-1 -translate-y-1/2 rounded-r-full bg-brand-500 transition-all", active ? "opacity-100" : "opacity-0")} />
              <n.icon className={cx("h-[18px] w-[18px] transition", active ? "text-brand-400" : "text-slate-500 group-hover:text-slate-300")} />
              <span className="flex-1">{n.label}</span>
            </Link>
          );
        })}
      </div>
      <div className="mt-auto space-y-3 border-t border-white/[.06] pt-4">
        <div className="flex items-center gap-3 px-2">
          <Avatar name={me?.full_name ?? "Admin"} size="sm" />
          <div className="min-w-0 flex-1">
            <div className="truncate text-sm font-semibold text-white">{me?.full_name}</div>
            <div className="truncate text-xs text-slate-400">{me?.email ?? me?.phone}</div>
          </div>
          <button onClick={logout} aria-label="Log out" title="Log out" className="rounded-lg p-2 text-slate-400 transition hover:bg-white/5 hover:text-white">
            <LogOut className="h-4 w-4" />
          </button>
        </div>
        <div className="px-3 text-xs text-slate-500">Manima AI Tech Solutions</div>
      </div>
    </nav>
  );

  return (
    <FeedbackProvider>
      <div className="min-h-screen bg-[#f6f7f9] lg:pl-[264px]">
        <aside className="fixed inset-y-0 left-0 z-30 hidden w-[264px] bg-[radial-gradient(120%_60%_at_0%_0%,#1e293b_0%,#0b1120_60%)] lg:block">{sidebar}</aside>
        {open && (
          <div className="fixed inset-0 z-40 lg:hidden">
            <div className="adm-fade absolute inset-0 bg-slate-900/60" onClick={() => setOpen(false)} />
            <aside className="adm-fade-up absolute inset-y-0 left-0 w-[280px] bg-[#0b1120] shadow-2xl">{sidebar}</aside>
          </div>
        )}
        <header className="sticky top-0 z-20 border-b border-slate-200/70 bg-[#f6f7f9]/80 backdrop-blur-xl">
          <div className="mx-auto flex max-w-7xl items-center gap-3 px-4 py-3 sm:px-6 lg:px-10">
            <button className="rounded-lg p-1.5 text-slate-700 lg:hidden" aria-label="Menu" onClick={() => setOpen(!open)}>
              {open ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
            </button>
            <form onSubmit={go} className="relative max-w-md flex-1">
              <Search className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
              <input ref={searchRef} value={q} onChange={(e) => setQ(e.target.value)} aria-label="Find a gym"
                placeholder="Find a gym by name, phone or email"
                className="w-full rounded-xl border-0 bg-white py-2.5 pl-10 pr-14 text-sm shadow-sm ring-1 ring-inset ring-slate-200 transition placeholder:text-slate-400 focus:outline-none focus:ring-2 focus:ring-brand-500" />
              <kbd className="pointer-events-none absolute right-3 top-1/2 hidden -translate-y-1/2 rounded-md border border-slate-200 bg-slate-50 px-1.5 py-0.5 text-xs font-semibold text-slate-400 sm:block">Ctrl K</kbd>
            </form>
          </div>
        </header>
        <main className="mx-auto max-w-7xl px-4 pb-16 pt-6 sm:px-6 sm:pt-8 lg:px-10">
          {me && !me.two_factor_enabled && !path.startsWith("/admin/security") && (
            <Link href="/admin/security" className="mb-6 flex items-center gap-3 rounded-xl bg-amber-50 px-4 py-3 text-sm font-medium text-amber-900 ring-1 ring-amber-200">
              <ShieldCheck className="h-5 w-5 shrink-0" />Turn on two-step login for this admin account. In production the console stays locked until you do.
            </Link>
          )}
          {paused && !path.startsWith("/admin/messaging") && (
            <Link href="/admin/messaging" className="mb-6 flex items-center gap-3 rounded-xl bg-rose-50 px-4 py-3 text-sm font-medium text-rose-900 ring-1 ring-rose-200">
              <ShieldAlert className="h-5 w-5 shrink-0" />{paused} Open Message safety.
            </Link>
          )}
          {children}
        </main>
      </div>
    </FeedbackProvider>
  );
}
