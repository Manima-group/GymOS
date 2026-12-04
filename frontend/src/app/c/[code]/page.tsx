"use client";
import Link from "next/link";
import { useParams, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { CheckCircle2, LocateFixed, MapPin, ShieldCheck, XCircle } from "lucide-react";
import { OtpLogin } from "@/components/otp-login";
import { Button, Spinner, useLoad } from "@/components/ui";
import { ApiError, api, auth, fmtDate } from "@/lib/api";

type Landing = { branch_code: string; branch_name: string; area: string; gym_name: string; branding: { primary_color?: string; logo_url?: string; app_name?: string; white_label?: boolean };
  rotating_qr: boolean; enquiry_enabled: boolean; location_check: boolean };

type Ok = { duplicate: boolean; message: string; at_local: string; member: { name: string }; branch: { name: string; area: string }; warning?: string | null; celebrate?: string | null;
  subscription: { plan_name: string; end_date: string; days_left: number; amount_due: number; visits_allowed?: number | null; visits_left?: number | null } | null };
type Refused = { code: string; message: string };

/** What the member can do about each refusal (the server's message comes first). */
const NEXT_STEP: Record<string, string> = {
  too_far: "Open this page when you are inside the gym. If you are already here, turn on precise location and try again.",
  location_denied: "Tap the lock icon next to the web address, set Location to Allow, then press Try again.",
  location_inaccurate: "Step near the entrance or a window so your phone gets a GPS signal.",
  location_timeout: "Step near the entrance or a window, turn on precise location, and try again.",
  outside_hours: "Check-in opens 30 minutes before the gym opens.",
  membership_inactive: "Renew at the front desk and you can check in straight away.",
  wrong_branch: "Ask the front desk if you want to train at this branch.",
  not_a_member: "Make sure you logged in with the mobile number you gave the gym.",
  qr_expired: "Scan the live QR code on the reception screen again.",
  rate_limited: "Please wait a few minutes, or ask the front desk to check you in.",
  no_visits_left: "Buy a new pack at the front desk and you can check in straight away.",
  dues_overdue: "Pay at the front desk (cash, UPI or card) and scan again.",
};

type Fix = { latitude?: number; longitude?: number; accuracy?: number; timedOut?: boolean };

/** Ask the browser for a fresh, precise position. Never decides anything itself: it only reports. */
function getFix(): Promise<Fix> {
  return new Promise((resolve) => {
    if (!("geolocation" in navigator)) return resolve({});
    navigator.geolocation.getCurrentPosition(
      (p) => resolve({ latitude: p.coords.latitude, longitude: p.coords.longitude, accuracy: p.coords.accuracy }),
      (e) => resolve({ timedOut: e.code !== e.PERMISSION_DENIED }),
      { enableHighAccuracy: true, timeout: 15000, maximumAge: 0 },
    );
  });
}

type Step = "start" | "login" | "explain" | "busy";

function CheckIn() {
  const { code } = useParams<{ code: string }>();
  const token = useSearchParams().get("t");
  const landing = useLoad<Landing>(() => api(`/public/branches/${code}`, { org: false }), [code]);
  const [loggedIn, setLoggedIn] = useState(false);
  const [step, setStep] = useState<Step>("start");
  const [ok, setOk] = useState<Ok | null>(null);
  const [refused, setRefused] = useState<Refused | null>(null);
  useEffect(() => setLoggedIn(!!auth.token), []);

  const send = async () => {
    setStep("busy"); setRefused(null);
    const fix = landing.data?.location_check ? await getFix() : {};
    try {
      const r = await api<Ok>("/me/checkin", { org: false, body: {
        branch_code: code, token: token ?? undefined, latitude: fix.latitude, longitude: fix.longitude, accuracy: fix.accuracy } });
      setOk(r);
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) { auth.clear(); setLoggedIn(false); setStep("login"); return; }
      const c = e instanceof ApiError ? e.code ?? "error" : "error";
      // the server said "no location"; if the phone simply couldn't get a GPS fix, say that instead
      const key = c === "location_denied" && fix.timedOut ? "location_timeout" : c;
      const message = key === "location_timeout" ? "We couldn't find your location in time." : (e as Error).message;
      setRefused({ code: key, message });
    }
    setStep("start");
  };

  /** Member pressed "Member check-in": log in first if needed, then explain the location check, then send. */
  const begin = () => {
    if (!loggedIn) return setStep("login");
    if (landing.data?.location_check) return setStep("explain");
    void send();
  };

  if (landing.loading) return <Spinner />;
  if (landing.error || !landing.data) return <p className="p-10 text-center text-slate-500">This QR code is not active.</p>;
  const g = landing.data;
  const color = g.branding.primary_color ?? "#0f172a";

  if (ok) return <Success ok={ok} />;
  if (refused) return <Refusal r={refused} onRetry={() => { setRefused(null); begin(); }} />;

  return (
    <div className="min-h-screen bg-slate-50">
      <div className="px-6 pb-16 pt-10 text-center text-white" style={{ background: color }}>
        {g.branding.logo_url && <img src={g.branding.logo_url} alt="" className="mx-auto mb-3 h-14" />}
        <h1 className="text-2xl font-bold">{g.branding.app_name ?? g.gym_name}</h1>
        <p className="mt-1 flex items-center justify-center gap-1 text-sm opacity-80"><MapPin className="h-4 w-4" />{g.branch_name} • {g.area}</p>
      </div>
      <div className="mx-auto -mt-10 max-w-sm px-4">
        <div className="rounded-2xl bg-white p-6 shadow-lg">
          {step === "login" ? (
            <>
              <h2 className="mb-1 text-lg font-semibold">Member check-in</h2>
              <p className="mb-4 text-sm text-slate-500">Log in with the mobile number you gave the gym.</p>
              <OtpLogin onDone={() => { setLoggedIn(true); setStep(g.location_check ? "explain" : "start"); if (!g.location_check) void send(); }} />
            </>
          ) : step === "explain" || step === "busy" ? (
            <div className="text-center">
              <span className="mx-auto grid h-14 w-14 place-items-center rounded-2xl bg-brand-50 text-brand-600"><LocateFixed className="h-7 w-7" /></span>
              <h2 className="mt-3 text-lg font-semibold">We check you are at the gym</h2>
              <p className="mt-1 text-sm text-slate-600">Your location is used only for this check-in. We don&apos;t keep it.</p>
              <Button className="mt-5 w-full py-4 text-base" loading={step === "busy"} onClick={send}>
                {step === "busy" ? "Checking…" : "Share location & check in"}
              </Button>
              {step === "explain" && <p className="mt-3 text-xs text-slate-400">Your phone will ask for permission. Tap Allow.</p>}
            </div>
          ) : (
            <>
              <Button className="w-full py-4 text-base" onClick={begin}>Member check-in</Button>
              {g.location_check && (
                <p className="mt-3 flex items-start gap-1.5 text-xs text-slate-500">
                  <ShieldCheck className="mt-0.5 h-3.5 w-3.5 shrink-0" />Check-in works only inside the gym. We use your location once to confirm that.
                </p>
              )}
            </>
          )}
        </div>
        {g.enquiry_enabled && (
          <p className="mt-6 text-center text-sm text-slate-600">Not a member yet? <Link className="font-medium text-brand-600" href={`/c/${code}/join`}>Enquire / book a free trial</Link></p>
        )}
        {loggedIn && step !== "login" && (
          <p className="mt-4 text-center text-xs text-slate-400">Not you? <button className="underline" onClick={() => { auth.clear(); setLoggedIn(false); }}>Log out</button></p>
        )}
        {!g.branding.white_label && <p className="mt-8 text-center text-xs text-slate-400">Powered by Gym-OS</p>}
      </div>
    </div>
  );
}

