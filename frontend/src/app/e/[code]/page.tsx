"use client";
import { AnimatePresence, motion } from "framer-motion";
import { CheckCircle2, Clock, Dumbbell, MapPin, Sparkles } from "lucide-react";
import { useParams, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { Button, ErrorBox, Field, Input, Select, Spinner, cx, useLoad, useSubmit } from "@/components/ui";
import { api } from "@/lib/api";

type Info = { gym_name: string; gym_code: string; logo_url: string | null; white_label?: boolean; branches: { code: string; name: string; area: string }[];
  invited_by?: string | null; friend_offer?: string | null };
const GOALS = ["Weight loss", "Muscle gain", "Get fit", "Personal training", "Zumba / classes", "Other"];
const TIMES = ["Morning", "Afternoon", "Evening"];

/** Public enquiry form a gym links from its website, Instagram bio or Google profile (feature leads_pro). */
function EnquiryForm() {
  const { code } = useParams<{ code: string }>();
  const params = useSearchParams();
  const src = params.get("src");
  const ref = params.get("ref");
  const info = useLoad<Info>(() => api(`/public/enquiry/${code}${ref ? `?ref=${encodeURIComponent(ref)}` : ""}`, { org: false }), [code, ref]);
  const [f, setF] = useState({ full_name: "", phone: "", branch_code: "", preferred_time: "", company: "" });
  const [goals, setGoals] = useState<string[]>([]);
  const [done, setDone] = useState<string | null>(null);
  const { busy, error, run } = useSubmit();

  if (info.loading) return <div className="grid min-h-screen place-items-center"><Spinner /></div>;
  if (!info.data) return <p className="grid min-h-screen place-items-center p-10 text-center text-slate-500">This enquiry form isn&apos;t available. Please call or visit the gym.</p>;
  const g = info.data;
  const source = ["instagram", "ads", "referral"].includes(src ?? "") ? src : "website";

  return (
    <div className="min-h-screen bg-gradient-to-b from-brand-50 via-white to-white">
      <div className="mx-auto max-w-md px-5 pb-12 pt-10">
        <motion.div initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.5, ease: [0.22, 1, 0.36, 1] }} className="text-center">
          {g.logo_url ? <img src={g.logo_url} alt="" className="mx-auto h-14 w-14 rounded-2xl object-cover shadow-soft" />
            : <span className="mx-auto grid h-14 w-14 place-items-center rounded-2xl bg-gradient-to-br from-brand-400 to-brand-600 text-white shadow-glow"><Dumbbell className="h-7 w-7" /></span>}
          <h1 className="mt-4 text-[28px] font-bold leading-tight tracking-tight text-slate-900">{g.gym_name}</h1>
          {g.invited_by ? (
            <div className="mx-auto mt-3 inline-flex items-center gap-2 rounded-full bg-white px-4 py-2 text-sm font-semibold text-slate-700 shadow-soft ring-1 ring-brand-100">
              <Sparkles className="h-4 w-4 text-brand-500" />{g.invited_by} invited you{g.friend_offer ? <span className="text-brand-700">· {g.friend_offer}</span> : null}
            </div>
          ) : null}
          <p className="mt-2 text-[15px] text-slate-500">Leave your number and we&apos;ll call you to book a <b className="text-slate-700">free trial</b>.</p>
        </motion.div>

        <AnimatePresence mode="wait">
          {done ? (
            <motion.div key="done" initial={{ opacity: 0, scale: 0.96 }} animate={{ opacity: 1, scale: 1 }} className="mt-8 rounded-3xl bg-white p-8 text-center shadow-soft ring-1 ring-slate-200/70">
              <motion.span initial={{ scale: 0 }} animate={{ scale: 1 }} transition={{ type: "spring", stiffness: 400, damping: 18, delay: 0.1 }} className="mx-auto grid h-16 w-16 place-items-center rounded-full bg-emerald-50 text-emerald-600">
                <CheckCircle2 className="h-9 w-9" /></motion.span>
              <h2 className="mt-4 text-xl font-bold text-slate-900">You&apos;re on the list</h2>
              <p className="mt-1 text-slate-600">{done}</p>
            </motion.div>
          ) : (
            <motion.form key="form" initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.1 }}
              className="mt-8 space-y-4 rounded-3xl bg-white p-6 shadow-soft ring-1 ring-slate-200/70"
              onSubmit={(e) => { e.preventDefault(); run(async () => {
                const r = await api(`/public/enquiry/${code}`, { org: false, body: { ...f, branch_code: f.branch_code || undefined, interest: goals.join(", "), source, ref: ref || undefined } });
                setDone(r.message);
              }); }}>
              <Field label="Your name"><Input autoComplete="name" value={f.full_name} onChange={(e) => setF({ ...f, full_name: e.target.value })} required minLength={2} /></Field>
              <Field label="Mobile number"><Input type="tel" inputMode="tel" autoComplete="tel" placeholder="10-digit mobile" value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} required /></Field>
              <div>
                <div className="mb-2 flex items-center gap-1.5 text-sm font-medium text-slate-700"><Sparkles className="h-4 w-4 text-brand-500" />Your goal</div>
                <div className="flex flex-wrap gap-2">
                  {GOALS.map((x) => (
                    <button key={x} type="button" aria-pressed={goals.includes(x)} onClick={() => setGoals((s) => s.includes(x) ? s.filter((y) => y !== x) : [...s, x])}
                      className={cx("rounded-full px-3 py-1.5 text-sm font-medium ring-1 transition active:scale-95", goals.includes(x) ? "bg-brand-600 text-white ring-brand-600" : "bg-white text-slate-600 ring-slate-200 hover:ring-brand-300")}>{x}</button>
                  ))}
                </div>
              </div>
              <div>
                <div className="mb-2 flex items-center gap-1.5 text-sm font-medium text-slate-700"><Clock className="h-4 w-4 text-brand-500" />Best time to call</div>
                <div className="grid grid-cols-3 gap-2">
                  {TIMES.map((t) => (
                    <button key={t} type="button" aria-pressed={f.preferred_time === t} onClick={() => setF({ ...f, preferred_time: f.preferred_time === t ? "" : t })}
                      className={cx("rounded-xl py-2 text-sm font-medium ring-1 transition", f.preferred_time === t ? "bg-ink text-white ring-ink" : "bg-white text-slate-600 ring-slate-200")}>{t}</button>
                  ))}
                </div>
              </div>
              {g.branches.length > 1 && (
                <Field label="Nearest branch"><Select value={f.branch_code} onChange={(e) => setF({ ...f, branch_code: e.target.value })}>
                  <option value="">Any branch</option>{g.branches.map((b) => <option key={b.code} value={b.code}>{b.name}{b.area ? `, ${b.area}` : ""}</option>)}</Select></Field>
              )}
              {g.branches.length === 1 && g.branches[0].area && <p className="flex items-center gap-1.5 text-xs text-slate-500"><MapPin className="h-3.5 w-3.5" />{g.branches[0].name}, {g.branches[0].area}</p>}
              {/* hidden from people; bots fill it and are ignored */}
              <input type="text" name="company" tabIndex={-1} autoComplete="off" aria-hidden className="absolute -left-[9999px] h-0 w-0 opacity-0"
                value={f.company} onChange={(e) => setF({ ...f, company: e.target.value })} />
              <ErrorBox error={error} />
              <Button size="lg" className="w-full" loading={busy}>Book my free trial</Button>
              <p className="text-center text-xs text-slate-400">We only use your number to contact you about {g.gym_name}.</p>
            </motion.form>
          )}
        </AnimatePresence>
        {!g.white_label && <p className="mt-8 text-center text-xs text-slate-400">Powered by Gymozo</p>}
      </div>
    </div>
  );
}

export default function Page() {
  return <Suspense fallback={null}><EnquiryForm /></Suspense>;
}
