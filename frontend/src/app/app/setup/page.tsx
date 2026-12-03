"use client";
import { AnimatePresence, motion } from "framer-motion";
import {
  ArrowRight, Building2, Check, CheckCircle2, ChevronRight, Download, IndianRupee, ListChecks, PartyPopper, Printer, QrCode,
  Receipt, Rocket, Store, Trash2, UserPlus, Users, UsersRound,
} from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState, type ComponentType } from "react";
import { FadeIn, ProgressRing } from "@/components/motion";
import { toast } from "@/components/toast";
import {
  AffixInput, Badge, Button, ErrorBox, Field, Input, LinkButton, Select, Spinner, Toggle, cx, useLoad, useSubmit,
} from "@/components/ui";
import { api, inr, openAuthed } from "@/lib/api";
import { ROLE_LABEL, useSession } from "@/lib/session";
import { useSetup, type Setup, type SetupStep } from "@/lib/setup";

const ICONS: Record<string, ComponentType<{ className?: string }>> = {
  profile: Store, branch: Building2, plans: ListChecks, receipts: Receipt, staff: UsersRound, qr_poster: QrCode,
};

export default function SetupWizard() {
  const { org, reload: reloadSession } = useSession();
  const { setup, setSetup, reload } = useSetup();
  const router = useRouter();
  const [active, setActive] = useState<string | null>(null);

  // Open the step from ?step=… or the first unfinished one.
  useEffect(() => {
    if (!setup || active) return;
    const q = new URLSearchParams(window.location.search).get("step");
    setActive(q && setup.steps.some((s) => s.key === q) ? q : setup.steps.find((s) => !s.done)?.key ?? "launch");
  }, [setup, active]);

  if (org && org.role !== "owner") {
    return <FadeIn className="mx-auto max-w-lg py-16 text-center text-slate-500">Only the gym owner can complete setup.</FadeIn>;
  }
  if (!setup || !active) return <Spinner />;
  if (setup.live) return <LiveDone />;

  /** Called by a step once it has saved. Moves on to the next unfinished step. */
  const advance = async (fromKey: string, next?: Setup | null) => {
    const s = next ?? (await reload());
    if (!s) return;
    if (next) setSetup(next);
    const step = s.steps.find((x) => x.key === fromKey);
    if (step?.done) toast.success(`${step.title} saved`);
    const order = s.steps.map((x) => x.key);
    const after = order.slice(order.indexOf(fromKey) + 1).concat(order.slice(0, order.indexOf(fromKey)));
    setActive(after.find((k) => !s.steps.find((x) => x.key === k)?.done) ?? "launch");
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  const pct = setup.done / setup.total;
  const step = setup.steps.find((s) => s.key === active);

  return (
    <div className="space-y-8">
      <FadeIn className="relative overflow-hidden rounded-[28px] bg-ink p-6 text-white shadow-lift sm:p-8">
        <div className="pointer-events-none absolute -right-20 -top-24 h-72 w-72 rounded-full bg-brand-500/30 blur-3xl" />
        <div className="pointer-events-none absolute -bottom-32 left-10 h-64 w-64 rounded-full bg-fuchsia-500/10 blur-3xl" />
        <div className="relative flex flex-wrap items-center gap-6">
          <ProgressRing value={pct} size={88} stroke={8} className="text-brand-400">
            <span className="font-display text-xl font-bold">{Math.round(pct * 100)}%</span>
          </ProgressRing>
          <div className="min-w-0 flex-1">
            <div className="text-sm font-semibold text-brand-300">Setup guide</div>
            <h1 className="mt-1 text-2xl font-bold sm:text-3xl">Let&apos;s get {org?.name} ready</h1>
            <p className="mt-1.5 max-w-xl text-sm text-slate-300">
              Finish these {setup.required_total} steps, then press <b className="text-white">Start your gym</b>.
              Until then, members, payments and check-ins stay locked so nothing is half set up.
            </p>
          </div>
        </div>
      </FadeIn>

      <div className="grid gap-6 lg:grid-cols-[300px_1fr]">
        <ol className="space-y-2">
          {setup.steps.map((s, i) => <StepPill key={s.key} s={s} n={i + 1} active={active === s.key} onClick={() => setActive(s.key)} />)}
          <li>
            <button onClick={() => setActive("launch")}
              className={cx("flex w-full items-center gap-3 rounded-2xl p-3 text-left transition",
                active === "launch" ? "bg-white shadow-soft ring-2 ring-brand-500" : "hover:bg-white/70")}>
              <span className={cx("grid h-9 w-9 place-items-center rounded-xl", setup.can_go_live ? "bg-gradient-to-br from-brand-400 to-brand-600 text-white shadow-glow" : "bg-slate-200 text-slate-500")}>
                <Rocket className="h-4 w-4" />
              </span>
              <span className="text-sm font-semibold text-slate-800">Start your gym</span>
            </button>
          </li>
        </ol>

        <div className="min-w-0">
          <AnimatePresence mode="wait">
            <motion.div key={active} initial={{ opacity: 0, x: 24 }} animate={{ opacity: 1, x: 0 }} exit={{ opacity: 0, x: -24 }}
              transition={{ duration: 0.28, ease: [0.22, 1, 0.36, 1] }}
              className="rounded-3xl bg-white p-6 shadow-soft ring-1 ring-slate-200/70 sm:p-8">
              {active === "launch" ? (
                <Launch setup={setup} onLive={async (s) => { setSetup(s); await reloadSession(); }} goTo={setActive} />
              ) : step && (
                <>
                  <StepHeader step={step} />
                  {active === "profile" && <ProfileStep onDone={(s) => advance("profile", s)} />}
                  {active === "branch" && <BranchStep onDone={() => advance("branch")} />}
                  {active === "plans" && <PlansStep onDone={() => advance("plans")} onChange={reload} />}
                  {active === "receipts" && <ReceiptsStep onDone={(s) => advance("receipts", s)} />}
                  {active === "staff" && <StaffStep onDone={(s) => advance("staff", s)} />}
                  {active === "qr_poster" && <QrStep onDone={(s) => advance("qr_poster", s)} onDownloaded={reload} done={step.done} />}
                </>
              )}
            </motion.div>
          </AnimatePresence>
          {active !== "launch" && (
            <p className="mt-4 text-center text-xs text-slate-400">
              You can change any of this later from <button className="font-semibold underline" onClick={() => router.push("/app/settings")}>Settings</button>.
            </p>
          )}
        </div>
      </div>
    </div>
  );
}

function StepPill({ s, n, active, onClick }: { s: SetupStep; n: number; active: boolean; onClick: () => void }) {
  const I = ICONS[s.key] ?? ListChecks;
  return (
    <li>
      <button onClick={onClick}
        className={cx("group flex w-full items-center gap-3 rounded-2xl p-3 text-left transition",
          active ? "bg-white shadow-soft ring-2 ring-brand-500" : "hover:bg-white/70")}>
        <span className={cx("relative grid h-9 w-9 shrink-0 place-items-center rounded-xl transition-colors",
          s.done ? "bg-emerald-500 text-white" : active ? "bg-brand-50 text-brand-600" : "bg-slate-100 text-slate-500")}>
          <AnimatePresence mode="wait" initial={false}>
            {s.done ? (
              <motion.span key="d" initial={{ scale: 0, rotate: -90 }} animate={{ scale: 1, rotate: 0 }} transition={{ type: "spring", stiffness: 500, damping: 22 }}>
                <Check className="h-4 w-4" strokeWidth={3} />
              </motion.span>
            ) : <motion.span key="i" initial={{ scale: 0.6, opacity: 0 }} animate={{ scale: 1, opacity: 1 }}><I className="h-4 w-4" /></motion.span>}
          </AnimatePresence>
        </span>
        <span className="min-w-0 flex-1">
          <span className="block text-[11px] font-semibold uppercase tracking-wider text-slate-400">Step {n}{!s.required && " · optional"}</span>
          <span className={cx("block truncate text-sm font-semibold", s.done ? "text-slate-500" : "text-slate-800")}>{s.title}</span>
        </span>
        <ChevronRight className={cx("h-4 w-4 text-slate-300 transition", active && "translate-x-0.5 text-brand-500")} />
      </button>
    </li>
  );
}

function StepHeader({ step }: { step: SetupStep }) {
  const I = ICONS[step.key] ?? ListChecks;
  return (
    <div className="mb-7 flex items-start gap-4">
      <span className="grid h-12 w-12 shrink-0 place-items-center rounded-2xl bg-brand-50 text-brand-600"><I className="h-6 w-6" /></span>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="text-xl font-bold">{step.title}</h2>
          {step.done ? <Badge tone="green" dot>Done</Badge> : !step.required && <Badge>Optional</Badge>}
        </div>
        <p className="mt-1 text-[15px] text-slate-500">{step.description}</p>
      </div>
    </div>
  );
}

const complete = (key: string) => api<Setup>(`/setup/steps/${key}/complete`, { method: "POST" });

/* ---------- Step 1: gym details ---------- */
function ProfileStep({ onDone }: { onDone: (s: Setup) => void }) {
  const cur = useLoad(() => api("/settings"));
  const [f, setF] = useState({ name: "", phone: "", email: "" });
  const { busy, error, run } = useSubmit();
  useEffect(() => { if (cur.data) setF({ name: cur.data.name ?? "", phone: cur.data.phone ?? "", email: cur.data.email ?? "" }); }, [cur.data]);
  if (cur.loading) return <Spinner />;
  return (
    <form className="space-y-5" onSubmit={(e) => { e.preventDefault(); run(async () => {
      await api("/settings", { method: "PATCH", body: f });
      onDone(await complete("profile"));
    }); }}>
      <Field label="Gym name" hint="Exactly as you want members to see it"><Input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} required minLength={2} /></Field>
      <div className="grid gap-5 sm:grid-cols-2">
        <Field label="Gym phone number" hint="Printed on receipts"><AffixInput prefix="+91" inputMode="tel" value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} required /></Field>
        <Field label="Gym email"><Input type="email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} required /></Field>
      </div>
      <ErrorBox error={error} />
      <SaveRow busy={busy} label="Save and continue" />
    </form>
  );
}

