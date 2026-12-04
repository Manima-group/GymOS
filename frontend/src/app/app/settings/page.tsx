"use client";
import { motion } from "framer-motion";
import {
  AlarmClock, Bell, CheckCircle2, Circle, ShieldBan, ShieldCheck, CreditCard, ExternalLink, KeyRound, Lock, Mail, MessageCircle, Palette, Puzzle, QrCode, Receipt, Smartphone, Store,
} from "lucide-react";
import { useEffect, useState, type ComponentType } from "react";
import { AppearanceSettings } from "@/components/appearance-settings";
import { SignOutEverywhereCard, TwoStepCard } from "@/components/security";
import { PageHeader } from "@/components/shell";
import { toast } from "@/components/toast";
import {
  AffixInput, Badge, Button, Card, ChoiceCards, ErrorBox, Field, Input, Select, Spinner, Table, Td, Toggle, cx, statusLabel, useLoad, useSubmit,
} from "@/components/ui";
import { EXTRA_FEATURES, api, auth, fmtDate, inr, normalizeGymCode } from "@/lib/api";
import { useSession } from "@/lib/session";

const TABS: { key: string; label: string; icon: ComponentType<{ className?: string }> }[] = [
  { key: "gym", label: "Gym details", icon: Store },
  { key: "payments", label: "Payments & messages", icon: CreditCard },
  { key: "billing", label: "GST & dues", icon: AlarmClock },
  { key: "features", label: "Extra features", icon: Puzzle },
  { key: "appearance", label: "Appearance", icon: Palette },
  { key: "plan", label: "Your Gym-OS plan", icon: Receipt },
  { key: "account", label: "Password", icon: KeyRound },
  { key: "log", label: "Messages sent", icon: Bell },
];

export default function Settings() {
  const [tab, setTab] = useState("gym");
  useEffect(() => { const t = new URLSearchParams(window.location.search).get("tab"); if (t) setTab(t); }, []);
  return (
    <>
      <PageHeader title="Settings" subtitle="Everything about your gym in one place." />
      <div className="grid gap-6 lg:grid-cols-[220px_1fr]">
        <nav className="flex gap-1 overflow-x-auto lg:flex-col">
          {TABS.map((t) => (
            <button key={t.key} onClick={() => setTab(t.key)}
              className={cx("relative flex shrink-0 items-center gap-2.5 rounded-xl px-3.5 py-2.5 text-left text-sm font-semibold transition",
                tab === t.key ? "text-brand-800" : "text-slate-600 hover:bg-white")}>
              {tab === t.key && <motion.span layoutId="settings-tab" className="absolute inset-0 rounded-xl bg-white shadow-soft ring-1 ring-brand-200" />}
              <t.icon className={cx("relative h-4 w-4", tab === t.key && "text-brand-600")} /><span className="relative">{t.label}</span>
            </button>
          ))}
        </nav>
        <motion.div key={tab} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.25 }} className="min-w-0 space-y-6">
          {tab === "gym" && <><GymCode /><GymDetails /></>}
          {tab === "payments" && <PaymentsAndMessages />}
          {tab === "billing" && <BillingRules />}
          {tab === "features" && <ExtraFeatures />}
          {tab === "appearance" && <AppearanceSettings />}
          {tab === "plan" && <GymOsPlan />}
          {tab === "account" && <div className="space-y-6"><ChangePassword /><TwoStepCard /><SignOutEverywhereCard /></div>}
          {tab === "log" && <MessageLog />}
        </motion.div>
      </div>
    </>
  );
}

