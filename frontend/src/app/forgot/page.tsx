"use client";
import { AnimatePresence, motion } from "framer-motion";
import { ArrowLeft, ArrowRight, KeyRound, MailCheck } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { AuthLayout } from "@/components/auth-layout";
import { toast } from "@/components/toast";
import { Button, ErrorBox, Field, Input, useSubmit } from "@/components/ui";
import { api, auth } from "@/lib/api";
import type { Me } from "@/lib/session";

export default function ForgotPassword() {
  const router = useRouter();
  const [login, setLogin] = useState("");
  const [sent, setSent] = useState<{ channel?: string; dev_code?: string } | null>(null);
  const [code, setCode] = useState("");
  const [pw, setPw] = useState("");
  const { busy, error, run } = useSubmit();

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    run(async () => {
      if (!sent) { setSent(await api("/auth/password/forgot", { body: { login }, org: false })); return; }
      auth.clear();
      const r = await api("/auth/password/reset", { body: { login, code, new_password: pw }, org: false });
      if (r.mfa_required) {  // two-step login stays on: log in with the new password + app code
        toast.success("Password changed", "Now log in with your new password and your authenticator code.");
        router.push("/login"); return;
      }
      auth.set(r);
      toast.success("Password changed", "You're logged in.");
      const me = await api<Me>("/auth/me", { org: false });
      if (me.staff_of.length) { auth.setOrg(me.staff_of[0].org_id); router.push("/app"); }
      else router.push(me.is_platform_admin ? "/admin" : "/me");
    });
  };

  return (
    <AuthLayout>
      <div className="rounded-[28px] bg-white p-7 shadow-lift ring-1 ring-slate-200/70 sm:p-9">
        <span className="grid h-12 w-12 place-items-center rounded-2xl bg-brand-50 text-brand-600">{sent ? <MailCheck className="h-6 w-6" /> : <KeyRound className="h-6 w-6" />}</span>
        <h1 className="mt-5 text-2xl font-bold">{sent ? "Check your messages" : "Forgot your password?"}</h1>
        <p className="mt-1 text-[15px] text-slate-500">
          {sent ? `We sent a 6-digit code to your ${sent.channel === "phone" ? "mobile" : "email"}. Enter it below with a new password.`
            : "Enter your email or mobile number. We'll send you a code to set a new password."}
        </p>
        <form onSubmit={submit} className="mt-7 space-y-5">
          <Field label="Email or mobile number"><Input value={login} onChange={(e) => setLogin(e.target.value)} required disabled={!!sent} autoFocus /></Field>
          <AnimatePresence>
            {sent && (
              <motion.div initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: "auto" }} className="space-y-5 overflow-hidden">
                <Field label="6-digit code" hint={sent.dev_code ? `Dev mode code: ${sent.dev_code}` : "Didn't get it? Wait a minute, then try again."}>
                  <Input inputMode="numeric" maxLength={6} value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} required autoFocus className="text-center font-mono text-2xl tracking-[0.5em]" />
                </Field>
                <Field label="New password" hint="At least 8 characters"><Input type="password" minLength={8} value={pw} onChange={(e) => setPw(e.target.value)} required autoComplete="new-password" /></Field>
              </motion.div>
            )}
          </AnimatePresence>
          <ErrorBox error={error} />
          <Button className="w-full" size="lg" loading={busy}>{sent ? "Set new password" : <>Send code <ArrowRight className="h-4 w-4" /></>}</Button>
          {sent && <button type="button" onClick={() => { setSent(null); setCode(""); }} className="w-full text-sm font-semibold text-slate-500">Use a different email or number</button>}
        </form>
      </div>
      <p className="mt-6 text-center text-sm"><Link href="/login" className="inline-flex items-center gap-1 font-semibold text-slate-600 hover:text-brand-700"><ArrowLeft className="h-4 w-4" />Back to login</Link></p>
    </AuthLayout>
  );
}