/* ---------- Step 2: location ---------- */
type Branch = { id: number; name: string; area: string; address: string; code: string };
function BranchStep({ onDone }: { onDone: () => void }) {
  const list = useLoad<Branch[]>(() => api("/branches"));
  const [rows, setRows] = useState<Branch[]>([]);
  const { busy, error, run } = useSubmit();
  useEffect(() => { if (list.data) setRows(list.data); }, [list.data]);
  if (list.loading) return <Spinner />;
  const set = (i: number, k: keyof Branch, v: string) => setRows(rows.map((r, j) => (j === i ? { ...r, [k]: v } : r)));
  return (
    <form className="space-y-6" onSubmit={(e) => { e.preventDefault(); run(async () => {
      for (const b of rows) await api(`/branches/${b.id}`, { method: "PATCH", body: { name: b.name, area: b.area, address: b.address } });
      onDone();
    }); }}>
      {rows.map((b, i) => (
        <div key={b.id} className={cx("space-y-5", rows.length > 1 && "rounded-2xl bg-slate-50 p-5")}>
          {rows.length > 1 && <div className="text-sm font-bold text-slate-700">Branch {i + 1}</div>}
          <div className="grid gap-5 sm:grid-cols-2">
            <Field label="Branch name"><Input value={b.name} onChange={(e) => set(i, "name", e.target.value)} required minLength={2} /></Field>
            <Field label="Area" hint="Shown big on your QR poster, e.g. Kukatpally"><Input value={b.area} onChange={(e) => set(i, "area", e.target.value)} required minLength={2} /></Field>
          </div>
          <Field label="Full address" hint="Building, street, city and PIN code">
            <Input value={b.address ?? ""} onChange={(e) => set(i, "address", e.target.value)} required minLength={5} placeholder="2nd floor, KPHB Main Road, Hyderabad 500072" />
          </Field>
        </div>
      ))}
      <ErrorBox error={error} />
      <SaveRow busy={busy} label="Save and continue" />
    </form>
  );
}