/** The gym code staff type at login (POWERFIT). It also starts every member and staff ID. */
function GymCode() {
  const { org, reload } = useSession();
  const owner = org?.role === "owner" && !org.impersonating;
  const [editing, setEditing] = useState(false);
  const [code, setCode] = useState("");
  const [check, setCheck] = useState<{ available: boolean; message: string | null } | null>(null);
  const { busy, error, run } = useSubmit();
  const current = org?.gym_code ?? "";
  const link = typeof window === "undefined" ? "" : `${window.location.origin}/g/${current}`;
  useEffect(() => {
    setCheck(null);
    if (!editing || code.length < 4 || code === current) return;
    const t = setTimeout(() => api("/public/gym-code/suggest", { org: false, params: { name: "gym", code } }).then(setCheck).catch(() => setCheck(null)), 350);
    return () => clearTimeout(t);
  }, [code, editing, current]);
  if (!current) return null;
  return (
    <Card title="Gym code" subtitle="Staff type this when they log in. It also starts every member ID and staff ID.">
      {!editing ? (
        <div className="flex flex-wrap items-center gap-4">
          <div className="rounded-2xl bg-ink px-5 py-3 font-mono text-2xl font-bold tracking-[0.2em] text-white shadow-lift">{current}</div>
          <div className="min-w-0 flex-1 space-y-1 text-sm text-slate-600">
            <div>Member IDs look like <b className="font-mono text-slate-800">{current}-M00012</b>, staff IDs like <b className="font-mono text-slate-800">{current}-S0003</b>.</div>
            <div className="flex items-center gap-2">Staff login link: <a href={link} className="truncate font-semibold text-brand-700 hover:underline">{link.replace(/^https?:\/\//, "")}</a>
              <button type="button" className="text-xs font-semibold text-slate-500 hover:text-slate-800" onClick={() => navigator.clipboard?.writeText(link).then(() => toast.success("Link copied"))}>Copy</button>
            </div>
          </div>
          {owner && <Button variant="secondary" onClick={() => { setCode(current); setEditing(true); }}>Change</Button>}
        </div>
      ) : (
        <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); run(async () => {
          await api("/settings", { method: "PATCH", body: { gym_code: code } });
          toast.success(`Gym code is now ${code}`); setEditing(false); reload();
        }); }}>
          <Field label="New gym code" hint="4 to 12 letters or digits, starting with a letter.">
            <Input value={code} onChange={(e) => setCode(normalizeGymCode(e.target.value))} required minLength={4} maxLength={12} autoFocus
              aria-invalid={check ? !check.available : undefined} className="font-mono uppercase tracking-[0.14em] sm:w-64" />
          </Field>
          {check && <p className={cx("text-sm font-medium", check.available ? "text-emerald-700" : "text-red-600")}>{check.available ? `${code} is free.` : check.message}</p>}
          <div className="rounded-2xl bg-amber-50 p-3.5 text-sm text-amber-900 ring-1 ring-amber-200">
            Staff will need the new code to log in, and member IDs on cards you already printed will show the old code. Member numbers (M00012) don&apos;t change.
          </div>
          <ErrorBox error={error} />
          <div className="flex gap-2">
            <Button loading={busy} disabled={code === current || (check !== null && !check.available)}>Save new code</Button>
            <Button type="button" variant="ghost" onClick={() => setEditing(false)}>Cancel</Button>
          </div>
        </form>
      )}
    </Card>
  );
}

function GymDetails() {
  const { has, reload } = useSession();
  const current = useLoad(() => api("/settings"));
  const [f, setF] = useState({ name: "", phone: "", email: "", gstin: "", tax_percent: "0", primary_color: "#0F172A", logo_url: "" });
  const { busy, error, run } = useSubmit();
  useEffect(() => {
    const c = current.data;
    if (c) setF({ name: c.name, phone: c.phone ?? "", email: c.email ?? "", gstin: c.gstin ?? "", tax_percent: String(c.tax_percent ?? 0),
      primary_color: c.branding?.primary_color ?? "#0F172A", logo_url: c.branding?.logo_url ?? "" });
  }, [current.data]);
  if (current.loading) return <Spinner />;
  return (
    <Card title="Gym details" subtitle="Shown on receipts, the QR poster and messages to members.">
      <form className="space-y-5" onSubmit={(e) => { e.preventDefault(); run(async () => {
        await api("/settings", { method: "PATCH", body: {
          name: f.name, phone: f.phone, email: f.email, gstin: f.gstin || null, tax_percent: Number(f.tax_percent),
          ...(has("white_label") ? { branding: { primary_color: f.primary_color, logo_url: f.logo_url } } : {}),
        } });
        toast.success("Saved"); reload();
      }); }}>
        <Field label="Gym name"><Input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} required /></Field>
        <div className="grid gap-5 sm:grid-cols-2">
          <Field label="Phone"><AffixInput prefix="+91" value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} /></Field>
          <Field label="Email"><Input type="email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} /></Field>
          <Field label="GSTIN" optional><Input value={f.gstin} onChange={(e) => setF({ ...f, gstin: e.target.value.toUpperCase() })} /></Field>
          <Field label="GST rate" hint="0 if you don't charge GST. Prices already include it."><AffixInput suffix="%" type="number" min={0} max={28} value={f.tax_percent} onChange={(e) => setF({ ...f, tax_percent: e.target.value })} /></Field>
        </div>
        {has("white_label") && (
          <div className="grid gap-5 sm:grid-cols-2">
            <Field label="Brand colour"><Input type="color" value={f.primary_color} onChange={(e) => setF({ ...f, primary_color: e.target.value })} className="p-1" /></Field>
            <Field label="Logo link"><Input value={f.logo_url} onChange={(e) => setF({ ...f, logo_url: e.target.value })} /></Field>
          </div>
        )}
        <ErrorBox error={error} />
        <div className="flex justify-end"><Button loading={busy}>Save changes</Button></div>
      </form>
    </Card>
  );
}

