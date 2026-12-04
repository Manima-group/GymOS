"use client";
/** Owner insights (feature owner_insights): today's to-do, drop-offs, money forecast, last week. */
import { AnimatePresence, motion } from "framer-motion";
import {
  ArrowRight, Cake, Check, HandCoins, HeartPulse, MessageCircle, PhoneCall, RotateCcw, Sparkles, TrendingDown, UserPlus, Wallet,
} from "lucide-react";
import Link from "next/link";
import { useState, type ComponentType } from "react";
import { CountUp } from "./motion";
import { Badge, Button, Empty, Skeleton, cx, useLoad } from "./ui";
import { api, fmtDate, inr } from "@/lib/api";

export type TodoItem = { kind: string; ref_id: number; member_id: number | null; name: string; phone: string; title: string; why: string;
  message: string; value: number | null; priority: number; href: string | null; whatsapp_url: string | null };
export type Today = { date: string; count: number; done_today: number; by_kind: Record<string, number>; value_at_stake: number; items: TodoItem[] };

export const KIND: Record<string, { label: string; icon: ComponentType<{ className?: string }>; tone: string }> = {
  renew: { label: "Renewal", icon: RotateCcw, tone: "bg-brand-50 text-brand-600" },
  lapsed: { label: "Win back", icon: HeartPulse, tone: "bg-violet-50 text-violet-600" },
  dues: { label: "Dues", icon: Wallet, tone: "bg-red-50 text-red-600" },
  dropoff: { label: "Going quiet", icon: TrendingDown, tone: "bg-amber-50 text-amber-600" },
  lead: { label: "Enquiry", icon: UserPlus, tone: "bg-blue-50 text-blue-600" },
  birthday: { label: "Birthday", icon: Cake, tone: "bg-pink-50 text-pink-600" },
  request: { label: "Asked to renew", icon: HandCoins, tone: "bg-emerald-50 text-emerald-600" },
};

/** The to-do list: tap WhatsApp to send the ready message, tick when done. */
export function TodoList({ data, onChange, limit }: { data: Today; onChange: () => void; limit?: number }) {
  const [gone, setGone] = useState<string[]>([]);
  const items = data.items.filter((x) => !gone.includes(`${x.kind}:${x.ref_id}`)).slice(0, limit);
  const done = async (x: TodoItem) => {
    setGone((g) => [...g, `${x.kind}:${x.ref_id}`]);
    await api("/insights/today/done", { body: { kind: x.kind, ref_id: x.ref_id } });
    onChange();
  };
  if (!items.length) return (
    <Empty icon={Sparkles} title="All caught up">Nobody needs a call right now. New items appear here every morning.</Empty>
  );
  return (
    <ul className="space-y-2">
      <AnimatePresence initial={false}>
        {items.map((x, i) => {
          const k = KIND[x.kind] ?? KIND.renew;
          return (
            <motion.li key={`${x.kind}:${x.ref_id}`} layout initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0, transition: { delay: Math.min(i, 8) * 0.03 } }}
              exit={{ opacity: 0, x: 40, transition: { duration: 0.25 } }}
              className="group flex items-center gap-3 rounded-2xl bg-white p-3 ring-1 ring-slate-200/70 transition hover:shadow-soft sm:p-3.5">
              <span className={cx("grid h-10 w-10 shrink-0 place-items-center rounded-xl", k.tone)}><k.icon className="h-5 w-5" /></span>
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
                  {x.href ? <Link href={x.href} className="truncate font-semibold text-slate-900 hover:text-brand-700">{x.name}</Link> : <span className="font-semibold">{x.name}</span>}
                  <span className="text-xs font-semibold uppercase tracking-wide text-slate-400">{k.label}</span>
                </div>
                <div className="text-sm text-slate-500 sm:truncate">{x.why}</div>
              </div>
              {x.value ? <span className="hidden text-sm font-semibold tabular-nums text-slate-700 sm:block">{inr(x.value)}</span> : null}
              <div className="flex shrink-0 gap-1.5">
                {x.whatsapp_url && (
                  <a href={x.whatsapp_url} target="_blank" rel="noopener noreferrer" title={x.message}
                    className="grid h-9 w-9 place-items-center rounded-xl bg-emerald-50 text-emerald-600 ring-1 ring-emerald-200 transition hover:bg-emerald-100" aria-label={`WhatsApp ${x.name}`}>
                    <MessageCircle className="h-4 w-4" />
                  </a>
                )}
                {x.phone && (
                  <a href={`tel:${x.phone}`} className="grid h-9 w-9 place-items-center rounded-xl bg-slate-50 text-slate-600 ring-1 ring-slate-200 transition hover:bg-slate-100 sm:hidden" aria-label={`Call ${x.name}`}>
                    <PhoneCall className="h-4 w-4" />
                  </a>
                )}
                <button onClick={() => done(x)} aria-label="Mark done"
                  className="grid h-9 w-9 place-items-center rounded-xl bg-white text-slate-400 ring-1 ring-slate-200 transition hover:bg-brand-500 hover:text-white hover:ring-brand-500">
                  <Check className="h-4 w-4" />
                </button>
              </div>
            </motion.li>
          );
        })}
      </AnimatePresence>
    </ul>
  );
}