/* ---------- Step 3: membership plans ---------- */
type Plan = { id: number; name: string; duration_days: number; price: number; is_active: boolean };
const PRESETS = [
  { name: "Monthly", days: 30, price: 1500 }, { name: "Quarterly", days: 90, price: 4000 },
  { name: "Half-yearly", days: 180, price: 7500 }, { name: "Yearly", days: 365, price: 13000 },
];
function PlansStep({ onDone, onChange }: { onDone: () => void; onChange: () => void }) {
  const list = useLoad<Plan[]>(() => api("/membership-plans"));
  const [f, setF] = useState({ name: "Monthly", duration_days: "30", price: "" });
  const { busy, error, run } = useSubmit();
  const plans = list.data ?? [];
  const add = (e: React.FormEvent) => { e.preventDefault(); run(async () => {
    await api("/membership-plans", { body: { name: f.name, duration_days: Number(f.duration_days), price: Number(f.price) } });
    toast.success(`${f.name} plan added`);
    const next = PRESETS.find((p) => !plans.some((x) => x.name === p.name) && p.name !== f.name);
    setF(next ? { name: next.name, duration_days: String(next.days), price: "" } : { name: "", duration_days: "30", price: "" });
    list.reload(); onChange();
  }); };
  const hide = (p: Plan) => api(`/membership-plans/${p.id}`, { method: "PATCH", body: { is_active: false } }).then(() => { list.reload(); onChange(); });

  return (
    <div className="space-y-6">
      <AnimatePresence initial={false}>
        {plans.map((p) => (
          <motion.div key={p.id} layout initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: "auto" }} exit={{ opacity: 0, height: 0 }}
            className="flex items-center gap-4 overflow-hidden rounded-2xl bg-slate-50 p-4 ring-1 ring-slate-200/70">
            <span className="grid h-10 w-10 place-items-center rounded-xl bg-white text-brand-600 shadow-soft"><IndianRupee className="h-5 w-5" /></span>
            <div className="min-w-0 flex-1">
              <div className="font-semibold">{p.name}</div>
              <div className="text-xs text-slate-500">{p.duration_days} days</div>
            </div>
            <div className="font-display text-lg font-bold">{inr(p.price)}</div>
            <button onClick={() => hide(p)} aria-label={`Remove ${p.name}`} className="rounded-lg p-2 text-slate-400 hover:bg-white hover:text-red-600"><Trash2 className="h-4 w-4" /></button>
          </motion.div>
        ))}
      </AnimatePresence>

      <form onSubmit={add} className="space-y-4 rounded-2xl border-2 border-dashed border-slate-200 p-5">
        <div className="text-sm font-bold text-slate-700">{plans.length ? "Add another plan" : "Add your first plan"}</div>
        <div className="flex flex-wrap gap-2">
          {PRESETS.map((p) => (
            <button type="button" key={p.name} onClick={() => setF({ name: p.name, duration_days: String(p.days), price: f.price })}
              className={cx("rounded-full px-3.5 py-1.5 text-sm font-semibold transition",
                f.name === p.name ? "bg-brand-500 text-white shadow-glow" : "bg-slate-100 text-slate-600 hover:bg-slate-200")}>
              {p.name}
            </button>
          ))}
        </div>
        <div className="grid gap-4 sm:grid-cols-3">
          <Field label="Plan name"><Input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} required /></Field>
          <Field label="Lasts for"><AffixInput type="number" min={1} suffix="days" value={f.duration_days} onChange={(e) => setF({ ...f, duration_days: e.target.value })} required /></Field>
          <Field label="Price"><AffixInput type="number" min={0} prefix="₹" placeholder={String(PRESETS.find((p) => p.name === f.name)?.price ?? 1500)} value={f.price} onChange={(e) => setF({ ...f, price: e.target.value })} required /></Field>
        </div>
        <ErrorBox error={error} />
        <Button variant="secondary" loading={busy}><ListChecks className="h-4 w-4" />Add plan</Button>
      </form>
      <div className="flex justify-end">
        <Button onClick={onDone} disabled={!plans.length}>Continue <ArrowRight className="h-4 w-4" /></Button>
      </div>
    </div>
  );
}