function Success({ ok }: { ok: Ok }) {
  const first = ok.member.name.split(" ")[0];
  const s = ok.subscription;
  return (
    <main className="flex min-h-screen flex-col items-center justify-center bg-emerald-600 px-6 text-center text-white">
      <CheckCircle2 className="h-28 w-28" strokeWidth={1.5} />
      <h1 className="mt-6 text-4xl font-bold">{ok.duplicate ? "Already checked in" : `Welcome, ${first}`}</h1>
      {ok.celebrate && (
        <p className="mt-5 animate-[pop_.5s_ease-out] rounded-full bg-white px-5 py-2 text-base font-bold text-emerald-700 shadow-lg">{ok.celebrate}</p>
      )}
      <p className="mt-3 text-lg text-emerald-50">{ok.duplicate ? `You checked in at ${ok.at_local}. No need to scan again.` : `Checked in at ${ok.at_local} • ${ok.branch.name}`}</p>
      {s && (
        <p className="mt-8 rounded-2xl bg-white/15 px-5 py-3 text-sm">
          {s.plan_name} valid till <b>{fmtDate(s.end_date)}</b>
          {s.days_left <= 7 && <span className="block font-semibold text-amber-100">Only {s.days_left} days left. Renew at the desk.</span>}
          {!!s.visits_allowed && <span className="block font-semibold">{s.visits_left} of {s.visits_allowed} visits left</span>}
          {s.amount_due > 0 && !ok.warning && <span className="block font-semibold text-amber-100">Pending dues: ₹{s.amount_due}</span>}
        </p>
      )}
      {ok.warning && <p className="mt-4 max-w-sm rounded-2xl bg-amber-400 px-5 py-3 text-sm font-semibold text-amber-950">{ok.warning}</p>}
      <Link href="/me" className="mt-8 text-sm font-semibold text-white underline underline-offset-4">View my membership</Link>
    </main>
  );
}

function Refusal({ r, onRetry }: { r: Refused; onRetry: () => void }) {
  const tip = NEXT_STEP[r.code];
  return (
    <main className="flex min-h-screen flex-col items-center justify-center bg-red-600 px-6 text-center text-white">
      <XCircle className="h-28 w-28" strokeWidth={1.5} />
      <h1 className="mt-6 text-3xl font-bold">Not checked in</h1>
      <p className="mt-3 max-w-sm text-lg font-medium">{r.message}</p>
      {tip && <p className="mt-3 max-w-sm text-sm text-red-50">{tip}</p>}
      <Button variant="secondary" className="mt-8 w-full max-w-xs py-4 text-base" onClick={onRetry}>Try again</Button>
      <p className="mt-4 text-sm text-red-100">Still stuck? The front desk can check you in.</p>
    </main>
  );
}

export default function Page() {
  return <Suspense fallback={<Spinner />}><CheckIn /></Suspense>;
}
