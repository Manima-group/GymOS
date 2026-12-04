"use client";
import { motion } from "framer-motion";
import { AlertTriangle, ArrowRight, CalendarCheck, CreditCard, IndianRupee, MessageCircle, QrCode, UserCheck, UserPlus, Users } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState, type ComponentType } from "react";
import { CountUp, Stagger, StaggerItem } from "@/components/motion";
import { TodayPanel } from "@/components/insights";
import { RenewalRequests } from "@/components/renewal-requests";
import { PageHeader } from "@/components/shell";
import { Card, ErrorBox, Select, Skeleton, Stat, cx, useLoad } from "@/components/ui";
import { api, fmtDate, inr } from "@/lib/api";
import { useSession } from "@/lib/session";

function greeting() {
  const h = new Date().getHours();
  return h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
}

export default function Dashboard() {
  const { me, org, has } = useSession();
  const router = useRouter();
  const [branch, setBranch] = useState<string>("");
  const branches = useLoad(() => api("/branches"), [org?.org_id]);
  const needsBranch = org?.type === "multi" && !has("multi_branch_dashboard") && !org.branch_id;
  useEffect(() => {
    if (org && !["owner", "manager", "accountant"].includes(org.role)) router.replace("/app/attendance");
    if (needsBranch && branches.data?.length && !branch) setBranch(String(branches.data[0].id));
  }, [org, router, needsBranch, branches.data, branch]);
  const d = useLoad(() => (needsBranch && !branch ? Promise.resolve(null) : api("/dashboard", { params: { branch_id: branch } })),
    [org?.org_id, branch]);

  const x = d.data;
  const maxRev = Math.max(1, ...(x?.revenue_30d ?? []).map((r: { amount: number }) => Number(r.amount)));
  const maxHour = Math.max(1, ...(x?.peak_hours_30d ?? []).map((r: { count: number }) => r.count));
  const money = (n: number) => inr(Math.round(n));

  return (
    <>
      <PageHeader eyebrow={org?.name} title={`${greeting()}, ${me?.full_name?.split(" ")[0] ?? ""}`} subtitle="Here's how your gym is doing today."
        action={(branches.data?.length ?? 0) > 1 && (
          <Select aria-label="Branch" value={branch} onChange={(e) => setBranch(e.target.value)} className="w-56">
            {!needsBranch && <option value="">All branches</option>}
            {branches.data?.map((b: { id: number; name: string; area: string }) => <option key={b.id} value={b.id}>{b.name} • {b.area}</option>)}
          </Select>
        )} />

      <Stagger className="mb-8 grid grid-cols-2 gap-3 sm:grid-cols-4">
        <QuickAction href="/app/members?add=1" icon={UserPlus} label="Add member" primary />
        <QuickAction href="/app/attendance" icon={QrCode} label="Check someone in" />
        <QuickAction href="/app/members" icon={CreditCard} label="Take a payment" />
        <QuickAction href="/app/reports" icon={MessageCircle} label="Remind renewals" />
      </Stagger>

      {x?.plan?.status === "trial" && (
        <div className="mb-6 flex flex-wrap items-center gap-3 rounded-2xl bg-blue-50 p-4 text-sm text-blue-900 ring-1 ring-blue-100">
          <span className="text-lg">🎁</span>
          <span className="flex-1">Your free trial runs until <b>{fmtDate(x.plan.trial_ends_at)}</b>. To keep going without a break, contact Manima at business@manima.co.in.</span>
        </div>
      )}
      <ErrorBox error={d.error} />
      {d.loading && !x ? (
        <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-32 rounded-3xl" />)}</div>
      ) : x && (
        <div className="space-y-6">
          {has("owner_insights") && ["owner", "manager"].includes(org?.role ?? "") && <TodayPanel />}
          {has("member_engage") && !has("owner_insights") && <RenewalRequests />}
          <Stagger className="grid grid-cols-2 gap-4 lg:grid-cols-4">
            <StaggerItem><Stat label="Active members" tone="green" href="/app/members" value={<CountUp value={x.members_active} />} hint={`${x.members_total} total • ${x.new_members_this_month} joined this month`} icon={<UserCheck className="h-4 w-4" />} /></StaggerItem>
            <StaggerItem><Stat label="Came in today" tone="blue" href="/app/attendance" value={<CountUp value={x.checkins_today} />} icon={<CalendarCheck className="h-4 w-4" />} /></StaggerItem>
            <StaggerItem><Stat label="Collected this month" tone="brand" href="/app/payments" value={<CountUp value={Number(x.revenue_month)} format={money} />} hint={`${inr(x.revenue_today)} today`} icon={<IndianRupee className="h-4 w-4" />} /></StaggerItem>
            <StaggerItem><Stat label="Money still to collect" tone={Number(x.dues_pending) > 0 ? "amber" : "slate"} href="/app/members" value={<CountUp value={Number(x.dues_pending)} format={money} />} hint="Unpaid part of memberships" icon={<AlertTriangle className="h-4 w-4" />} /></StaggerItem>
          </Stagger>

          <div className="grid gap-6 lg:grid-cols-3">
            <Card title="Money collected" subtitle="Last 30 days" className="lg:col-span-2">
              {x.revenue_30d.length ? (
                <div className="flex h-44 items-end gap-1" role="img" aria-label="Daily collections bar chart">
                  {Array.from({ length: 30 }, (_, i) => {
                    const day = new Date(); day.setDate(day.getDate() - 29 + i);
                    const key = day.toLocaleDateString("en-CA");
                    const amt = Number(x.revenue_30d.find((r: { date: string }) => r.date === key)?.amount ?? 0);
                    return (
                      <div key={key} className="group relative flex h-full flex-1 items-end">
                        <motion.div title={`${fmtDate(key)}: ${inr(amt)}`} initial={{ height: 0 }} animate={{ height: amt ? `${Math.max(4, (amt / maxRev) * 100)}%` : 4 }}
                          transition={{ duration: 0.6, delay: i * 0.015, ease: [0.22, 1, 0.36, 1] }}
                          className={cx("w-full rounded-t-md transition-colors", amt ? "bg-gradient-to-t from-brand-600 to-brand-400 group-hover:from-brand-700" : "bg-slate-100")} />
                      </div>
                    );
                  })}
                </div>
              ) : <EmptyChart text="Your first payment will show up here." />}
            </Card>
            <Card title="Needs your attention">
              <ul className="space-y-1">
                <AttentionRow href="/app/reports" label="Memberships ending in 7 days" value={x.expiring_7d} warn={x.expiring_7d > 0} />
                {x.open_leads !== null && <AttentionRow href="/app/leads" label="Open enquiries" value={x.open_leads} warn={x.open_leads > 0} />}
                <AttentionRow label="SMS / WhatsApp credits left" value={x.plan.message_credits} />
              </ul>
              <div className="mt-5 space-y-3 border-t border-slate-100 pt-5">
                <div className="text-xs font-semibold uppercase tracking-wider text-slate-400">Plan usage</div>
                {Object.entries(x.plan.limits as Record<string, number>).filter(([k]) => k.startsWith("max_")).map(([k, v]) => {
                  const used = x.plan.usage[k] ?? 0;
                  return (
                    <div key={k}>
                      <div className="mb-1 flex justify-between text-xs text-slate-600"><span className="capitalize">{k.replace("max_", "")}</span><span>{used} / {v < 0 ? "Unlimited" : v}</span></div>
                      {v > 0 && <div className="h-1.5 overflow-hidden rounded-full bg-slate-100"><motion.div className={cx("h-full rounded-full", used / v > 0.85 ? "bg-amber-500" : "bg-brand-500")} initial={{ width: 0 }} animate={{ width: `${Math.min(100, (used / v) * 100)}%` }} transition={{ duration: 0.8 }} /></div>}
                    </div>
                  );
                })}
              </div>
            </Card>
          </div>

          <Card title="Busiest hours" subtitle="When members check in, last 30 days">
            {x.peak_hours_30d.length ? (
              <div className="flex h-32 items-end gap-1">
                {Array.from({ length: 24 }, (_, h) => {
                  const c = x.peak_hours_30d.find((p: { hour: number }) => p.hour === h)?.count ?? 0;
                  return (
                    <div key={h} className="flex flex-1 flex-col items-center gap-1">
                      <motion.div title={`${h}:00 — ${c} check-ins`} className="w-full rounded-t-md bg-ink" initial={{ height: 0 }} animate={{ height: `${(c / maxHour) * 96}px` }} transition={{ duration: 0.6, delay: h * 0.02 }} />
                      <span className="text-xs text-slate-400">{h % 3 === 0 ? (h === 0 ? "12a" : h < 12 ? `${h}a` : h === 12 ? "12p" : `${h - 12}p`) : ""}</span>
                    </div>
                  );
                })}
              </div>
            ) : <EmptyChart text="Check-ins will show up here once members start scanning the QR." icon={Users} />}
          </Card>
        </div>
      )}
    </>
  );
}