/** Home page panel: the top of today's list with a progress ring. */
export function TodayPanel() {
  const t = useLoad<Today>(() => api("/insights/today"));
  if (t.loading && !t.data) return <Skeleton className="h-64 rounded-3xl" />;
  if (!t.data) return null;
  const total = t.data.count + t.data.done_today;
  const pct = total ? t.data.done_today / total : 1;
  return (
    <section className="overflow-hidden rounded-3xl bg-white shadow-soft ring-1 ring-slate-200/70">
      <div className="relative flex flex-wrap items-center gap-4 bg-ink p-5 text-white sm:p-6">
        <div className="pointer-events-none absolute -right-10 -top-16 h-48 w-48 rounded-full bg-brand-500/30 blur-3xl" />
        <div className="relative flex-1">
          <div className="text-xs font-semibold uppercase tracking-[0.14em] text-brand-300">Today&apos;s to-do</div>
          <div className="mt-1 font-display text-2xl font-bold">{t.data.count ? `${t.data.count} people to contact` : "All caught up"}</div>
          {t.data.value_at_stake > 0 && <div className="text-sm text-white/70">₹<CountUp value={t.data.value_at_stake} /> in renewals and dues at stake</div>}
        </div>
        <div className="relative flex items-center gap-3">
          <div className="text-right text-xs text-white/70"><b className="block font-display text-lg text-white">{t.data.done_today}/{total}</b>done</div>
          <svg width="44" height="44" viewBox="0 0 44 44" className="-rotate-90"><circle cx="22" cy="22" r="18" stroke="rgba(255,255,255,.15)" strokeWidth="5" fill="none" />
            <motion.circle cx="22" cy="22" r="18" stroke="currentColor" className="text-brand-400" strokeWidth="5" fill="none" strokeLinecap="round"
              strokeDasharray={113} initial={{ strokeDashoffset: 113 }} animate={{ strokeDashoffset: 113 * (1 - pct) }} transition={{ duration: 0.8 }} /></svg>
        </div>
      </div>
      <div className="p-4 sm:p-5">
        <TodoList data={t.data} onChange={t.reload} limit={5} />
        {t.data.count > 5 && (
          <Link href="/app/insights" className="mt-3 flex items-center justify-center gap-1.5 rounded-xl py-2 text-sm font-semibold text-brand-700 hover:bg-brand-50">
            See all {t.data.count}<ArrowRight className="h-4 w-4" />
          </Link>
        )}
      </div>
    </section>
  );
}

export type Forecast = {
  days: number; renewal_rate: number; renewal_rate_sample: number; expected_total: number; expected_renewals: number; renewals_possible: number;
  at_risk_value: number; buckets: Record<"likely" | "unsure" | "at_risk", { count: number; value: number }>; dues_due_soon: number; dues_overdue: number;
  collected_last_30: number; weeks: { week_start: string; expected: number; count: number }[];
  renewals: { member_id: number; name: string; phone: string; plan: string; end_date: string; value: number; chance: string; last_visit: string | null }[];
};

