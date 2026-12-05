"use client";
import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import { AtSign, CalendarCheck, Clock, Globe, LogOut, MapPin, MessageCircle, Phone, QrCode, Receipt } from "lucide-react";
import { useEffect, useState } from "react";
import { Logo } from "./brand";
import { BrandedAuthLayout } from "./branded-auth";
import { GymMark } from "./id-card";
import { FadeIn, ProgressRing, Stagger, StaggerItem } from "./motion";
import { Milestones, Nudges, StreakCard, type Boost } from "./me-boost";
import { CrowdCard, WorkoutToday } from "./me-gym";
import { MyClasses, MyPlans } from "./me-programs";
import { RenewCard } from "./me-renew";
import { InviteCard, OffersCard, type InviteInfo } from "./me-invite";
import { VisitsMeter } from "./membership-actions";
import { OtpLogin } from "./otp-login";
import { Badge, Button, Card, Empty, Spinner, cx, useLoad, useSubmit } from "./ui";
import { toast } from "./toast";
import { BANNER_KIND, brandTheme, greeting, useBrandedDocument, useGymBrand, waLink, type Banner, type MemberBrand } from "@/lib/brand";
import { applyTheme, type GymTheme } from "@/lib/theme";
import { api, auth, fmtDate, inr } from "@/lib/api";

type Gym = { member_id: number; member_code: string; member_name?: string; member_display_id?: string; gym_code?: string; gym: string;
  home_branch: { name: string; area: string; code: string };
  pay_online?: boolean;
  theme?: GymTheme | null;
  brand?: MemberBrand | null;
  subscription: { id: number; plan_name: string; end_date: string; days_left: number; amount_due: number; status: string;
    visits_allowed?: number | null; visits_used?: number; visits_left?: number | null; due_date?: string | null; overdue?: boolean } | null;
  payments: { invoice_no: string; amount: number; paid_at: string }[]; recent_visits: string[] };

/**
 * The member app. /me shows every gym the member belongs to; /m/CODE is one gym's own app: for a white-label gym
 * it carries that gym's logo, cover, banners, photos, hours and contact, and nothing from Gymozo.
 */
export function MemberHome({ gymCode }: { gymCode?: string }) {
  const [authed, setAuthed] = useState<boolean | null>(null);
  useEffect(() => setAuthed(!!auth.token), []);
  const { brand: publicBrand } = useGymBrand(gymCode);
  const all = useLoad<Gym[]>(() => (authed ? api("/me/gyms", { org: false }) : Promise.resolve([])), [authed]);
  const boost = useLoad<Boost[]>(() => (authed ? api("/me/boost", { org: false }).catch(() => []) : Promise.resolve([])), [authed]);
  const invites = useLoad<InviteInfo[]>(() => (authed ? api("/me/invite", { org: false }).catch(() => []) : Promise.resolve([])), [authed]);
  const mine = all.data?.filter((g) => !gymCode || g.gym_code === gymCode);
  const gyms = mine?.length ? mine : all.data;
  const brand: MemberBrand | null = gyms?.[0]?.brand ?? null;
  const shownBrand = brand ?? (publicBrand?.white_label ? publicBrand : null);

  useEffect(() => { applyTheme(gyms?.[0]?.theme ?? brandTheme(shownBrand)); }, [gyms, shownBrand]);
  useBrandedDocument(shownBrand);
  if (authed === null) return <Spinner />;

  // ---- login ----
  if (!authed) {
    const login = <OtpLogin gymCode={gymCode} onDone={() => setAuthed(true)} />;
    if (publicBrand?.white_label) return (
      <BrandedAuthLayout brand={publicBrand} eyebrow="Member login">
        <p className="-mt-3 mb-5 text-[15px] text-slate-500">Use the mobile number you gave us. We&apos;ll send you a 6-digit code.</p>
        {login}
      </BrandedAuthLayout>
    );
    return (
      <div className="bg-grid min-h-screen"><div className="mx-auto max-w-md p-4 pb-10">
        <header className="mb-6 flex items-center py-2">
          {publicBrand ? <GymTitle name={publicBrand.name} logo={publicBrand.logo_url} color={publicBrand.accent} /> : <Logo href="/me" />}
        </header>
        <FadeIn>
          <Card title="Member login" subtitle="Use the mobile number you gave your gym. We'll send you a 6-digit code.">{login}</Card>
        </FadeIn>
      </div></div>
    );
  }

  const logout = () => { auth.clear(); setAuthed(false); };
  const firstName = gyms?.[0]?.member_name?.split(" ")[0];
  return (
    <div className="bg-grid min-h-screen">
    <div className="mx-auto max-w-md p-4 pb-10">
      <header className="mb-5 flex items-center justify-between gap-3 py-2">
        {shownBrand ? <GymTitle name={shownBrand.app_name} logo={shownBrand.logo_url} color={shownBrand.accent} /> : <Logo href="/me" />}
        <button aria-label="Log out" className="rounded-xl p-2 text-slate-500 hover:bg-white" onClick={logout}><LogOut className="h-5 w-5" /></button>
      </header>
      {all.loading ? <Spinner /> : !gyms?.length ? (
        <Empty title="No membership found">No gym membership is linked to this number yet. Ask your gym to register your mobile number.</Empty>
      ) : (<>
        {brand && (
          <FadeIn className="mb-4">
            <h1 className="font-display text-2xl font-bold tracking-tight text-slate-900">{greeting()}{firstName ? `, ${firstName}` : ""}</h1>
            <p className="text-[15px] text-slate-500">{brand.tagline ?? `Welcome to ${brand.app_name}`}</p>
          </FadeIn>
        )}
        {brand && brand.banners.length > 0 && <FadeIn className="mb-4"><BannerCarousel banners={brand.banners} /></FadeIn>}
        {gyms.map((g) => <GymBlock key={g.member_id} g={g} boost={boost.data?.find((x) => x.member_id === g.member_id)} invite={invites.data?.find((x) => x.member_id === g.member_id)} reloadBoost={boost.reload} reloadGyms={all.reload} />)}
        <FadeIn className="space-y-4"><MyClasses /><MyPlans /></FadeIn>
        {brand && <FadeIn className="mt-4"><YourGym b={brand} /></FadeIn>}
      </>)}
    </div>
    </div>
  );
}