/* ---------- Step 4: payments & receipts ---------- */
function ReceiptsStep({ onDone }: { onDone: (s: Setup) => void }) {
  const cur = useLoad(() => api("/settings"));
  const [gst, setGst] = useState(false);
  const [f, setF] = useState({ gstin: "", tax_percent: "18" });
  const { busy, error, run } = useSubmit();
  useEffect(() => {
    if (cur.data) { const on = Number(cur.data.tax_percent) > 0 || !!cur.data.gstin; setGst(on); setF({ gstin: cur.data.gstin ?? "", tax_percent: on ? String(cur.data.tax_percent) : "18" }); }
  }, [cur.data]);
  if (cur.loading) return <Spinner />;
  return (
    <form className="space-y-6" onSubmit={(e) => { e.preventDefault(); run(async () => {
      await api("/settings", { method: "PATCH", body: gst ? { gstin: f.gstin || null, tax_percent: Number(f.tax_percent) } : { gstin: null, tax_percent: 0 } });
      onDone(await complete("receipts"));
    }); }}>
      <div className="rounded-2xl bg-slate-50 p-5">
        <Toggle checked={gst} onChange={setGst} label="I charge GST on memberships" description="Turn this on only if your gym is GST registered. Prices you set already include GST." />
        <AnimatePresence initial={false}>
          {gst && (
            <motion.div initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: "auto" }} exit={{ opacity: 0, height: 0 }} className="overflow-hidden">
              <div className="grid gap-4 pt-5 sm:grid-cols-2">
                <Field label="GSTIN"><Input value={f.gstin} onChange={(e) => setF({ ...f, gstin: e.target.value.toUpperCase() })} placeholder="36ABCDE1234F1Z5" maxLength={15} /></Field>
                <Field label="GST rate"><AffixInput type="number" min={0} max={28} suffix="%" value={f.tax_percent} onChange={(e) => setF({ ...f, tax_percent: e.target.value })} /></Field>
              </div>
            </motion.div>
          )}
        </AnimatePresence>
      </div>
      <div className="grid gap-3 sm:grid-cols-3">
        {[["Cash", "💵"], ["UPI", "📱"], ["Card / bank", "💳"]].map(([m, e]) => (
          <div key={m} className="flex items-center gap-3 rounded-2xl p-4 ring-1 ring-slate-200">
            <span className="text-xl">{e}</span><span className="text-sm font-semibold">{m}</span><CheckCircle2 className="ml-auto h-4 w-4 text-emerald-500" />
          </div>
        ))}
      </div>
      <p className="text-sm text-slate-500">Every payment gets its own receipt number automatically. You can print it or share it with the member.</p>
      <ErrorBox error={error} />
      <SaveRow busy={busy} label="Save and continue" />
    </form>
  );
}