export const CHANCE: Record<string, { label: string; tone: "green" | "amber" | "red"; bar: string; hint: string }> = {
  likely: { label: "Likely", tone: "green", bar: "bg-emerald-500", hint: "Trained in the last 7 days" },
  unsure: { label: "Unsure", tone: "amber", bar: "bg-amber-400", hint: "Last visit 1–2 weeks ago" },
  at_risk: { label: "At risk", tone: "red", bar: "bg-red-500", hint: "Not seen for 2+ weeks or going quiet" },
};

export function ForecastView({ f }: { f: Forecast }) {
  const maxW = Math.max(1, ...f.weeks.map((w) => Number(w.expected)));
  const possible = Number(f.renewals_possible) || 1;
  return (
    <div className="space-y-6">
      <div className="grid gap-4 lg:grid-cols-3">
        <div className="relative overflow-hidden rounded-3xl bg-ink p-6 text-white lg:col-span-2">
          <div className="pointer-events-none absolute -bottom-20 -right-10 h-56 w-56 rounded-full bg-brand-500/25 blur-3xl" />
          <div className="relative text-sm text-white/70">Expected in the next {f.days} days</div>
          <div className="relative font-display text-5xl font-bold tracking-tight">₹<CountUp value={Number(f.expected_total)} /></div>
          <div className="relative mt-1 text-sm text-white/60">
            Renewals {inr(f.expected_renewals)} · dues {inr(Number(f.dues_due_soon))} due soon{Number(f.dues_overdue) > 0 ? ` + ${inr(f.dues_overdue)} overdue` : ""}
          </div>
          <div className="relative mt-6 flex h-28 items-end gap-3">
            {f.weeks.map((w, i) => (
              <div key={w.week_start} className="flex flex-1 flex-col items-center gap-1.5">
                <span className="text-xs font-semibold tabular-nums text-white/80">{Number(w.expected) ? inr(w.expected) : ""}</span>
                <motion.div className="w-full rounded-t-lg bg-gradient-to-t from-brand-600 to-brand-400" initial={{ height: 0 }}
                  animate={{ height: `${Math.max(4, (Number(w.expected) / maxW) * 72)}px` }} transition={{ duration: 0.7, delay: i * 0.06 }} />
                <span className="text-[11px] text-white/50">{i === 0 ? "This week" : `${fmtDate(w.week_start).slice(0, 6)}`}</span>
              </div>
            ))}
          </div>
        </div>
        <div className="rounded-3xl bg-white p-6 shadow-soft ring-1 ring-slate-200/70">
          <div className="text-sm font-semibold text-slate-900">Renewals coming up</div>
          <div className="text-xs text-slate-500">{inr(f.renewals_possible)} if everyone renews</div>
          <div className="mt-4 flex h-3 overflow-hidden rounded-full bg-slate-100">
            {(["likely", "unsure", "at_risk"] as const).map((k) => (
              <motion.div key={k} className={CHANCE[k].bar} initial={{ width: 0 }} animate={{ width: `${(Number(f.buckets[k].value) / possible) * 100}%` }} transition={{ duration: 0.8 }} />
            ))}
          </div>
          <ul className="mt-4 space-y-2.5">
            {(["likely", "unsure", "at_risk"] as const).map((k) => (
              <li key={k} className="flex items-center gap-3 text-sm">
                <span className={cx("h-2.5 w-2.5 rounded-full", CHANCE[k].bar)} />
                <span className="flex-1"><b>{CHANCE[k].label}</b> <span className="text-slate-500">· {f.buckets[k].count}</span><span className="block text-xs text-slate-400">{CHANCE[k].hint}</span></span>
                <span className="font-semibold tabular-nums">{inr(f.buckets[k].value)}</span>
              </li>
            ))}
          </ul>
          <p className="mt-4 border-t border-slate-100 pt-3 text-xs text-slate-500">
            Based on your renewal rate of <b>{Math.round(f.renewal_rate * 100)}%</b>{f.renewal_rate_sample < 10 ? " (estimated: not much history yet)" : ` over ${f.renewal_rate_sample} memberships`}.
            Collected last 30 days: {inr(f.collected_last_30)}.
          </p>
        </div>
      </div>
      {f.renewals.length > 0 && (
        <div className="overflow-hidden rounded-3xl bg-white shadow-soft ring-1 ring-slate-200/70">
          <div className="border-b border-slate-100 px-5 py-4 text-sm font-semibold">Who is due to renew</div>
          <ul className="divide-y divide-slate-100">
            {f.renewals.map((r) => (
              <li key={r.member_id + r.end_date} className="flex flex-wrap items-center gap-3 px-5 py-3 text-sm">
                <Link href={`/app/members/${r.member_id}`} className="min-w-0 flex-1 font-medium hover:text-brand-700">{r.name}<span className="block text-xs font-normal text-slate-500">{r.plan} · ends {fmtDate(r.end_date)}{r.last_visit ? ` · last visit ${fmtDate(r.last_visit)}` : " · no visits yet"}</span></Link>
                <Badge tone={CHANCE[r.chance].tone}>{CHANCE[r.chance].label}</Badge>
                <span className="w-20 text-right font-semibold tabular-nums">{inr(r.value)}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

export type Dropoff = { member_id: number; name: string; phone: string; code: string; reason: string; last_visit: string | null; days_since: number | null;
  usual_per_week: number; recent_per_week: number; plan: string; end_date: string; days_left: number; whatsapp_url: string };

export function DropoffList({ items }: { items: Dropoff[] }) {
  if (!items.length) return <Empty icon={Sparkles} title="Nobody is slipping away">Members who suddenly train less show up here, before they quit.</Empty>;
  return (
    <div className="grid gap-3 md:grid-cols-2">
      {items.map((d, i) => (
        <motion.div key={d.member_id} initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0, transition: { delay: Math.min(i, 10) * 0.04 } }}
          className="rounded-2xl bg-white p-4 shadow-soft ring-1 ring-slate-200/70">
          <div className="flex items-start gap-3">
            <span className="grid h-10 w-10 shrink-0 place-items-center rounded-full bg-amber-50 font-display font-bold text-amber-700">{d.name[0]}</span>
            <div className="min-w-0 flex-1">
              <Link href={`/app/members/${d.member_id}`} className="font-semibold hover:text-brand-700">{d.name}</Link>
              <div className="text-sm text-slate-600">{d.reason}</div>
              <div className="mt-0.5 text-xs text-slate-400">{d.plan} · {d.days_left} days left{d.last_visit ? ` · last visit ${fmtDate(d.last_visit)}` : ""}</div>
            </div>
          </div>
          <div className="mt-3 flex items-end justify-between gap-3">
            <div className="flex items-end gap-1" aria-label="Visits per week, usual vs last 2 weeks">
              <Bar label="Usual" v={d.usual_per_week} max={Math.max(d.usual_per_week, 1)} tone="bg-slate-300" />
              <Bar label="Now" v={d.recent_per_week} max={Math.max(d.usual_per_week, 1)} tone="bg-amber-500" />
            </div>
            <a href={d.whatsapp_url} target="_blank" rel="noopener noreferrer"><Button size="sm" variant="secondary"><MessageCircle className="h-4 w-4 text-emerald-600" />Check in on them</Button></a>
          </div>
        </motion.div>
      ))}
    </div>
  );
}

function Bar({ label, v, max, tone }: { label: string; v: number; max: number; tone: string }) {
  return (
    <div className="flex w-12 flex-col items-center gap-1">
      <span className="text-[11px] font-semibold tabular-nums text-slate-600">{v}/wk</span>
      <div className="flex h-10 w-6 items-end rounded-md bg-slate-50"><motion.div className={cx("w-full rounded-md", tone)} initial={{ height: 0 }} animate={{ height: `${Math.max(6, (v / max) * 100)}%` }} transition={{ duration: 0.6 }} /></div>
      <span className="text-[10px] text-slate-400">{label}</span>
    </div>
  );
}