function GymTitle({ name, logo, color }: { name: string; logo: string | null; color?: string | null }) {
  return (
    <div className="flex min-w-0 items-center gap-3">
      <GymMark name={name} logoUrl={logo} color={color} className="h-11 w-11 rounded-2xl text-lg" />
      <span className="truncate font-display text-lg font-bold text-slate-900">{name}</span>
    </div>
  );
}

function GymBlock({ g, boost: bx, invite: iv, reloadBoost, reloadGyms }: { g: Gym; boost?: Boost; invite?: InviteInfo; reloadBoost: () => void; reloadGyms: () => void }) {
  const s = g.subscription;
  const visitsThisMonth = g.recent_visits.filter((v) => new Date(v).getMonth() === new Date().getMonth()).length;
  return (
    <Stagger className="mb-6 space-y-4">
      <StaggerItem>
      <div className="relative overflow-hidden rounded-[28px] bg-ink p-6 text-white shadow-lift">
        <div className="pointer-events-none absolute -right-16 -top-16 h-48 w-48 rounded-full bg-brand-500/30 blur-2xl" />
        <div className="relative">
        <div className="text-sm opacity-70">{g.home_branch.name} • {g.home_branch.area}</div>
        <div className="text-xl font-bold">{g.brand?.app_name ?? g.gym}</div>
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
      {bx && <StaggerItem><StreakCard b={bx} onChange={reloadBoost} /></StaggerItem>}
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
      {bx && <StaggerItem><RenewCard b={bx} onChange={() => { reloadBoost(); reloadGyms(); }} /></StaggerItem>}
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
}

/** Offers, events and news from the gym, one at a time; moves on every 6 seconds (not under reduced motion). */
export function BannerCarousel({ banners }: { banners: Banner[] }) {
  const [i, setI] = useState(0);
  const [paused, setPaused] = useState(false);
  const reduce = useReducedMotion();
  const n = banners.length;
  useEffect(() => {
    if (n < 2 || paused || reduce) return;
    const t = setInterval(() => setI((x) => (x + 1) % n), 6000);
    return () => clearInterval(t);
  }, [n, paused, reduce]);
  const b = banners[i % n];
  const inner = (
    <div className="relative aspect-[16/8] w-full overflow-hidden rounded-[24px] bg-ink text-white shadow-lift">
      <AnimatePresence mode="popLayout" initial={false}>
        <motion.div key={b.id} className="absolute inset-0" initial={{ opacity: 0, x: reduce ? 0 : 24 }} animate={{ opacity: 1, x: 0 }} exit={{ opacity: 0, x: reduce ? 0 : -24 }} transition={{ duration: 0.4, ease: [0.22, 1, 0.36, 1] }}>
          {b.image_url ? <img src={b.image_url} alt="" className="absolute inset-0 h-full w-full object-cover" />
            : <div className="absolute inset-0 bg-gradient-to-br from-brand-500 to-brand-700" />}
          <div className="absolute inset-0 bg-gradient-to-t from-black/75 via-black/20 to-transparent" />
          <div className="absolute inset-x-0 bottom-0 p-5">
            <span className="rounded-full bg-white/20 px-2.5 py-0.5 text-xs font-semibold uppercase tracking-[0.12em] backdrop-blur">{BANNER_KIND[b.kind]}</span>
            <div className="mt-2 font-display text-xl font-bold leading-tight">{b.title}</div>
            {b.body && <div className="mt-0.5 line-clamp-2 text-sm text-white/85">{b.body}</div>}
          </div>
        </motion.div>
      </AnimatePresence>
    </div>
  );
  return (
    <div onMouseEnter={() => setPaused(true)} onMouseLeave={() => setPaused(false)} onFocus={() => setPaused(true)} onBlur={() => setPaused(false)}>
      {b.link_url ? <a href={b.link_url} target="_blank" rel="noopener noreferrer" aria-label={b.title}>{inner}</a> : inner}
      {n > 1 && (
        <div className="mt-2.5 flex justify-center gap-1.5">
          {banners.map((x, k) => (
            <button key={x.id} type="button" aria-label={`Show ${x.title}`} aria-current={k === i % n}
              onClick={() => setI(k)} className={cx("h-1.5 rounded-full transition-all", k === i % n ? "w-6 bg-brand-500" : "w-1.5 bg-slate-300")} />
          ))}
        </div>
      )}
    </div>
  );
}

/** The gym's photos, opening hours and contact buttons. */
export function YourGym({ b }: { b: MemberBrand }) {
  const c = b.contact ?? {};
  const actions = [
    c.whatsapp && { href: waLink(c.whatsapp, `Hi ${b.app_name}!`), label: "WhatsApp", icon: MessageCircle, primary: true },
    c.phone && { href: `tel:${c.phone.replace(/\s/g, "")}`, label: "Call", icon: Phone },
    c.map_url && { href: c.map_url, label: "Directions", icon: MapPin },
    c.instagram && { href: `https://instagram.com/${c.instagram}`, label: "Instagram", icon: AtSign },
    c.website && { href: c.website, label: "Website", icon: Globe },
  ].filter(Boolean) as { href: string; label: string; icon: typeof Phone; primary?: boolean }[];
  if (!b.photos.length && !b.hours.length && !actions.length && !c.address) return null;
  return (
    <Card title={`About ${b.app_name}`}>
      {b.photos.length > 0 && (
        <div className="-mx-1 mb-4 flex snap-x gap-2.5 overflow-x-auto px-1 pb-1">
          {b.photos.map((p) => <img key={p} src={p} alt="" className="h-28 w-40 shrink-0 snap-start rounded-2xl object-cover ring-1 ring-slate-200" />)}
        </div>
      )}
      {b.hours.length > 0 && (
        <div className="mb-4">
          <div className="mb-1.5 flex items-center gap-1.5 text-sm font-semibold text-slate-700"><Clock className="h-4 w-4 text-brand-600" />Opening hours</div>
          <dl className="space-y-1 text-sm">{b.hours.map((h, k) => (
            <div key={k} className="flex justify-between gap-3"><dt className="text-slate-500">{h.label}</dt><dd className="font-semibold text-slate-800">{h.time}</dd></div>
          ))}</dl>
        </div>
      )}
      {c.address && <p className="mb-4 flex gap-1.5 text-sm text-slate-600"><MapPin className="mt-0.5 h-4 w-4 shrink-0 text-brand-600" />{c.address}</p>}
      {actions.length > 0 && (
        <div className="grid grid-cols-2 gap-2">
          {actions.map((a) => (
            <a key={a.label} href={a.href} target={a.href.startsWith("http") ? "_blank" : undefined} rel="noopener noreferrer"
              className={cx("flex h-11 items-center justify-center gap-2 rounded-xl text-sm font-semibold transition active:scale-[0.97]",
                a.primary ? "col-span-2 bg-[#25D366] text-white shadow-soft" : "bg-slate-100 text-slate-700 hover:bg-slate-200")}>
              <a.icon className="h-4 w-4" />{a.label}
            </a>
          ))}
        </div>
      )}
    </Card>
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
