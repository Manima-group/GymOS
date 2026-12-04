"use client";
import {
  Apple, BarChart3, Building2, CalendarDays, Dumbbell, ShoppingBag, PiggyBank, CalendarCheck, CreditCard, LayoutDashboard, ListChecks, Rocket, Settings, ShieldAlert, Smartphone, UserPlus, Users, UsersRound, AlarmClock, Sparkles, History, Megaphone } from "lucide-react";
import { usePathname, useRouter } from "next/navigation";
import { useEffect } from "react";
import { AppLocationBanner } from "@/components/checkin-settings";
import { SetupRequired, Shell, type NavItem } from "@/components/shell";
import { Badge, Select, statusLabel, statusTone } from "@/components/ui";
import { ROLE_LABEL, SessionProvider, useSession } from "@/lib/session";
import { SetupProvider, useSetup } from "@/lib/setup";
import { applyTheme } from "@/lib/theme";

const NAV: NavItem[] = [
  { href: "/app/setup", label: "Setup guide", icon: Rocket, roles: ["owner"], group: "Get started" },
  { href: "/app", label: "Home", icon: LayoutDashboard, roles: ["owner", "manager", "accountant"], group: "Daily work", needsLive: true },
  { href: "/app/insights", label: "Insights", icon: Sparkles, feature: "owner_insights", optional: true, roles: ["owner", "manager"], perm: "reports.read", group: "Daily work", needsLive: true, hint: "Who to contact today and money ahead" },
  { href: "/app/attendance", label: "Check-ins", icon: CalendarCheck, feature: "attendance_qr", group: "Daily work", needsLive: true, hint: "Who came to the gym today" },
  { href: "/app/checkin-review", label: "Check-in review", icon: ShieldAlert, feature: "attendance_qr", roles: ["owner", "manager"], perm: "checkins.review", group: "Daily work", needsLive: true, hint: "Refused and suspicious check-ins" },
  { href: "/app/members", label: "Members", icon: Users, feature: "members", group: "Daily work", needsLive: true, hint: "Add, renew and find members" },
  { href: "/app/trainers", label: "Personal training", icon: Dumbbell, feature: "trainers", optional: true, roles: ["owner", "manager", "front_desk", "trainer"], group: "Daily work", needsLive: true, hint: "PT clients and sessions" },
  { href: "/app/classes", label: "Classes", icon: CalendarDays, feature: "classes", optional: true, group: "Daily work", needsLive: true, hint: "Group classes and bookings" },
  { href: "/app/workouts", label: "Workout & diet", icon: Apple, feature: "workouts", optional: true, roles: ["owner", "manager", "trainer"], group: "Daily work", needsLive: true, hint: "Plans for members" },
  { href: "/app/reports", label: "Renewals due", icon: BarChart3, roles: ["owner", "manager", "front_desk"], group: "Daily work", needsLive: true, hint: "Memberships ending soon" },
  { href: "/app/payments", label: "Payments", icon: CreditCard, feature: "payments", roles: ["owner", "manager", "accountant"], perm: "payments.read", group: "Money", needsLive: true },
  { href: "/app/dues", label: "Dues", icon: AlarmClock, feature: "dues_tracking", optional: true, roles: ["owner", "manager", "front_desk", "accountant"], group: "Money", needsLive: true, hint: "Balances to collect and overdue members" },
  { href: "/app/shop", label: "Shop", icon: ShoppingBag, feature: "pos", optional: true, roles: ["owner", "manager", "front_desk", "accountant"], group: "Money", needsLive: true, hint: "Sell supplements and merchandise" },
  { href: "/app/expenses", label: "Expenses & profit", icon: PiggyBank, feature: "expenses", optional: true, roles: ["owner", "manager", "accountant"], perm: "expenses.write", group: "Money", needsLive: true },
  { href: "/app/leads", label: "Enquiries", icon: UserPlus, feature: "crm", roles: ["owner", "manager", "front_desk"], perm: "leads.read", group: "Grow", needsLive: true, hint: "People interested in joining" },
  { href: "/app/growth", label: "Growth", icon: Megaphone, anyFeature: ["message_automation", "bulk_messages", "coupons", "referrals"], roles: ["owner", "manager"], perm: "reports.read", group: "Grow", needsLive: true, hint: "Messages, coupons and invite a friend" },
  { href: "/app/plans", label: "Membership plans", icon: ListChecks, feature: "memberships", roles: ["owner", "manager"], perm: "plans.write", group: "Your gym" },
  { href: "/app/branches", label: "Branches & QR", icon: Building2, group: "Your gym" },
  { href: "/app/staff", label: "Staff", icon: UsersRound, roles: ["owner", "manager"], perm: "staff.read", group: "Your gym" },
  { href: "/app/activity", label: "Activity log", icon: History, feature: "activity_log", optional: true, roles: ["owner"], group: "Your gym", hint: "Who did what in your gym" },
  { href: "/app/branding", label: "Your gym's app", icon: Smartphone, feature: "white_label", optional: true, roles: ["owner", "manager"], group: "Your gym", hint: "Logo, banners and your own login pages" },
  { href: "/app/settings", label: "Settings", icon: Settings, roles: ["owner"], group: "Your gym" },
];

