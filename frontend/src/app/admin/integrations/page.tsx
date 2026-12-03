"use client";
import { CheckCircle2, CircleDashed, Copy, Mail, MessageCircle, MessageSquare, Plug, ShieldCheck, Wallet } from "lucide-react";
import { Callout, EmptyState, PageSkeleton, PageTitle, Panel, Pill, useFeedback } from "@/components/admin/kit";
import { useLoad } from "@/components/ui";
import { api } from "@/lib/api";

type Item = { provider?: string; ready: boolean; help: string; templates_mapped?: string[]; templates_missing?: string[]; otp_ready?: boolean; webhook_url?: string };
type Status = Record<string, Item | unknown>;

const CARDS: { key: string; title: string; what: string; icon: typeof Mail }[] = [
  { key: "email", title: "Email", what: "Membership reminders and receipts by email. Free for gyms.", icon: Mail },
  { key: "sms", title: "SMS (MSG91)", what: "Login OTPs and SMS reminders. Each SMS uses 1 message credit.", icon: MessageSquare },
  { key: "whatsapp", title: "WhatsApp (Meta Cloud API)", what: "WhatsApp reminders. Each message uses 1 credit.", icon: MessageCircle },
  { key: "razorpay_saas", title: "Razorpay for Gym-OS subscriptions", what: "Lets gyms pay Manima online; payments are recorded automatically.", icon: Wallet },
  { key: "gym_secrets", title: "Gyms' own Razorpay", what: "Lets each gym connect its own Razorpay so members pay online.", icon: ShieldCheck },
  { key: "row_level_security", title: "Database lock (row-level security)", what: "A second wall inside Postgres: during a gym's request the database only shows that gym's rows.", icon: ShieldCheck },
  { key: "error_tracking", title: "Error tracking (Sentry)", what: "Every server error is reported with its reference number so it can be fixed quickly.", icon: ShieldCheck },
];

export default function Integrations() {
  const { toast } = useFeedback();
  const d = useLoad<Status>(() => api("/platform/integrations", { org: false }));
  if (d.loading && !d.data) return <PageSkeleton />;
  return (
    <>
      <PageTitle title="Integrations" subtitle="Outside services Gym-OS connects to. Keys are set on the server, never shown here. Every integration feature is off for gyms by default; switch it on per gym in that gym's Features tab." />
      {d.error ? (
        <Panel><EmptyState icon={<Plug className="h-6 w-6" />} title="Integration status isn't available on this server yet" text="Deploy the latest backend to see which services are connected." /></Panel>
      ) : (
        <>
          <div className="adm-stagger grid gap-4 md:grid-cols-2">
            {CARDS.map((c) => {
              const it = d.data?.[c.key] as Item | undefined;
              if (!it) return null;
              return (
                <Panel key={c.key}>
                  <div className="flex items-start gap-4">
                    <span className="grid h-11 w-11 shrink-0 place-items-center rounded-xl bg-slate-100 text-slate-600"><c.icon className="h-5 w-5" /></span>
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <h3 className="font-bold text-slate-900">{c.title}</h3>
                        {it.ready ? <Pill tone="green" dot>Connected</Pill> : <Pill tone="slate" dot>Not set up</Pill>}
                        {it.provider && <Pill tone={it.provider === "log" ? "amber" : "slate"}>{it.provider === "log" ? "Test mode: messages only logged" : it.provider}</Pill>}
                      </div>
                      <p className="mt-1 text-sm text-slate-500">{c.what}</p>
                      <div className="mt-3 flex items-start gap-2 text-sm">
                        {it.ready ? <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-500" /> : <CircleDashed className="mt-0.5 h-4 w-4 shrink-0 text-slate-400" />}
                        <span className="text-slate-600">{it.ready ? "Working. Nothing to do." : it.help}</span>
                      </div>
                      {c.key === "sms" && it.otp_ready === false && <div className="mt-3"><Callout tone="warn">Phone OTP login won&apos;t work in production until SMS or WhatsApp OTP is connected.</Callout></div>}
                      {!!it.templates_missing?.length && (
                        <div className="mt-3 text-xs text-slate-500">Message templates still to map:
                          <div className="mt-1.5 flex flex-wrap gap-1">{it.templates_missing.map((t) => <code key={t} className="rounded bg-slate-100 px-1.5 py-0.5">{t}</code>)}</div>
                        </div>
                      )}
                      {it.webhook_url && (
                        <button onClick={() => { navigator.clipboard?.writeText(it.webhook_url!); toast("Webhook URL copied"); }}
                          className="mt-3 inline-flex max-w-full items-center gap-1.5 rounded-lg bg-slate-50 px-2.5 py-1.5 text-xs text-slate-600 ring-1 ring-inset ring-slate-200 hover:bg-slate-100">
                          <Copy className="h-3 w-3 shrink-0" /><span className="truncate">Webhook: {it.webhook_url}</span>
                        </button>
                      )}
                    </div>
                  </div>
                </Panel>
              );
            })}
          </div>
        </>
      )}
    </>
  );
}
