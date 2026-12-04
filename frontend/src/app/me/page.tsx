"use client";
import { useEffect, useState } from "react";
import { CalendarCheck, LogOut, QrCode, Receipt } from "lucide-react";
import { Logo } from "@/components/brand";
import { FadeIn, ProgressRing, Stagger, StaggerItem } from "@/components/motion";
import { Milestones, Nudges, StreakCard, type Boost } from "@/components/me-boost";
import { CrowdCard, WorkoutToday } from "@/components/me-gym";
import { MyClasses, MyPlans } from "@/components/me-programs";
import { RenewCard } from "@/components/me-renew";
import { InviteCard, OffersCard, type InviteInfo } from "@/components/me-invite";
import { VisitsMeter } from "@/components/membership-actions";
import { OtpLogin } from "@/components/otp-login";
import { Badge, Button, Card, Empty, Spinner, useLoad, useSubmit } from "@/components/ui";
import { toast } from "@/components/toast";
import { applyTheme, type GymTheme } from "@/lib/theme";
import { api, auth, fmtDate, inr } from "@/lib/api";

type Gym = { member_id: number; member_code: string; member_display_id?: string; gym_code?: string; gym: string; home_branch: { name: string; area: string; code: string };
  pay_online?: boolean;
  theme?: GymTheme | null;
  subscription: { id: number; plan_name: string; end_date: string; days_left: number; amount_due: number; status: string;
    visits_allowed?: number | null; visits_used?: number; visits_left?: number | null; due_date?: string | null; overdue?: boolean } | null;
  payments: { invoice_no: string; amount: number; paid_at: string }[]; recent_visits: string[] };