type Billing = { dues_rule: "off" | "warn" | "block"; dues_grace_days: number; state_code: string | null; state_from_gstin: boolean; states: Record<string, string> };

/** GST state (place of supply) and what QR check-in does when a member's balance is overdue. */
function BillingRules() {
  const { has } = useSession();
  const x = useLoad<Billing>(() => api("/settings/billing"));
  const [f, setF] = useState<Billing | null>(null);
  const { busy, error, run } = useSubmit();
  useEffect(() => { if (x.data) setF(x.data); }, [x.data]);
  if (!f) return <Spinner />;
  const save = () => run(async () => {
    const r = await api<Billing>("/settings/billing", { method: "PUT", body: { dues_rule: f.dues_rule, dues_grace_days: f.dues_grace_days, state_code: f.state_code || undefined } });
    setF(r); toast.success("Saved");
  });
  return (
    <>
      <Card title="GST on receipts" subtitle="Members in your state get CGST + SGST. Members whose GSTIN or state is elsewhere get IGST.">
        <Field label="Your state" hint={f.state_from_gstin ? "Taken from your GSTIN (Gym details)." : "Used when you have no GSTIN."}>
          <Select value={f.state_code ?? ""} disabled={f.state_from_gstin} onChange={(e) => setF({ ...f, state_code: e.target.value })}>
            <option value="">Select state</option>
            {Object.entries(f.states).sort((a, b) => a[1].localeCompare(b[1])).map(([c, n]) => <option key={c} value={c}>{n} ({c})</option>)}
          </Select>
        </Field>
      </Card>
      {has("dues_tracking") ? (
        <Card title="When a member's balance is overdue" subtitle="Applies to QR check-in. The desk can always see the balance, and a manager can let them in.">
          <ChoiceCards columns={3} value={f.dues_rule} onChange={(v) => setF({ ...f, dues_rule: v })} options={[
            { value: "off", label: "Let them in", description: "Only reminders are sent", icon: CheckCircle2 },
            { value: "warn", label: "Let in with a warning", description: "Their phone shows the amount due", icon: ShieldCheck },
            { value: "block", label: "Stop at check-in", description: "They pay at the desk first", icon: ShieldBan },
          ]} />
          {f.dues_rule !== "off" && (
            <div className="mt-5 max-w-xs"><Field label="Grace period" hint="Days after the due date before this applies">
              <AffixInput suffix="days" type="number" min={0} max={60} value={f.dues_grace_days} onChange={(e) => setF({ ...f, dues_grace_days: Number(e.target.value) })} />
            </Field></div>
          )}
        </Card>
      ) : <OffCard icon={AlarmClock} title="Dues & due dates" text="Part payments with a due date, an overdue list, and a check-in rule." />}
      <ErrorBox error={error} />
      <div className="flex justify-end"><Button loading={busy} onClick={save}>Save changes</Button></div>
    </>
  );
}

type Integrations = {
  razorpay: { feature_enabled: boolean; connected: boolean; key_id: string; mode: string | null; webhook_url: string; webhook_events: string[]; can_store_keys: boolean };
  messaging: { email: Ready; sms: Ready; whatsapp: Ready; message_credits: number };
};
type Ready = { feature_enabled: boolean; provider_ready: boolean };

