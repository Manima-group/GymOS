"use client";
import { AnimatePresence, motion } from "framer-motion";
import { ArrowRight, BadgeCheck, Eye, EyeOff, Loader2, Smartphone } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { AuthLayout } from "./auth-layout";
import { BrandedAuthLayout } from "./branded-auth";
import { GymMark } from "./id-card";
import { Button, ErrorBox, Field, Input, useSubmit } from "./ui";
import { ApiError, api, auth, normalizeGymCode } from "@/lib/api";
import { brandTheme, useBrandedDocument, type GymBrand } from "@/lib/brand";
import type { Me } from "@/lib/session";
import { applyTheme } from "@/lib/theme";

/**
 * Staff login. With a gym code (typed, from /g/CODE or ?gym=CODE) it shows that gym's name and logo. A white-label
 * gym gets its own full-screen login with its cover photo, colours and welcome line, and no Gym-OS branding.
 */
export function StaffLogin({ fixedCode }: { fixedCode?: string }) {
  const router = useRouter();
  const [gymCode, setGymCode] = useState(fixedCode ? normalizeGymCode(fixedCode) : "");
  const [gym, setGym] = useState<GymBrand | null>(null);
  const [lookup, setLookup] = useState<"idle" | "busy" | "missing">("idle");
  const [login, setLogin] = useState("");
  const [password, setPassword] = useState("");
  const [show, setShow] = useState(false);
  const [mfaToken, setMfaToken] = useState<string | null>(null);
  const [code, setCode] = useState("");
  const [pendingOrg, setPendingOrg] = useState<number | null>(null);
  const { busy, error, run } = useSubmit();

  const enter = async (tokens: { access_token: string; refresh_token: string }, orgId?: number | null) => {
    auth.set(tokens);
    auth.setGymCode(gymCode);
    if (orgId) { auth.setOrg(orgId); router.push("/app"); return; }  // logged in with a gym code
    const me = await api<Me>("/auth/me", { org: false });
    if (me.staff_of.length) { auth.setOrg(me.staff_of[0].org_id); router.push("/app"); }
    else if (me.is_platform_admin) router.push("/admin");
    else router.push("/me");
  };

  // ?gym=POWERFIT (from a printed link), else the code last used on this device
  useEffect(() => {
    if (fixedCode) return;
    const fromUrl = new URLSearchParams(window.location.search).get("gym");
    setGymCode(normalizeGymCode(fromUrl ?? auth.gymCode));
  }, [fixedCode]);

  // Show the gym's name and logo as soon as the code matches a gym. This only identifies the gym:
  // the server still checks that the account is on that gym's staff.
  useEffect(() => {
    setGym(null);
    if (gymCode.length < 4) { setLookup("idle"); return; }
    setLookup("busy");
    const t = setTimeout(() => {
      api<GymBrand>(`/public/gym/${gymCode}`, { org: false })
        .then((g) => { setGym(g); setLookup("idle"); })
        .catch((e) => setLookup(e instanceof ApiError && e.status === 404 ? "missing" : "idle"));
    }, fixedCode ? 0 : 300);
    return () => clearTimeout(t);
  }, [gymCode, fixedCode]);

  const branded = gym?.white_label ? gym : null;
  useEffect(() => { applyTheme(brandTheme(branded)); return () => applyTheme(null); }, [branded]);
  useBrandedDocument(branded, "Staff login");

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    run(async () => {
      auth.clear();
      const r = await api("/auth/login", { body: { login, password, gym_code: gymCode || undefined }, org: false });
      if (r.mfa_required) { setMfaToken(r.mfa_token); setPendingOrg(r.org_id ?? null); setPassword(""); return; }  // two-step login: ask for the app code
      await enter(r, r.org_id);
    });
  };

  const verify = (e: React.FormEvent) => {
    e.preventDefault();
    run(async () => { await enter(await api("/auth/2fa/verify", { body: { mfa_token: mfaToken, code }, org: false }), pendingOrg); });
  };

  const mfaForm = (
    <form onSubmit={verify} className="space-y-5">
      <Field label="Code"><Input value={code} onChange={(e) => setCode(e.target.value)} required autoFocus inputMode="numeric" autoComplete="one-time-code" maxLength={12} className="font-mono tracking-widest" placeholder="123456" /></Field>
      <ErrorBox error={error} />
      <Button className="w-full" size="lg" loading={busy}>Log in <ArrowRight className="h-4 w-4" /></Button>
      <button type="button" className="w-full text-sm font-semibold text-slate-500" onClick={() => { setMfaToken(null); setCode(""); }}>Back</button>
    </form>
  );

  const credentials = (
    <>
      <Field label="Email or mobile number"><Input value={login} onChange={(e) => setLogin(e.target.value)} required autoComplete="username" placeholder="you@gym.in or 98xxxxxxxx" /></Field>
      <Field label="Password">
        <div className="relative">
          <Input type={show ? "text" : "password"} value={password} onChange={(e) => setPassword(e.target.value)} required autoComplete="current-password" className="pr-11" />
          <button type="button" onClick={() => setShow(!show)} aria-label={show ? "Hide password" : "Show password"} className="absolute inset-y-0 right-3 text-slate-400 hover:text-slate-700">
            {show ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
          </button>
        </div>
      </Field>
      <div className="-mt-2 flex justify-end"><Link href="/forgot" className="text-sm font-semibold text-brand-600 hover:text-brand-700">Forgot password?</Link></div>
      <ErrorBox error={error} />
    </>
  );

  // ---- the gym's own login (white-label) ----
  if (branded) return (
    <BrandedAuthLayout brand={branded} eyebrow={mfaToken ? "Two-step login" : "Staff login"}
      footer={!mfaToken && (
        <div className={`grid gap-3 text-center text-sm ${fixedCode ? "" : "sm:grid-cols-2"}`}>
          <Link href={`/m/${branded.gym_code}`} className="flex items-center justify-center gap-2 rounded-2xl bg-white p-3.5 font-semibold text-slate-700 shadow-soft ring-1 ring-slate-200/70 transition hover:text-brand-700">
            <Smartphone className="h-4 w-4 text-brand-600" /><span>Member? <span className="text-brand-600">Open the member app</span></span>
          </Link>
          {!fixedCode && (
            <button type="button" onClick={() => { setGymCode(""); setGym(null); auth.setGymCode(""); }}
              className="rounded-2xl bg-white/70 p-3.5 font-semibold text-slate-500 ring-1 ring-slate-200/70 transition hover:text-slate-800">Not {branded.app_name}?</button>
          )}
        </div>
      )}>
      {mfaToken ? (
        <><p className="-mt-3 mb-5 text-[15px] text-slate-500">Open your authenticator app and type the 6-digit code. Lost your phone? Use one of your backup codes.</p>{mfaForm}</>
      ) : (
        <form onSubmit={submit} className="space-y-5">
          {credentials}
          <Button className="w-full" size="lg" loading={busy}>Log in <ArrowRight className="h-4 w-4" /></Button>
        </form>
      )}
    </BrandedAuthLayout>
  );

  if (mfaToken) return (
    <AuthLayout>
      <div className="rounded-[28px] bg-white p-7 shadow-lift ring-1 ring-slate-200/70 sm:p-9">
        <h1 className="text-2xl font-bold">Enter your code</h1>
        <p className="mb-7 mt-1 text-[15px] text-slate-500">Open your authenticator app and type the 6-digit code for Gym-OS. Lost your phone? Use one of your backup codes.</p>
        {mfaForm}
      </div>
    </AuthLayout>
  );

  return (
    <AuthLayout>
      <div className="rounded-[28px] bg-white p-7 shadow-lift ring-1 ring-slate-200/70 sm:p-9">
        <AnimatePresence mode="wait" initial={false}>
          {gym ? (
            <motion.div key={gym.gym_code} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -6 }} transition={{ duration: 0.2 }}
              className="flex items-center gap-3.5">
              <GymMark name={gym.name} logoUrl={gym.logo_url} color={gym.primary_color} className="h-12 w-12 text-lg" />
              <div className="min-w-0">
                <div className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-[0.12em] text-brand-600"><BadgeCheck className="h-3.5 w-3.5" />Staff login</div>
                <h1 className="truncate text-2xl font-bold">{gym.name}</h1>
              </div>
            </motion.div>
          ) : (
            <motion.div key="generic" initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -6 }} transition={{ duration: 0.2 }}>
              <h1 className="text-2xl font-bold">Welcome back</h1>
              <p className="mt-1 text-[15px] text-slate-500">Log in to manage your gym.</p>
            </motion.div>
          )}
        </AnimatePresence>
        <form onSubmit={submit} className="mt-7 space-y-5">
          <Field label="Gym code" hint={lookup === "missing" ? undefined : "On your staff ID card. Owners find it in Settings. Manima team: leave empty."}>
            <div className="relative">
              <Input value={gymCode} onChange={(e) => setGymCode(normalizeGymCode(e.target.value))} placeholder="e.g. POWERFIT"
                autoComplete="organization" spellCheck={false} aria-invalid={lookup === "missing"}
                className="pr-10 font-mono uppercase tracking-[0.14em]" />
              <span className="absolute inset-y-0 right-3 grid place-items-center">
                {lookup === "busy" ? <Loader2 className="h-4 w-4 animate-spin text-slate-400" />
                  : gym ? <BadgeCheck className="h-4 w-4 text-emerald-500" aria-label="Gym found" /> : null}
              </span>
            </div>
            {lookup === "missing" && <span className="block text-xs font-medium text-red-600">No gym with this code. Check your staff card or ask your gym owner.</span>}
          </Field>
          {credentials}
          <Button className="w-full" size="lg" loading={busy}>{gym ? `Log in to ${gym.gym_code}` : "Log in"} <ArrowRight className="h-4 w-4" /></Button>
        </form>
      </div>
      <div className="mt-6 grid gap-3 text-center text-sm sm:grid-cols-2">
        <Link href="/signup" className="rounded-2xl bg-white/80 p-3.5 font-semibold text-slate-700 shadow-soft ring-1 ring-slate-200/70 transition hover:text-brand-700">New gym? <span className="text-brand-600">Start free trial</span></Link>
        <Link href={gym ? `/m/${gym.gym_code}` : "/me"} className="rounded-2xl bg-white/80 p-3.5 font-semibold text-slate-700 shadow-soft ring-1 ring-slate-200/70 transition hover:text-brand-700">Gym member? <span className="text-brand-600">Log in with OTP</span></Link>
      </div>
    </AuthLayout>
  );
}
