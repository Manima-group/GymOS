"use client";
import { ArrowRight, Eye, EyeOff } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { AuthLayout } from "@/components/auth-layout";
import { Button, ErrorBox, Field, Input, useSubmit } from "@/components/ui";
import { api, auth } from "@/lib/api";
import type { Me } from "@/lib/session";

export default function Login() {
  const router = useRouter();
  const [login, setLogin] = useState("");
  const [password, setPassword] = useState("");
  const [show, setShow] = useState(false);
  const [mfaToken, setMfaToken] = useState<string | null>(null);
  const [code, setCode] = useState("");
  const { busy, error, run } = useSubmit();

  const enter = async (tokens: { access_token: string; refresh_token: string }) => {
    auth.set(tokens);
    const me = await api<Me>("/auth/me", { org: false });
    if (me.staff_of.length) { auth.setOrg(me.staff_of[0].org_id); router.push("/app"); }
    else if (me.is_platform_admin) router.push("/admin");
    else router.push("/me");
  };

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    run(async () => {
      auth.clear();
      const r = await api("/auth/login", { body: { login, password }, org: false });
      if (r.mfa_required) { setMfaToken(r.mfa_token); setPassword(""); return; }  // two-step login: ask for the app code
      await enter(r);
    });
  };

  const verify = (e: React.FormEvent) => {
    e.preventDefault();
    run(async () => { await enter(await api("/auth/2fa/verify", { body: { mfa_token: mfaToken, code }, org: false })); });
  };

  if (mfaToken) return (
    <AuthLayout>
      <div className="rounded-[28px] bg-white p-7 shadow-lift ring-1 ring-slate-200/70 sm:p-9">
        <h1 className="text-2xl font-bold">Enter your code</h1>
        <p className="mt-1 text-[15px] text-slate-500">Open your authenticator app and type the 6-digit code for Gym-OS. Lost your phone? Use one of your backup codes.</p>
        <form onSubmit={verify} className="mt-7 space-y-5">
          <Field label="Code"><Input value={code} onChange={(e) => setCode(e.target.value)} required autoFocus inputMode="numeric" autoComplete="one-time-code" maxLength={12} className="font-mono tracking-widest" placeholder="123456" /></Field>
          <ErrorBox error={error} />
          <Button className="w-full" size="lg" loading={busy}>Log in <ArrowRight className="h-4 w-4" /></Button>
          <button type="button" className="w-full text-sm font-semibold text-slate-500" onClick={() => { setMfaToken(null); setCode(""); }}>Back</button>
        </form>
      </div>
    </AuthLayout>
  );

  return (
    <AuthLayout>
      <div className="rounded-[28px] bg-white p-7 shadow-lift ring-1 ring-slate-200/70 sm:p-9">
        <h1 className="text-2xl font-bold">Welcome back</h1>
        <p className="mt-1 text-[15px] text-slate-500">Log in to manage your gym.</p>
        <form onSubmit={submit} className="mt-7 space-y-5">
          <Field label="Email or mobile number"><Input value={login} onChange={(e) => setLogin(e.target.value)} required autoComplete="username" autoFocus placeholder="you@gym.in or 98xxxxxxxx" /></Field>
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
          <Button className="w-full" size="lg" loading={busy}>Log in <ArrowRight className="h-4 w-4" /></Button>
        </form>
      </div>
      <div className="mt-6 grid gap-3 text-center text-sm sm:grid-cols-2">
        <Link href="/signup" className="rounded-2xl bg-white/80 p-3.5 font-semibold text-slate-700 shadow-soft ring-1 ring-slate-200/70 transition hover:text-brand-700">New gym? <span className="text-brand-600">Start free trial</span></Link>
        <Link href="/me" className="rounded-2xl bg-white/80 p-3.5 font-semibold text-slate-700 shadow-soft ring-1 ring-slate-200/70 transition hover:text-brand-700">Gym member? <span className="text-brand-600">Log in with OTP</span></Link>
      </div>
    </AuthLayout>
  );
}
