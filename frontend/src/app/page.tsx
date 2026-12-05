import Link from "next/link";
import { ArrowRight, Bell, Building2, Check, CreditCard, QrCode, Rocket, Settings2, Sparkles, UserPlus, Users } from "lucide-react";
import { Logo } from "@/components/brand";
import { FadeIn, Reveal } from "@/components/motion";
import { API_URL } from "@/lib/api";

type Plan = { code: string; name: string; price_monthly: number; price_yearly: number; limits: Record<string, number>; features: string[] };

async function getPlans(): Promise<Plan[]> {
  try {
    const r = await fetch(`${API_URL}/public/plans`, { next: { revalidate: 300 } });
    return r.ok ? r.json() : [];
  } catch {
    return [];
  }
}

const HIGHLIGHTS: Record<string, string[]> = {
  basic: ["1 branch, up to 300 members", "QR check-in poster", "Members, plans & renewals", "Payments + GST receipts", "Email reminders", "Member app"],
  plus: ["Up to 3 branches, 1,500 members", "Everything in Basic", "SMS reminders + 300 credits/mo", "Leads & enquiry CRM", "Membership freeze", "Multi-branch dashboard, staff roles", "Coming soon: online payments, trainers & classes"],
  premium: ["Unlimited branches & members", "Everything in Plus", "WhatsApp reminders + 1,000 credits/mo", "Anti-cheat rotating QR + geofence", "White-label branding", "Coming soon: workouts, expenses, POS, AI"],
};

const lim = (n: number) => (n < 0 ? "Unlimited" : n.toLocaleString("en-IN"));

