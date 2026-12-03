"use client";
import { AnimatePresence, motion } from "framer-motion";
import { ArrowLeft, ArrowRight, Building, Building2, Check, Crown, Sparkles, Zap } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { AuthLayout } from "@/components/auth-layout";
import { AffixInput, Button, ChoiceCards, ErrorBox, Field, Input, cx, useSubmit } from "@/components/ui";
import { api, auth, normalizeGymCode } from "@/lib/api";

const STEPS = ["Your gym", "Location", "Your account"];
const PLANS = [
  { value: "basic", label: "Basic", description: "₹999/mo • 1 branch", icon: Zap },
  { value: "plus", label: "Plus", description: "₹2,499/mo • up to 3 branches", icon: Sparkles },
  { value: "premium", label: "Premium", description: "₹4,999/mo • unlimited", icon: Crown },
];

export default function Signup() {
  const router = useRouter();
  const [step, setStep] = useState(0);
  const [dir, setDir] = useState(1);
  const [f, setF] = useState({ gym_name: "", owner_name: "", email: "", phone: "", password: "", area: "", address: "",
    org_type: "single", plan_code: "basic", gym_code: "" });
  // gym code: suggested from the name until the owner types their own
  const [codeTouched, setCodeTouched] = useState(false);
  const [codeCheck, setCodeCheck] = useState<{ available: boolean; message: string | null } | null>(null);
  useEffect(() => {
    if (f.gym_name.trim().length < 2) return;
    const t = setTimeout(() => {
      api("/public/gym-code/suggest", { org: false, params: { name: f.gym_name, code: codeTouched ? f.gym_code : undefined } })
        .then((c: { code: string; available: boolean; message: string | null }) => {
          if (!codeTouched) setF((s) => ({ ...s, gym_code: c.code }));
          setCodeCheck(c);
        }).catch(() => setCodeCheck(null));
    }, 400);
    return () => clearTimeout(t);
  }, [f.gym_name, f.gym_code, codeTouched]);
  const { busy, error, run } = useSubmit();
  useEffect(() => {
    const p = new URLSearchParams(window.location.search).get("plan");
    if (p) setF((s) => ({ ...s, plan_code: p }));
  }, []);
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement>) => setF({ ...f, [k]: e.target.value });
  const go = (n: number) => { setDir(n > step ? 1 : -1); setStep(n); };

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    if (step === 0 && codeCheck && !codeCheck.available) return;
    if (step < STEPS.length - 1) { go(step + 1); return; }
    run(async () => {
      const r = await api("/public/signup", { body: f, org: false });
      auth.set(await api("/auth/login", { body: { login: f.email, password: f.password }, org: false }));
      auth.setOrg(r.org_id);
      auth.setGymCode(r.gym_code);
      router.push("/app/setup");
    });
  };

  return (
    <AuthLayout>
      <div className="rounded-[28px] bg-white p-7 shadow-lift ring-1 ring-slate-200/70 sm:p-9">
        <div className="mb-7 flex items-center gap-2">
          {STEPS.map((s, i) => (
            <div key={s} className="flex flex-1 flex-col gap-2">
              <div className="h-1.5 overflow-hidden rounded-full bg-slate-100">
                <motion.div className="h-full rounded-full bg-brand-500" initial={false} animate={{ width: i <= step ? "100%" : "0%" }} transition={{ duration: 0.4 }} />
              </div>
              <span className={cx("text-xs font-semibold", i <= step ? "text-slate-800" : "text-slate-400")}>{s}</span>
            </div>
          ))}
        </div>
        <form onSubmit={submit}>
          <AnimatePresence mode="wait" custom={dir} initial={false}>
            <motion.div key={step} custom={dir} initial={{ opacity: 0, x: dir * 30 }} animate={{ opacity: 1, x: 0 }} exit={{ opacity: 0, x: dir * -30 }}
              transition={{ duration: 0.25, ease: [0.22, 1, 0.36, 1] }} className="space-y-5">
              {step === 0 && (
                <>
                  <div>
                    <h1 className="text-2xl font-bold">Start your free trial</h1>
                    <p className="mt-1 text-[15px] text-slate-500">14 days free. No card needed.</p>
                  </div>
                  <Field label="What's your gym called?"><Input value={f.gym_name} onChange={set("gym_name")} required minLength={2} autoFocus placeholder="PowerFit Gym" /></Field>
                  <Field label="Gym code" hint={codeCheck && !codeCheck.available ? undefined : "Your staff type this to log in. It also starts member IDs, like " + (f.gym_code || "POWERFIT") + "-M00001."}>
                    <Input value={f.gym_code} onChange={(e) => { setCodeTouched(true); setF({ ...f, gym_code: normalizeGymCode(e.target.value) }); }}
                      minLength={4} maxLength={12} placeholder="POWERFIT" spellCheck={false} aria-invalid={codeCheck ? !codeCheck.available : undefined}
                      className="font-mono uppercase tracking-[0.14em]" />
                    {codeCheck && !codeCheck.available && <span className="block text-xs font-medium text-red-600">{codeCheck.message}</span>}
                  </Field>
                  <div className="space-y-2">
                    <span className="text-sm font-semibold text-slate-700">How many locations?</span>
                    <ChoiceCards value={f.org_type} onChange={(v) => setF({ ...f, org_type: v, plan_code: v === "multi" && f.plan_code === "basic" ? "plus" : f.plan_code })}
                      options={[{ value: "single", label: "One gym", icon: Building }, { value: "multi", label: "Many branches", icon: Building2 }]} />
                  </div>
                  <div className="space-y-2">
                    <span className="text-sm font-semibold text-slate-700">Pick a plan <span className="font-normal text-slate-400">(free during trial, change any time)</span></span>
                    <ChoiceCards columns={3} value={f.plan_code} onChange={(v) => setF({ ...f, plan_code: v })}
                      options={PLANS.map((p) => ({ ...p, disabled: f.org_type === "multi" && p.value === "basic" }))} />
                  </div>
                </>
              )}
              {step === 1 && (
                <>
                  <div>
                    <h1 className="text-2xl font-bold">Where is {f.gym_name || "your gym"}?</h1>
                    <p className="mt-1 text-[15px] text-slate-500">{f.org_type === "multi" ? "Start with your first branch. You can add more later." : "This goes on your QR poster and receipts."}</p>
                  </div>
                  <Field label="Area" hint="Shown big on your QR poster"><Input value={f.area} onChange={set("area")} required minLength={2} autoFocus placeholder="Kukatpally" /></Field>
                  <Field label="Full address" optional><Input value={f.address} onChange={set("address")} placeholder="2nd floor, KPHB Main Road, Hyderabad 500072" /></Field>
                </>
              )}
              {step === 2 && (
                <>
                  <div>
                    <h1 className="text-2xl font-bold">Create your owner login</h1>
                    <p className="mt-1 text-[15px] text-slate-500">You&apos;ll use this to log in every day.</p>
                  </div>
                  <Field label="Your name"><Input value={f.owner_name} onChange={set("owner_name")} required minLength={2} autoFocus /></Field>
                  <div className="grid gap-5 sm:grid-cols-2">
                    <Field label="Mobile number"><AffixInput prefix="+91" value={f.phone} onChange={set("phone")} required inputMode="tel" placeholder="98xxxxxxxx" /></Field>
                    <Field label="Email"><Input type="email" value={f.email} onChange={set("email")} required /></Field>
                  </div>
                  <Field label="Password" hint="At least 8 characters"><Input type="password" value={f.password} onChange={set("password")} required minLength={8} autoComplete="new-password" /></Field>
                  <ErrorBox error={error} />
                </>
              )}
            </motion.div>
          </AnimatePresence>
          <div className="mt-7 flex items-center gap-3">
            {step > 0 && <Button type="button" variant="ghost" onClick={() => go(step - 1)}><ArrowLeft className="h-4 w-4" />Back</Button>}
            <Button className="flex-1" size="lg" loading={busy}>
              {step < STEPS.length - 1 ? <>Continue <ArrowRight className="h-4 w-4" /></> : <><Check className="h-4 w-4" />Create my gym</>}
            </Button>
          </div>
        </form>
      </div>
      <p className="mt-6 text-center text-sm text-slate-500">Already registered? <Link className="font-semibold text-brand-600" href="/login">Log in</Link></p>
    </AuthLayout>
  );
}