/* ---------- Step 5: team (optional) ---------- */
function StaffStep({ onDone }: { onDone: (s: Setup) => void }) {
  const { org } = useSession();
  const staff = useLoad(() => api("/staff"));
  const branches = useLoad(() => api("/branches"));
  const [f, setF] = useState({ full_name: "", phone: "", password: "", role: "front_desk", branch_id: "" });
  const { busy, error, run } = useSubmit();
  const skip = useSubmit();
  const others = (staff.data ?? []).filter((s: { role: string }) => s.role !== "owner");
  return (
    <div className="space-y-6">
      {others.length > 0 && (
        <ul className="space-y-2">
          {others.map((s: { id: number; full_name: string; role: string; phone: string }) => (
            <li key={s.id} className="flex items-center gap-3 rounded-2xl bg-slate-50 p-3.5">
              <span className="grid h-9 w-9 place-items-center rounded-full bg-white font-bold text-slate-700 shadow-soft">{s.full_name[0]}</span>
              <div className="flex-1"><div className="text-sm font-semibold">{s.full_name}</div><div className="text-xs text-slate-500">{s.phone}</div></div>
              <Badge>{ROLE_LABEL[s.role]}</Badge>
            </li>
          ))}
        </ul>
      )}
      <form className="grid gap-4 rounded-2xl border-2 border-dashed border-slate-200 p-5 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); run(async () => {
        await api("/staff", { body: { ...f, branch_id: f.branch_id ? Number(f.branch_id) : (org?.type === "multi" && f.role !== "manager" ? branches.data?.[0]?.id : null) } });
        toast.success(`${f.full_name} added`, "They can log in with their mobile number and this password.");
        setF({ full_name: "", phone: "", password: "", role: "front_desk", branch_id: "" });
        staff.reload();
      }); }}>
        <Field label="Name"><Input value={f.full_name} onChange={(e) => setF({ ...f, full_name: e.target.value })} required /></Field>
        <Field label="Mobile number" hint="They log in with this"><AffixInput prefix="+91" inputMode="tel" value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} required /></Field>
        <Field label="What do they do?">
          <Select value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })}>
            <option value="front_desk">Front desk (check-ins, new members, payments)</option>
            <option value="trainer">Trainer (check-ins only)</option>
            <option value="manager">Manager (almost everything)</option>
            <option value="accountant">Accountant (payments and reports)</option>
          </Select>
        </Field>
        <Field label="Temporary password" hint="At least 8 characters. Tell them to change it."><Input type="text" minLength={8} value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} required /></Field>
        {org?.type === "multi" && (
          <div className="sm:col-span-2"><Field label="Branch">
            <Select value={f.branch_id} onChange={(e) => setF({ ...f, branch_id: e.target.value })}>
              {f.role === "manager" && <option value="">All branches</option>}
              {branches.data?.map((b: Branch) => <option key={b.id} value={b.id}>{b.name}</option>)}
            </Select>
          </Field></div>
        )}
        <div className="space-y-3 sm:col-span-2">
          <ErrorBox error={error} />
          <Button variant="secondary" loading={busy}><UserPlus className="h-4 w-4" />Add to team</Button>
        </div>
      </form>
      <div className="flex flex-wrap items-center justify-end gap-3">
        {!others.length && <Button variant="ghost" loading={skip.busy} onClick={() => skip.run(async () => onDone(await complete("staff")))}>I&apos;ll do this later</Button>}
        {others.length > 0 && <Button loading={skip.busy} onClick={() => skip.run(async () => onDone(await complete("staff")))}>Continue <ArrowRight className="h-4 w-4" /></Button>}
      </div>
    </div>
  );
}

