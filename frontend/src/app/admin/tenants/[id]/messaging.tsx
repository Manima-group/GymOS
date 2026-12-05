"use client";
import { useState } from "react";
import { ShieldAlert, ShieldCheck } from "lucide-react";
import { Btn, Callout, FormField, Panel, Pill, Segmented, TextInput, errText, useFeedback } from "@/components/admin/kit";
import { api, fmtDate } from "@/lib/api";

export type Block = { id: number; org_id: number; gym: string; channel: string; source: string; text: string; reason: string; at: string };
export type MessagingAdmin = {
  off: "free_text" | "all" | null; off_reason: string; off_at: string | null; rules_accepted: boolean; rules_accepted_at: string | null;
  established: boolean; higher_limits_from: string | null; bulk_per_day: number; messages_per_day: number;
  used_today: { bulk: number; messages: number; blocked: number }; blocked: Block[];
};

export const sourceLabel = (s: string) => (s === "campaign" ? "Group message" : s.startsWith("automation:") ? `Automatic: ${s.split(":")[1].replace("_", " ")}` : s);

export function BlockList({ blocks, showGym }: { blocks: Block[]; showGym?: boolean }) {
  if (!blocks.length) return <p className="px-5 py-6 text-sm text-slate-500">Nothing blocked. Every message so far passed the checks.</p>;
  return (
    <ul className="divide-y divide-slate-100">
      {blocks.map((b) => (
        <li key={b.id} className="px-5 py-3 text-sm">
          <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500">
            {showGym && <a href={`/admin/tenants/${b.org_id}?tab=messages`} className="font-semibold text-slate-800 hover:text-brand-700">{b.gym}</a>}
            <Pill tone="slate">{sourceLabel(b.source)}</Pill><span>{b.channel === "sms" ? "SMS" : b.channel === "whatsapp" ? "WhatsApp" : b.channel}</span>
            <span className="ml-auto">{fmtDate(b.at)}</span>
          </div>
          <p className="mt-1.5 rounded-lg bg-rose-50/70 px-3 py-2 text-slate-800 ring-1 ring-inset ring-rose-100">{b.text}</p>
          <p className="mt-1 text-xs text-rose-700">{b.reason}</p>
        </li>
      ))}
    </ul>
  );
}

export function MessagingSafetyPanel({ id, name, m, onSaved }: { id: number; name: string; m: MessagingAdmin; onSaved: () => void }) {
  const { toast, confirm } = useFeedback();
  const [off, setOff] = useState<"on" | "free_text" | "all">(m.off ?? "on");
  const [reason, setReason] = useState(m.off_reason);
  const [busy, setBusy] = useState(false);
  const save = async () => {
    if (off !== "on" && !(await confirm({
      title: off === "all" ? `Stop every WhatsApp and SMS from ${name}?` : `Stop ${name}'s own-wording messages?`,
      body: off === "all" ? "Reminders, receipts and their own messages all stop until you switch them back on. Login codes still work."
        : "Group messages and reworded automatic messages stop. Reminders and receipts keep going out in the standard wording.",
      danger: true, confirm: "Switch off",
    }))) return;
    setBusy(true);
    try {
      await api(`/platform/tenants/${id}/messaging`, { org: false, method: "PUT", body: { off: off === "on" ? null : off, reason } });
      toast(off === "on" ? "Messages are on again" : "Messages switched off"); onSaved();
    } catch (e) { toast(errText(e), "error"); } finally { setBusy(false); }
  };
  const used = m.used_today;
  return (
    <Panel title="Message safety" subtitle="This gym sends from Gymozo's shared WhatsApp number. Checks run by themselves; this switch is for when a gym misbehaves.">
      {m.off ? <Callout tone="danger" title={m.off === "all" ? "All WhatsApp and SMS are off" : "Own-wording messages are off"}>{m.off_reason || "No reason noted."}{m.off_at ? ` Since ${fmtDate(m.off_at)}.` : ""}</Callout>
        : <Callout tone="success" title="Messages are on">{m.established ? "Established gym: higher daily limits." : m.higher_limits_from ? `New gym: lower limits until ${fmtDate(m.higher_limits_from)}.` : "New gym: lower limits until it has sent its own messages for two weeks with nothing blocked."}</Callout>}
      <div className="mt-4 grid grid-cols-3 gap-3 text-sm">
        {[["Group messages today", `${used.bulk} of ${m.bulk_per_day}`], ["Own-wording messages", `${used.messages} of ${m.messages_per_day}`], ["Blocked today", String(used.blocked)]].map(([l, v]) => (
          <div key={l} className="rounded-xl bg-slate-50 p-3"><div className="text-xs text-slate-500">{l}</div><div className="mt-0.5 font-bold adm-num">{v}</div></div>
        ))}
      </div>
      <div className="mt-3 flex items-center gap-2 text-xs text-slate-500">
        {m.rules_accepted ? <><ShieldCheck className="h-4 w-4 text-emerald-600" />Owner accepted the message rules{m.rules_accepted_at ? ` on ${fmtDate(m.rules_accepted_at)}` : ""}.</>
          : <><ShieldAlert className="h-4 w-4 text-amber-600" />Owner hasn&apos;t accepted the message rules yet, so they can&apos;t send their own wording.</>}
      </div>
      <div className="mt-5 space-y-3 border-t border-slate-100 pt-5">
        <Segmented value={off} onChange={setOff} options={[{ value: "on", label: "On" }, { value: "free_text", label: "Own wording off" }, { value: "all", label: "All off" }]} />
        {off !== "on" && <FormField label="Reason (for your records)"><TextInput value={reason} maxLength={300} onChange={(e) => setReason(e.target.value)} placeholder="e.g. members complained about spam" /></FormField>}
        <Btn variant={off === "on" ? "secondary" : "danger"} loading={busy} disabled={(m.off ?? "on") === off && reason === m.off_reason} onClick={save}>Save</Btn>
      </div>
    </Panel>
  );
}