export default function MemberHome() {
  const [authed, setAuthed] = useState<boolean | null>(null);
  useEffect(() => setAuthed(!!auth.token), []);
  const gyms = useLoad<Gym[]>(() => (authed ? api("/me/gyms", { org: false }) : Promise.resolve([])), [authed]);
  const boost = useLoad<Boost[]>(() => (authed ? api("/me/boost", { org: false }).catch(() => []) : Promise.resolve([])), [authed]);
  const invites = useLoad<InviteInfo[]>(() => (authed ? api("/me/invite", { org: false }).catch(() => []) : Promise.resolve([])), [authed]);

  useEffect(() => { applyTheme(gyms.data?.[0]?.theme); }, [gyms.data]);
  if (authed === null) return <Spinner />;
  return (
    <div className="bg-grid min-h-screen">
    <div className="mx-auto max-w-md p-4 pb-10">
      <header className="mb-6 flex items-center justify-between py-2">
        <Logo href="/me" />
        {authed && <button aria-label="Log out" className="rounded-xl p-2 text-slate-500 hover:bg-white" onClick={() => { auth.clear(); setAuthed(false); }}><LogOut className="h-5 w-5" /></button>}
      </header>
      {!authed ? (
        <FadeIn>
          <Card title="Member login" subtitle="Use the mobile number you gave your gym. We'll send you a 6-digit code.">
            <OtpLogin onDone={() => setAuthed(true)} />
          </Card>
        </FadeIn>
      ) : gyms.loading ? <Spinner /> : !gyms.data?.length ? (
        <Empty title="No membership found">No gym membership is linked to this number yet. Ask your gym to register your mobile number.</Empty>
      ) : (<>{gyms.data.map((g) => {
        const s = g.subscription;
        const bx = boost.data?.find((x) => x.member_id === g.member_id);
        const iv = invites.data?.find((x) => x.member_id === g.member_id);
        const visitsThisMonth = g.recent_visits.filter((v) => new Date(v).getMonth() === new Date().getMonth()).length;
        return (
          <Stagger key={g.member_id} className="mb-6 space-y-4">
            <StaggerItem>
            <div className="relative overflow-hidden rounded-[28px] bg-ink p-6 text-white shadow-lift">
              <div className="pointer-events-none absolute -right-16 -top-16 h-48 w-48 rounded-full bg-brand-500/30 blur-2xl" />
              <div className="relative">
              <div className="text-sm opacity-70">{g.home_branch.name} • {g.home_branch.area}</div>
              <div className="text-xl font-bold">{g.gym}</div>
              <div className="mt-4 flex items-end justify-between">
                <div>
                  <div className="text-xs opacity-70">Member ID</div><div className="font-mono text-lg font-bold tracking-wider">{g.member_display_id ?? g.member_code}</div>
                </div>
                {s ? <Badge tone={s.days_left < 0 ? "red" : s.days_left <= 7 ? "amber" : "green"}>{s.status === "frozen" ? "Frozen" : s.days_left < 0 ? "Expired" : `${s.days_left} days left`}</Badge> : <Badge>No plan</Badge>}
              </div>
              {s && <div className="mt-3 text-sm opacity-90">{s.plan_name} • valid till {fmtDate(s.end_date)}</div>}
              {s && !!s.visits_allowed && <div className="mt-4"><VisitsMeter s={s} dark /></div>}
              {s && s.amount_due > 0 && (
                <div className="mt-3 flex items-center justify-between gap-3 rounded-2xl bg-white/10 p-3">
                  <span className="text-sm text-amber-200">Pending: <b className="text-white">{inr(s.amount_due)}</b>
                    {s.due_date && <span className={s.overdue ? "block text-xs font-semibold text-red-300" : "block text-xs text-white/70"}>{s.overdue ? "Was due" : "Due by"} {fmtDate(s.due_date)}</span>}</span>
                  {g.pay_online && <PayNow subId={s.id} />}
                </div>
              )}
              </div>
            </div>
            </StaggerItem>
            {bx && <StaggerItem><Nudges b={bx} /></StaggerItem>}
            {bx && <StaggerItem><StreakCard b={bx} onChange={boost.reload} /></StaggerItem>}
            <StaggerItem className="grid grid-cols-2 gap-3">
              <div className="rounded-3xl bg-white p-4 shadow-soft ring-1 ring-slate-200/70">
                <div className="flex items-center gap-3">
                  <ProgressRing value={Math.min(1, visitsThisMonth / 20)} size={48} stroke={5} className="text-brand-500"><CalendarCheck className="h-4 w-4" /></ProgressRing>
                  <div><div className="font-display text-2xl font-bold">{visitsThisMonth}</div><div className="text-xs text-slate-500">visits this month</div></div>
                </div>
              </div>
              <a href={`/c/${g.home_branch.code}`} className="rounded-3xl bg-gradient-to-br from-brand-500 to-brand-600 p-4 text-white shadow-glow transition active:scale-[0.97]">
                <QrCode className="h-6 w-6" /><div className="mt-2 font-bold">Check in</div><div className="text-xs text-white/80">or scan the poster QR</div>
              </a>
            </StaggerItem>
            {bx && <StaggerItem><WorkoutToday b={bx} /></StaggerItem>}
            {bx && <StaggerItem><CrowdCard b={bx} /></StaggerItem>}
            {bx && <StaggerItem><Milestones b={bx} /></StaggerItem>}
            {bx && <StaggerItem><RenewCard b={bx} onChange={() => { boost.reload(); gyms.reload(); }} /></StaggerItem>}
            {iv?.offers.length ? <StaggerItem><OffersCard i={iv} /></StaggerItem> : null}
            {iv?.invite && <StaggerItem><InviteCard i={iv} /></StaggerItem>}
            <StaggerItem>
            <Card title="Payments">
              {g.payments.length ? <ul className="space-y-2 text-sm">{g.payments.map((p) => (
                <li key={p.invoice_no} className="flex justify-between"><span>{fmtDate(p.paid_at)} <span className="text-xs text-slate-400">{p.invoice_no}</span></span><b>{inr(p.amount)}</b></li>
              ))}</ul> : <p className="flex items-center gap-2 text-sm text-slate-500"><Receipt className="h-4 w-4" />No payments yet.</p>}
            </Card>
            </StaggerItem>
          </Stagger>
        );
      })}
        <FadeIn className="space-y-4"><MyClasses /><MyPlans /></FadeIn>
      </>)}
    </div>
    </div>
  );
}

function PayNow({ subId }: { subId: number }) {
  const { busy, run } = useSubmit();
  return (
    <Button size="sm" loading={busy} onClick={() => run(async () => {
      try { const l = await api(`/me/subscriptions/${subId}/pay`, { method: "POST", org: false }); window.location.href = l.short_url; }
      catch (e) { toast.error("Couldn't open payment", (e as Error).message); }
    })}>Pay now</Button>
  );
}
