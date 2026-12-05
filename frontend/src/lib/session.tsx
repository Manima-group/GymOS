"use client";
import type { GymTheme } from "./theme";
import type { GymBrand } from "./brand";
import { useRouter } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { ApiError, SESSION_ENDED, api, auth } from "./api";

export type StaffOrg = {
  org_id: number; name: string; type: "single" | "multi"; status: string; plan: string;
  role: "owner" | "manager" | "front_desk" | "trainer" | "accountant"; branch_id: number | null; features: string[];
  impersonating?: boolean;
  /** false until the owner finishes the setup wizard and presses "Start your gym". */
  live?: boolean;
  /** Short public gym code (POWERFIT): typed at staff login, printed on member and staff IDs. Identification only. */
  gym_code?: string;
  logo_url?: string | null;
  branch_name?: string | null;
  branch_code?: string | null;
  /** e.g. POWERFIT-S0003; null for Manima support access. */
  staff_id?: string | null;
  /** White-label: the gym's own name, logo and colours replace Gymozo everywhere its staff look. */
  white_label?: boolean;
  brand?: GymBrand | null;
  /** Theme to use (the default look unless the gym has the paid custom-themes add-on). */
  theme?: GymTheme | null;
  /** What this login may do (role defaults adjusted per person when the gym uses custom staff permissions). */
  permissions?: string[];
  /** Per-person changes the owner made on top of the role (feature staff_permissions). */
  extra_permissions?: string[];
  removed_permissions?: string[];
};
export type Me = {
  id: number; full_name: string; email: string | null; phone: string | null; is_platform_admin: boolean;
  staff_of: StaffOrg[];
  member_of: { member_id: number; org_id: number; org_name: string; gym_code?: string; member_code?: string; member_display_id?: string }[];
  two_factor_enabled?: boolean;
};

type Ctx = { me: Me | null; org: StaffOrg | null; has: (f: string) => boolean; can: (perm: string) => boolean; switchOrg: (id: number) => void; logout: () => void; reload: () => Promise<void> };
const SessionCtx = createContext<Ctx | null>(null);

export function SessionProvider({ children, require: need }: { children: ReactNode; require: "staff" | "admin" | "any" }) {
  const router = useRouter();
  const [me, setMe] = useState<Me | null>(null);
  const [org, setOrg] = useState<StaffOrg | null>(null);
  const [blocked, setBlocked] = useState<string | null>(null);
  const [offline, setOffline] = useState(false);

  const reload = useCallback(async () => {
    if (!auth.token) { router.replace("/login"); return; }
    try {
      const m = await api<Me>("/auth/me", { org: false });
      if (need === "admin" && !m.is_platform_admin) { router.replace("/app"); return; }
      if (need === "staff" && !m.staff_of.length && !auth.orgId) {
        router.replace(m.is_platform_admin ? "/admin" : "/me"); return;
      }
      if (need === "staff") {
        const saved = Number(auth.orgId);
        const id = m.staff_of.find((o) => o.org_id === saved)?.org_id ?? (m.is_platform_admin && saved ? saved : m.staff_of[0]?.org_id);
        auth.setOrg(id);
        try {
          setOrg(await api<StaffOrg>("/context"));
        } catch (e) {
          if (e instanceof ApiError && e.status === 402) setBlocked(e.message); else throw e;
        }
      }
      setMe(m);
      setOffline(false);
    } catch (e) {
      // Only a rejected login logs you out. A server that is restarting or unreachable must not wipe the saved login.
      if (e instanceof ApiError && (e.status === 401 || e.status === 403)) {
        auth.clear();
        router.replace("/login");
      } else {
        setOffline(true);
      }
    }
  }, [need, router]);

  useEffect(() => { reload(); }, [reload]);

  // Any request that finds the login no longer valid (or logging out in another tab) sends this tab to the login page.
  useEffect(() => {
    const toLogin = () => router.replace("/login");
    const onStorage = (e: StorageEvent) => { if (e.key === "gymos.token" && !e.newValue) toLogin(); };
    window.addEventListener(SESSION_ENDED, toLogin);
    window.addEventListener("storage", onStorage);
    return () => { window.removeEventListener(SESSION_ENDED, toLogin); window.removeEventListener("storage", onStorage); };
  }, [router]);

  const value: Ctx = {
    me, org, reload,
    has: (f) => !!org?.features.includes(f),
    // UI hint only: the API checks every call again
    can: (p) => !org || org.role === "owner" || !org.permissions || org.permissions.includes(p),
    switchOrg: (id) => { auth.setOrg(id); },
    // a white-label gym's staff go back to their gym's own login page
    logout: () => { auth.clear(); router.replace(org?.white_label && org.gym_code ? `/g/${org.gym_code}` : "/login"); },
  };
  if (blocked) return (
    <div className="bg-grid flex h-screen flex-col items-center justify-center gap-3 p-6 text-center">
      <span className="grid h-14 w-14 place-items-center rounded-2xl bg-amber-50 text-2xl">⏸️</span>
      <h1 className="text-2xl font-bold">Your Gymozo access is paused</h1>
      <p className="max-w-md text-slate-600">{blocked} Contact Manima at business@manima.co.in to renew. Your data is safe.</p>
      <PayToReactivate />
      <button className="text-sm font-semibold text-brand-600" onClick={value.logout}>Log out</button>
    </div>
  );
  if (offline && !me) return (
    <div className="bg-grid flex h-screen flex-col items-center justify-center gap-3 p-6 text-center">
      <h1 className="text-2xl font-bold">Can&apos;t reach the server right now</h1>
      <p className="max-w-md text-slate-600">The server may be restarting. You are still logged in.</p>
      <button className="text-sm font-semibold text-brand-600" onClick={() => { setOffline(false); reload(); }}>Try again</button>
    </div>
  );
  if (!me) return <SplashLoader />;
  return <SessionCtx.Provider value={value}>{children}</SessionCtx.Provider>;
}