function OrgSwitcher() {
  const { me, org, switchOrg } = useSession();
  if (!org) return null;
  return (
    <div className="space-y-2 side-card rounded-2xl p-3">
      {me && me.staff_of.length > 1 && (
        <Select aria-label="Switch gym" value={org.org_id} onChange={(e) => { switchOrg(Number(e.target.value)); location.href = "/app"; }}
          className="h-9 bg-white/10 text-white ring-white/10">
          {me.staff_of.map((o) => <option key={o.org_id} value={o.org_id} className="text-slate-900">{o.name}</option>)}
        </Select>
      )}
      <div className="truncate text-sm font-semibold text-white">{org.name}</div>
      <div className="flex flex-wrap items-center gap-1.5">
        <Badge tone="orange">{statusLabel(org.plan)} plan</Badge>
        {org.status !== "active" && <Badge tone={statusTone(org.status)}>{statusLabel(org.status)}</Badge>}
      </div>
      <div className="side-muted text-xs">You are: {ROLE_LABEL[org.role]}</div>
    </div>
  );
}

function Inner({ children }: { children: React.ReactNode }) {
  const { org } = useSession();
  const { setup } = useSetup();
  const path = usePathname();
  const router = useRouter();
  const live = setup ? setup.live : org?.live !== false;
  const item = NAV.find((n) => n.href === path) ?? NAV.filter((n) => n.href !== "/app" && path.startsWith(n.href))[0];
  const gated = !live && item?.needsLive;

  useEffect(() => {
    applyTheme(org?.theme);
    return () => applyTheme(null);
  }, [org?.theme]);

  useEffect(() => {
    // A new gym lands on the setup guide instead of an empty dashboard.
    if (!live && path === "/app" && org?.role === "owner") router.replace("/app/setup");
  }, [live, path, org?.role, router]);

  return (
    <Shell nav={live ? NAV.filter((n) => n.href !== "/app/setup") : NAV} title="Gym" extra={<OrgSwitcher />} setup={setup ? { done: setup.done, total: setup.total, live: setup.live } : null}>
      {/* owners and managers are told when a branch has no location yet (check-in can't be verified there) */}
      {live && (org?.role === "owner" || org?.role === "manager") && path !== "/app/branches" && <AppLocationBanner key={org.org_id} />}
      {gated ? <SetupRequired what={item.label.toLowerCase()} /> : children}
    </Shell>
  );
}

export default function AppLayout({ children }: { children: React.ReactNode }) {
  return <SessionProvider require="staff"><SetupProvider><Inner>{children}</Inner></SetupProvider></SessionProvider>;
}