function PaymentsAndMessages() {
  const { has } = useSession();
  const x = useLoad<Integrations>(() => api("/integrations"));
  if (x.loading && !x.data) return <Spinner />;
  const m = x.data?.messaging;
  return (
    <>
      {has("upi_qr") ? <UpiCard /> : <OffCard icon={QrCode} title="UPI QR for dues" text="Members scan a QR on the receipt to pay what they owe." />}
      {x.data && (x.data.razorpay.feature_enabled ? <RazorpayCard r={x.data.razorpay} onChange={x.reload} />
        : <OffCard icon={CreditCard} title="Online payments (Razorpay)" text="Send members a link to pay by UPI, card or net banking. Money goes straight to your bank." />)}
      {m && (
        <Card title="Reminders to members" subtitle={`Message credits left: ${m.message_credits}. SMS and WhatsApp use 1 credit per message; email is free.`}>
          <ul className="divide-y divide-slate-100">
            {([["Email", Mail, m.email], ["SMS", Smartphone, m.sms], ["WhatsApp", MessageCircle, m.whatsapp]] as const).map(([name, I, r]) => (
              <li key={name} className="flex items-center gap-3 py-3">
                <span className="grid h-9 w-9 place-items-center rounded-xl bg-slate-100 text-slate-600"><I className="h-4 w-4" /></span>
                <span className="flex-1 text-sm font-semibold">{name}</span>
                {!r.feature_enabled ? <Badge>Not on your plan</Badge> : r.provider_ready ? <Badge tone="green" dot>Sending</Badge> : <Badge tone="amber" dot>Manima is setting this up</Badge>}
              </li>
            ))}
          </ul>
        </Card>
      )}
    </>
  );
}

function UpiCard() {
  const cur = useLoad(() => api("/settings/upi"));
  const [f, setF] = useState({ vpa: "", payee_name: "" });
  const { busy, error, run } = useSubmit();
  useEffect(() => { if (cur.data) setF({ vpa: cur.data.vpa ?? "", payee_name: cur.data.payee_name ?? "" }); }, [cur.data]);
  return (
    <Card title="UPI QR for dues" subtitle="Add your UPI ID once. Receipts with a balance show a QR for the exact amount.">
      <form className="grid gap-4 sm:grid-cols-[1fr_1fr_auto] sm:items-end" onSubmit={(e) => { e.preventDefault(); run(async () => { await api("/settings/upi", { method: "PUT", body: f }); toast.success("UPI ID saved"); }); }}>
        <Field label="UPI ID"><Input value={f.vpa} onChange={(e) => setF({ ...f, vpa: e.target.value })} placeholder="powerfit@okhdfcbank" required /></Field>
        <Field label="Name shown to members"><Input value={f.payee_name} onChange={(e) => setF({ ...f, payee_name: e.target.value })} required /></Field>
        <Button loading={busy}>Save</Button>
        <div className="sm:col-span-3"><ErrorBox error={error} /></div>
      </form>
    </Card>
  );
}

function RazorpayCard({ r, onChange }: { r: Integrations["razorpay"]; onChange: () => void }) {
  const [f, setF] = useState({ key_id: "", key_secret: "", webhook_secret: "" });
  const { busy, error, run } = useSubmit();
  return (
    <Card title="Online payments (Razorpay)" subtitle="Members pay by UPI, card or net banking. Money goes to your own Razorpay account."
      action={r.connected ? <Badge tone="green" dot>Connected{r.mode === "test" ? " (test mode)" : ""}</Badge> : <Badge>Not connected</Badge>}>
      {r.connected ? (
        <div className="space-y-4 text-sm">
          <div className="rounded-2xl bg-slate-50 p-4"><div className="text-xs text-slate-500">Key ID</div><div className="font-mono">{r.key_id}</div></div>
          <p className="text-slate-500">On a member&apos;s page, press <b>Send payment link</b> to collect dues online. Paid links are recorded automatically with a receipt.</p>
          <Button variant="ghost" loading={busy} onClick={() => run(async () => { await api("/integrations/razorpay", { method: "DELETE" }); toast.info("Razorpay disconnected"); onChange(); })}>Disconnect</Button>
          <ErrorBox error={error} />
        </div>
      ) : (
        <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); run(async () => { await api("/integrations/razorpay", { method: "PUT", body: f }); toast.success("Razorpay connected"); onChange(); }); }}>
          <ol className="space-y-1.5 rounded-2xl bg-slate-50 p-4 text-sm text-slate-600">
            <li>1. In Razorpay, open <b>Settings → API Keys</b> and create a key.</li>
            <li>2. In <b>Settings → Webhooks</b>, add this URL with events {r.webhook_events.join(", ")}:</li>
            <li className="break-all rounded-lg bg-white p-2 font-mono text-xs ring-1 ring-slate-200">{r.webhook_url}</li>
            <li>3. Paste the keys and the webhook secret below.</li>
          </ol>
          {!r.can_store_keys && <p className="rounded-xl bg-amber-50 p-3 text-sm text-amber-800">Manima still needs to finish server setup before keys can be saved.</p>}
          <div className="grid gap-4 sm:grid-cols-3">
            <Field label="Key ID"><Input value={f.key_id} onChange={(e) => setF({ ...f, key_id: e.target.value })} placeholder="rzp_live_…" required /></Field>
            <Field label="Key secret"><Input type="password" value={f.key_secret} onChange={(e) => setF({ ...f, key_secret: e.target.value })} required /></Field>
            <Field label="Webhook secret"><Input type="password" value={f.webhook_secret} onChange={(e) => setF({ ...f, webhook_secret: e.target.value })} required minLength={6} /></Field>
          </div>
          <ErrorBox error={error} />
          <div className="flex justify-end"><Button loading={busy} disabled={!r.can_store_keys}>Connect Razorpay</Button></div>
        </form>
      )}
    </Card>
  );
}