/** Owners of a paused gym can renew online (if Manima has online payments set up) without contacting support. */
function PayToReactivate() {
  const [info, setInfo] = useState<{ pay_online_available: boolean; amount_per_period: number; billing_cycle: string } | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { api("/billing/saas").then(setInfo).catch(() => setInfo(null)); }, []);
  if (!info?.pay_online_available) return null;
  return (
    <button disabled={busy} onClick={async () => { setBusy(true); try { const l = await api("/billing/saas/pay-link", { body: { periods: 1 } }); window.location.href = l.short_url; } finally { setBusy(false); } }}
      className="mt-2 inline-flex h-11 items-center gap-2 rounded-xl bg-gradient-to-b from-brand-500 to-brand-600 px-5 text-sm font-semibold text-white shadow-glow transition active:scale-[0.97] disabled:opacity-60">
      Renew now: ₹{Number(info.amount_per_period).toLocaleString("en-IN")} per {info.billing_cycle === "yearly" ? "year" : "month"}
    </button>
  );
}

function SplashLoader() {
  return (
    <div className="flex h-screen flex-col items-center justify-center gap-4">
      <span className="grid h-12 w-12 animate-pulse place-items-center rounded-2xl bg-gradient-to-br from-brand-400 to-brand-600 text-white shadow-glow">
        <svg viewBox="0 0 24 24" className="h-6 w-6" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round"><path d="M6.5 6.5v11M17.5 6.5v11M3 9.5v5M21 9.5v5M6.5 12h11" /></svg>
      </span>
      <span className="text-sm font-medium text-slate-400">Loading your gym…</span>
    </div>
  );
}

export function useSession() {
  const c = useContext(SessionCtx);
  if (!c) throw new Error("useSession outside SessionProvider");
  return c;
}

export const ROLE_LABEL: Record<string, string> = {
  owner: "Owner", manager: "Branch manager", front_desk: "Front desk", trainer: "Trainer", accountant: "Accountant",
};

/** Full member ID as printed on cards and receipts: POWERFIT-M00012. */
export function memberId(org: { gym_code?: string } | null | undefined, code: string | null | undefined): string {
  if (!code) return "";
  return org?.gym_code ? `${org.gym_code}-${code}` : code;
}

export function useMemberId() {
  const { org } = useSession();
  return (code: string | null | undefined) => memberId(org, code);
}