/* ---------- Step 6: QR poster ---------- */
function QrStep({ onDone, onDownloaded, done }: { onDone: (s: Setup) => void; onDownloaded: () => void; done: boolean }) {
  const list = useLoad<Branch[]>(() => api("/branches"));
  const { busy, error, run } = useSubmit();
  const confirm = useSubmit();
  if (list.loading) return <Spinner />;
  return (
    <div className="space-y-6">
      <div className="grid gap-4 sm:grid-cols-[1fr_1.2fr]">
        <div className="relative mx-auto w-full max-w-[220px]">
          <motion.div initial={{ rotate: -4, y: 10, opacity: 0 }} animate={{ rotate: -2, y: 0, opacity: 1 }} transition={{ type: "spring", stiffness: 200, damping: 18 }}
            className="aspect-[1/1.41] overflow-hidden rounded-2xl bg-white shadow-lift ring-1 ring-slate-200">
            <div className="bg-ink px-3 py-4 text-center text-white"><div className="truncate text-sm font-bold">Your gym</div><div className="text-[10px] opacity-70">Branch • Area</div></div>
            <div className="grid place-items-center p-4"><QrCode className="h-24 w-24 text-slate-900" strokeWidth={1.2} /></div>
            <div className="text-center text-[11px] font-bold tracking-wide">SCAN TO CHECK IN</div>
          </motion.div>
        </div>
        <div className="space-y-3 text-[15px] text-slate-600">
          <p className="flex gap-3"><span className="grid h-6 w-6 shrink-0 place-items-center rounded-full bg-brand-50 text-xs font-bold text-brand-700">1</span>Download the poster below.</p>
          <p className="flex gap-3"><span className="grid h-6 w-6 shrink-0 place-items-center rounded-full bg-brand-50 text-xs font-bold text-brand-700">2</span>Print it (A4 or A5) and stick it at your reception.</p>
          <p className="flex gap-3"><span className="grid h-6 w-6 shrink-0 place-items-center rounded-full bg-brand-50 text-xs font-bold text-brand-700">3</span>Members scan it with their phone camera to check in. New visitors can scan the small QR to enquire.</p>
        </div>
      </div>
      <div className="space-y-2">
        {list.data?.map((b) => (
          <div key={b.id} className="flex flex-wrap items-center gap-3 rounded-2xl bg-slate-50 p-4">
            <Printer className="h-5 w-5 text-slate-400" />
            <div className="min-w-0 flex-1"><div className="font-semibold">{b.name}</div><div className="text-xs text-slate-500">{b.area} • code <span className="font-mono">{b.code}</span></div></div>
            <Button size="sm" loading={busy} onClick={() => run(async () => { await openAuthed(`/branches/${b.id}/qr-poster.png`, `${b.code}-qr-poster.png`); toast.success("Poster downloaded", "Print it and stick it at reception."); onDownloaded(); })}>
              <Download className="h-4 w-4" />Download poster
            </Button>
          </div>
        ))}
      </div>
      <ErrorBox error={error ?? confirm.error} />
      <div className="flex justify-end">
        <Button variant={done ? "primary" : "secondary"} loading={confirm.busy} onClick={() => confirm.run(async () => onDone(await complete("qr_poster")))}>
          {done ? <>Continue <ArrowRight className="h-4 w-4" /></> : "I've got my poster"}
        </Button>
      </div>
    </div>
  );
}