function QuickAction({ href, icon: I, label, primary }: { href: string; icon: ComponentType<{ className?: string }>; label: string; primary?: boolean }) {
  return (
    <StaggerItem>
      <Link href={href} className={cx("group flex h-full items-center gap-3 rounded-2xl p-4 text-sm font-semibold transition-all duration-200 hover:-translate-y-0.5 active:scale-[0.98]",
        primary ? "bg-gradient-to-br from-brand-500 to-brand-600 text-white shadow-glow" : "bg-white text-slate-800 shadow-soft ring-1 ring-slate-200/70 hover:shadow-lift")}>
        <span className={cx("grid h-10 w-10 shrink-0 place-items-center rounded-xl", primary ? "bg-white/20" : "bg-brand-50 text-brand-600")}><I className="h-5 w-5" /></span>
        <span className="leading-tight">{label}</span>
      </Link>
    </StaggerItem>
  );
}

function AttentionRow({ href, label, value, warn }: { href?: string; label: string; value: number; warn?: boolean }) {
  const inner = (
    <>
      <span className="flex-1 text-sm text-slate-600">{label}</span>
      <span className={cx("rounded-full px-2.5 py-0.5 text-sm font-bold", warn ? "bg-amber-100 text-amber-800" : "bg-slate-100 text-slate-700")}>{value}</span>
      {href && <ArrowRight className="h-4 w-4 text-slate-300 transition group-hover:translate-x-0.5 group-hover:text-brand-500" />}
    </>
  );
  return <li>{href ? <Link href={href} className="group -mx-2 flex items-center gap-3 rounded-xl px-2 py-2.5 hover:bg-slate-50">{inner}</Link> : <div className="flex items-center gap-3 py-2.5">{inner}</div>}</li>;
}

function EmptyChart({ text, icon: I = IndianRupee }: { text: string; icon?: ComponentType<{ className?: string }> }) {
  return (
    <div className="flex h-40 flex-col items-center justify-center gap-2 rounded-2xl bg-slate-50 text-center text-sm text-slate-500">
      <I className="h-6 w-6 text-slate-300" />{text}
    </div>
  );
}