function OffCard({ icon: I, title, text }: { icon: ComponentType<{ className?: string }>; title: string; text: string }) {
  return (
    <div className="flex items-start gap-4 rounded-3xl bg-white/60 p-5 ring-1 ring-dashed ring-slate-200">
      <span className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-slate-100 text-slate-400"><I className="h-5 w-5" /></span>
      <div className="flex-1">
        <div className="flex items-center gap-2 font-semibold text-slate-700">{title}<Badge>Off</Badge></div>
        <p className="mt-0.5 text-sm text-slate-500">{text} Ask Manima to switch it on: business@manima.co.in</p>
      </div>
    </div>
  );
}

function ExtraFeatures() {
  const { has } = useSession();
  return (
    <Card title="Extra features" subtitle="These are off until Manima switches them on for your gym. Once on, they appear in the menu automatically.">
      <ul className="grid gap-3 sm:grid-cols-2">
        {EXTRA_FEATURES.map((f) => {
          const on = has(f.key);
          return (
            <li key={f.key} className={cx("rounded-2xl p-4 ring-1", on ? "bg-emerald-50/60 ring-emerald-200" : "bg-white ring-slate-200")}>
              <div className="flex items-center gap-2">
                {on ? <CheckCircle2 className="h-4 w-4 text-emerald-600" /> : <Circle className="h-4 w-4 text-slate-300" />}
                <span className="flex-1 text-sm font-semibold">{f.name}</span>
                {on ? <Badge tone="green">On</Badge> : <Badge>Off</Badge>}
              </div>
              <p className="mt-1.5 text-xs text-slate-500">{f.what}</p>
            </li>
          );
        })}
      </ul>
      <p className="mt-5 text-sm text-slate-500">Want one of these? Email <a className="font-semibold text-brand-600" href="mailto:business@manima.co.in">business@manima.co.in</a> with your gym name.</p>
    </Card>
  );
}

type Saas = { plan: { name: string }; billing_cycle: string; status: string; trial_ends_at: string | null; subscription_ends_at: string | null;
  amount_per_period: number; pay_online_available: boolean; invoices: { id: number; kind: string; amount: number; status: string; paid_at: string | null; period_end: string | null }[] };