/* ---------- Final: start the gym ---------- */
function Launch({ setup, onLive, goTo }: { setup: Setup; onLive: (s: Setup) => Promise<void>; goTo: (k: string) => void }) {
  const { busy, error, run } = useSubmit();
  const missing = setup.steps.filter((s) => s.required && !s.done);
  return (
    <div className="py-4 text-center">
      <motion.span animate={setup.can_go_live ? { y: [0, -6, 0] } : {}} transition={{ repeat: Infinity, duration: 2.2, ease: "easeInOut" }}
        className={cx("mx-auto grid h-20 w-20 place-items-center rounded-3xl", setup.can_go_live ? "bg-gradient-to-br from-brand-400 to-brand-600 text-white shadow-glow" : "bg-slate-100 text-slate-400")}>
        <Rocket className="h-10 w-10" />
      </motion.span>
      <h2 className="mt-6 text-2xl font-bold">{setup.can_go_live ? "You're ready to open!" : "Almost there"}</h2>
      <p className="mx-auto mt-2 max-w-md text-[15px] text-slate-500">
        {setup.can_go_live
          ? "Press the button to start your gym. You can then add members, take payments and check people in."
          : "Finish these steps first. Each one takes about a minute."}
      </p>
      {!setup.can_go_live && (
        <ul className="mx-auto mt-6 max-w-sm space-y-2 text-left">
          {missing.map((s) => (
            <li key={s.key}>
              <button onClick={() => goTo(s.key)} className="flex w-full items-center gap-3 rounded-2xl bg-slate-50 p-3.5 text-sm font-semibold text-slate-700 transition hover:bg-brand-50 hover:text-brand-800">
                <span className="h-2 w-2 rounded-full bg-brand-500" />{s.title}<ArrowRight className="ml-auto h-4 w-4" />
              </button>
            </li>
          ))}
        </ul>
      )}
      <div className="mx-auto mt-6 max-w-sm"><ErrorBox error={error} /></div>
      <Button size="lg" className="mt-6" disabled={!setup.can_go_live} loading={busy}
        onClick={() => run(async () => { const s = await api<Setup>("/setup/go-live", { method: "POST" }); await onLive(s); })}>
        <Rocket className="h-5 w-5" />Start your gym
      </Button>
    </div>
  );
}