export default async function Home() {
  const plans = await getPlans();
  return (
    <div className="bg-white">
      <header className="sticky top-0 z-30 border-b border-slate-100/80 bg-white/80 backdrop-blur-xl">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-5 py-3.5">
          <Logo />
          <nav className="flex items-center gap-2 text-sm font-semibold">
            <a href="#how" className="hidden rounded-lg px-3 py-2 text-slate-600 hover:text-slate-900 sm:inline">How it works</a>
            <a href="#pricing" className="hidden rounded-lg px-3 py-2 text-slate-600 hover:text-slate-900 sm:inline">Pricing</a>
            <Link href="/login" className="rounded-lg px-3 py-2 text-slate-600 hover:text-slate-900">Log in</Link>
            <Link href="/signup" className="rounded-xl bg-gradient-to-b from-brand-500 to-brand-600 px-4 py-2.5 text-white shadow-glow transition active:scale-[0.97]">Start free trial</Link>
          </nav>
        </div>
      </header>

      <section className="relative overflow-hidden">
        <div className="bg-grid pointer-events-none absolute inset-0 [mask-image:radial-gradient(ellipse_at_top,black,transparent_70%)]" />
        <div className="pointer-events-none absolute left-1/2 top-0 h-[480px] w-[880px] -translate-x-1/2 rounded-full bg-brand-200/40 blur-3xl" />
        <div className="relative mx-auto max-w-6xl px-5 pb-20 pt-16 text-center sm:pt-24">
          <FadeIn>
            <span className="inline-flex items-center gap-2 rounded-full bg-white px-3.5 py-1.5 text-xs font-semibold text-brand-700 shadow-soft ring-1 ring-brand-100">
              <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-brand-500" />14-day free trial • No card needed
            </span>
          </FadeIn>
          <FadeIn delay={0.08}>
            <h1 className="mx-auto mt-6 max-w-4xl text-5xl font-extrabold leading-[1.05] tracking-tight text-slate-900 sm:text-7xl">
              Run your gym from <span className="bg-gradient-to-r from-brand-500 to-brand-700 bg-clip-text text-transparent">one simple screen</span>
            </h1>
          </FadeIn>
          <FadeIn delay={0.16}>
            <p className="mx-auto mt-6 max-w-2xl text-lg text-slate-600">
              Members, QR check-in, payments and automatic renewal reminders. So simple your front desk learns it in five minutes.
            </p>
          </FadeIn>
          <FadeIn delay={0.24} className="mt-9 flex flex-wrap justify-center gap-3">
            <Link href="/signup" className="inline-flex h-13 items-center gap-2 rounded-2xl bg-gradient-to-b from-brand-500 to-brand-600 px-7 font-semibold text-white shadow-glow transition hover:-translate-y-0.5 active:scale-[0.97]">
              Start free trial <ArrowRight className="h-4 w-4" />
            </Link>
            <a href="#how" className="inline-flex h-13 items-center rounded-2xl bg-white px-7 font-semibold text-slate-800 shadow-soft ring-1 ring-slate-200 transition hover:-translate-y-0.5">See how it works</a>
          </FadeIn>
        </div>
      </section>

      <section id="how" className="mx-auto max-w-6xl px-5 py-20">
        <Reveal className="text-center">
          <div className="text-sm font-semibold text-brand-600">How it works</div>
          <h2 className="mt-2 text-3xl font-bold sm:text-4xl">Open for business in three steps</h2>
        </Reveal>
        <div className="mt-12 grid gap-5 md:grid-cols-3">
          {[
            [UserPlus, "1. Sign up", "Tell us your gym name and area. Takes one minute."],
            [Settings2, "2. Follow the setup guide", "Add your plans and prices, your team and print your QR poster. We tell you exactly what's left."],
            [Rocket, "3. Start your gym", "Press one button and you're live: add members, take payments and check people in."],
          ].map(([Icon, t, d], i) => {
            const I = Icon as typeof QrCode;
            return (
              <Reveal key={t as string} delay={i * 0.1}>
                <div className="relative h-full rounded-3xl bg-slate-50 p-7 ring-1 ring-slate-200/70">
                  <span className="grid h-12 w-12 place-items-center rounded-2xl bg-white text-brand-600 shadow-soft"><I className="h-6 w-6" /></span>
                  <h3 className="mt-5 text-lg font-bold">{t as string}</h3>
                  <p className="mt-1.5 text-[15px] text-slate-600">{d as string}</p>
                </div>
              </Reveal>
            );
          })}
        </div>
      </section>

      <section className="bg-ink py-20 text-white">
        <div className="mx-auto max-w-6xl px-5">
          <Reveal className="max-w-2xl">
            <div className="text-sm font-semibold text-brand-400">Everything a gym needs</div>
            <h2 className="mt-2 text-3xl font-bold sm:text-4xl">Less paperwork. More renewals.</h2>
          </Reveal>
          <div className="mt-12 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {[
              [QrCode, "QR check-in per branch", "Print a poster with your gym name and area. Members scan and they're in. Expired memberships are blocked automatically."],
              [CreditCard, "Payments & receipts", "Cash, UPI or card. Part payments, dues and GST receipts in one tap."],
              [Bell, "Automatic reminders", "Renewal, dues, birthday and 'we miss you' messages by email, SMS or WhatsApp."],
              [Building2, "Many branches, one login", "See every branch together. Branch managers see only their own branch."],
              [Users, "Enquiries to members", "Walk-ins scan the enquiry QR. Follow up, give a trial, convert."],
              [Sparkles, "AI coming soon", "Churn prediction, an AI WhatsApp assistant and workout plans, ready when you are."],
            ].map(([Icon, t, d], i) => {
              const I = Icon as typeof QrCode;
              return (
                <Reveal key={t as string} delay={(i % 3) * 0.08}>
                  <div className="group h-full rounded-3xl bg-white/[0.04] p-6 ring-1 ring-white/10 transition hover:bg-white/[0.07]">
                    <I className="h-6 w-6 text-brand-400 transition group-hover:scale-110" />
                    <h3 className="mt-4 font-bold">{t as string}</h3>
                    <p className="mt-1.5 text-sm text-slate-400">{d as string}</p>
                  </div>
                </Reveal>
              );
            })}
          </div>
        </div>
      </section>

      <section id="pricing" className="mx-auto max-w-6xl px-5 py-24">
        <Reveal className="text-center">
          <h2 className="text-3xl font-bold sm:text-4xl">Simple, affordable pricing</h2>
          <p className="mt-2 text-slate-600">Pay yearly and get 2 months free.</p>
        </Reveal>
        <div className="mt-12 grid gap-6 md:grid-cols-3">
          {plans.map((p, i) => {
            const hot = p.code === "plus";
            return (
              <Reveal key={p.code} delay={i * 0.08}>
                <div className={`relative flex h-full flex-col rounded-3xl p-7 transition hover:-translate-y-1 ${hot ? "bg-ink text-white shadow-lift ring-2 ring-brand-500" : "bg-white shadow-soft ring-1 ring-slate-200"}`}>
                  {hot && <span className="absolute -top-3 left-7 rounded-full bg-gradient-to-r from-brand-500 to-brand-600 px-3 py-1 text-xs font-bold text-white shadow-glow">Most popular</span>}
                  <h3 className="text-xl font-bold">{p.name}</h3>
                  <div className="mt-4"><span className="font-display text-4xl font-extrabold">₹{Number(p.price_monthly).toLocaleString("en-IN")}</span><span className="opacity-60">/month</span></div>
                  <div className="text-sm opacity-60">or ₹{Number(p.price_yearly).toLocaleString("en-IN")}/year</div>
                  <ul className="mt-7 flex-1 space-y-2.5 text-sm">
                    {(HIGHLIGHTS[p.code] ?? [`${lim(p.limits.max_branches)} branches`, `${lim(p.limits.max_members)} members`]).map((h) => (
                      <li key={h} className="flex gap-2.5"><Check className="mt-0.5 h-4 w-4 shrink-0 text-brand-500" />{h}</li>
                    ))}
                  </ul>
                  <Link href={`/signup?plan=${p.code}`} className={`mt-8 block rounded-2xl py-3 text-center font-semibold transition active:scale-[0.98] ${hot ? "bg-gradient-to-b from-brand-500 to-brand-600 text-white shadow-glow" : "bg-ink text-white hover:bg-ink-3"}`}>
                    Start free trial
                  </Link>
                </div>
              </Reveal>
            );
          })}
        </div>
        <p className="mt-8 text-center text-sm text-slate-500">Extra SMS/WhatsApp credits: 500 for ₹299 • 2,000 for ₹999 • 5,000 for ₹2,199</p>
      </section>

      <footer className="border-t border-slate-100 py-10">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4 px-5 text-sm text-slate-500">
          <Logo />
          <span>Gymozo: fresh air for your gym business. A product of Manima AI Tech Solutions • business@manima.co.in</span>
        </div>
      </footer>
    </div>
  );
}