function GymOsPlan() {
  const s = useLoad<Saas>(() => api("/billing/saas"));
  const [periods, setPeriods] = useState(1);
  const { busy, error, run } = useSubmit();
  if (s.loading && !s.data) return <Spinner />;
  if (s.error) return <ErrorBox error={s.error} />;
  const x = s.data!;
  const unit = x.billing_cycle === "yearly" ? "year" : "month";
  return (
    <>
      <Card title={`${x.plan.name} plan`} subtitle={`${inr(x.amount_per_period)} per ${unit}`} action={<Badge tone={x.status === "active" ? "green" : x.status === "trial" ? "blue" : "amber"} dot>{statusLabel(x.status)}</Badge>}>
        <dl className="grid gap-4 text-sm sm:grid-cols-2">
          {x.status === "trial" && x.trial_ends_at && <div><dt className="text-slate-500">Free trial ends</dt><dd className="font-semibold">{fmtDate(x.trial_ends_at)}</dd></div>}
          {x.subscription_ends_at && <div><dt className="text-slate-500">Paid until</dt><dd className="font-semibold">{fmtDate(x.subscription_ends_at)}</dd></div>}
        </dl>
        {x.pay_online_available ? (
          <div className="mt-6 flex flex-wrap items-end gap-3 rounded-2xl bg-brand-50/60 p-4">
            <Field label={`How many ${unit}s?`}>
              <div className="flex gap-1.5">{[1, 3, 6, 12].filter((n) => unit === "month" || n <= 3).map((n) => (
                <button key={n} type="button" onClick={() => setPeriods(n)} className={cx("h-10 min-w-10 rounded-xl px-3 text-sm font-semibold transition", periods === n ? "bg-brand-500 text-white shadow-glow" : "bg-white ring-1 ring-slate-200")}>{n}</button>
              ))}</div>
            </Field>
            <div className="flex-1 text-sm text-slate-600">Total <b className="font-display text-lg text-slate-900">{inr(x.amount_per_period * periods)}</b></div>
            <Button loading={busy} onClick={() => run(async () => { const l = await api("/billing/saas/pay-link", { body: { periods } }); window.location.href = l.short_url; })}>
              Pay online <ExternalLink className="h-4 w-4" />
            </Button>
          </div>
        ) : <p className="mt-6 text-sm text-slate-500">To renew, upgrade or buy SMS/WhatsApp credits, contact Manima: business@manima.co.in</p>}
        <div className="mt-3"><ErrorBox error={error} /></div>
      </Card>
      {x.invoices.length > 0 && (
        <Card title="Bills">
          <Table head={["Date", "For", "Amount", "Status"]}>
            {x.invoices.map((i) => (
              <tr key={i.id}><Td>{fmtDate(i.paid_at)}</Td><Td>{i.kind === "credits" ? "Message credits" : `Plan until ${fmtDate(i.period_end)}`}</Td><Td className="font-semibold">{inr(i.amount)}</Td>
                <Td><Badge tone={i.status === "paid" ? "green" : i.status === "due" ? "amber" : "slate"}>{statusLabel(i.status)}</Badge></Td></tr>
            ))}
          </Table>
        </Card>
      )}
    </>
  );
}

function ChangePassword() {
  const [f, setF] = useState({ current_password: "", new_password: "", confirm: "" });
  const [show, setShow] = useState(false);
  const { busy, error, run, setError } = useSubmit();
  return (
    <Card title="Change your password" subtitle="You stay logged in here. Other phones and computers are logged out.">
      <form className="max-w-md space-y-5" onSubmit={(e) => { e.preventDefault();
        if (f.new_password !== f.confirm) { setError(new Error("The two new passwords don't match")); return; }
        run(async () => {
          auth.set(await api("/auth/password/change", { body: { current_password: f.current_password, new_password: f.new_password } }));
          setF({ current_password: "", new_password: "", confirm: "" }); toast.success("Password changed");
        }); }}>
        <Field label="Current password"><Input type={show ? "text" : "password"} value={f.current_password} onChange={(e) => setF({ ...f, current_password: e.target.value })} required autoComplete="current-password" /></Field>
        <Field label="New password" hint="At least 8 characters"><Input type={show ? "text" : "password"} minLength={8} value={f.new_password} onChange={(e) => setF({ ...f, new_password: e.target.value })} required autoComplete="new-password" /></Field>
        <Field label="Type the new password again"><Input type={show ? "text" : "password"} value={f.confirm} onChange={(e) => setF({ ...f, confirm: e.target.value })} required autoComplete="new-password" /></Field>
        <Toggle checked={show} onChange={setShow} label="Show passwords" />
        <ErrorBox error={error} />
        <Button loading={busy}><Lock className="h-4 w-4" />Change password</Button>
      </form>
    </Card>
  );
}

function MessageLog() {
  const notes = useLoad(() => api("/notifications", { params: { limit: 50 } }).catch(() => []));
  return (
    <Card title="Messages sent" subtitle="Reminders and receipts sent to members, newest first.">
      {notes.loading && !notes.data ? <Spinner /> : (notes.data ?? []).length ? (
        <Table head={["When", "How", "What", "To", "Status"]}>
          {(notes.data ?? []).map((n: { id: number; created_at: string; channel: string; template: string; recipient: string; status: string }) => (
            <tr key={n.id}><Td>{fmtDate(n.created_at)}</Td><Td className="capitalize">{n.channel}</Td><Td>{n.template.replaceAll("_", " ")}</Td><Td>{n.recipient}</Td>
              <Td><Badge tone={n.status === "sent" ? "green" : n.status === "queued" ? "blue" : n.status === "skipped" ? "slate" : "red"}>{statusLabel(n.status)}</Badge></Td></tr>
          ))}
        </Table>
      ) : <p className="text-sm text-slate-500">No messages yet. Reminders start once you have members.</p>}
    </Card>
  );
}