function LiveDone() {
  const pieces = useMemo(() => Array.from({ length: 36 }, (_, i) => ({
    x: (Math.random() - 0.5) * 520, y: -Math.random() * 320 - 80, r: Math.random() * 540, d: Math.random() * 0.3,
    c: ["#f97316", "#fb923c", "#10b981", "#3b82f6", "#eab308", "#ec4899"][i % 6],
  })), []);
  return (
    <div className="relative mx-auto max-w-2xl overflow-hidden rounded-[28px] bg-white px-6 py-14 text-center shadow-lift ring-1 ring-slate-200/70">
      <div className="pointer-events-none absolute left-1/2 top-40">
        {pieces.map((p, i) => (
          <motion.span key={i} className="absolute block h-2.5 w-1.5 rounded-sm" style={{ background: p.c }}
            initial={{ x: 0, y: 0, opacity: 1, rotate: 0 }} animate={{ x: p.x, y: [0, p.y, p.y + 420], opacity: [1, 1, 0], rotate: p.r }}
            transition={{ duration: 2.2, delay: p.d, ease: "easeOut" }} />
        ))}
      </div>
      <motion.span initial={{ scale: 0 }} animate={{ scale: 1 }} transition={{ type: "spring", stiffness: 260, damping: 14 }}
        className="mx-auto grid h-20 w-20 place-items-center rounded-3xl bg-gradient-to-br from-emerald-400 to-emerald-600 text-white shadow-lift">
        <PartyPopper className="h-10 w-10" />
      </motion.span>
      <FadeIn delay={0.15}>
        <h1 className="mt-6 text-3xl font-bold">Your gym is live!</h1>
        <p className="mx-auto mt-2 max-w-md text-[15px] text-slate-500">Everything is unlocked. Here&apos;s what most gyms do next.</p>
      </FadeIn>
      <FadeIn delay={0.3} className="mx-auto mt-8 grid max-w-lg gap-3 sm:grid-cols-3">
        <LinkButton href="/app/members?add=1" variant="primary"><UserPlus className="h-4 w-4" />Add member</LinkButton>
        <LinkButton href="/app/attendance" variant="secondary"><QrCode className="h-4 w-4" />Check-ins</LinkButton>
        <LinkButton href="/app" variant="secondary"><Users className="h-4 w-4" />Go to Home</LinkButton>
      </FadeIn>
    </div>
  );
}

function SaveRow({ busy, label }: { busy: boolean; label: string }) {
  return (
    <div className="flex justify-end pt-2">
      <Button loading={busy}>{label} <ArrowRight className="h-4 w-4" /></Button>
    </div>
  );
}
