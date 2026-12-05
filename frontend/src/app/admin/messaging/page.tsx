"use client";
import { useState } from "react";
import { Ban, Gauge, MessageSquareWarning, Pause, Play, RefreshCw, ShieldCheck } from "lucide-react";
import { Btn, Callout, FormField, Kpi, PageSkeleton, PageTitle, Panel, Pill, TextInput, Toggle, errText, useFeedback } from "@/components/admin/kit";
import { useLoad } from "@/components/ui";
import { api, fmtDate, fmtTime } from "@/lib/api";
import { BlockList, type Block } from "../tenants/[id]/messaging";

type Limits = {
  new_gym_days: number; new_bulk_per_day: number; new_messages_per_day: number; bulk_per_day: number; messages_per_day: number;
  blocked_tries_per_day: number; recent_ended_days: number; number_share_percent: number; auto_pause: boolean; manual_pause: boolean;
};
type Overview = {
  limits: Limits; defaults: Limits; paused: string | null; rules: string[]; blocked_last_7_days: number; blocked: Block[];
  quality: { rating?: string; tier?: string; status?: string; number?: string; checked_at?: string; since?: string; error?: string };
  gyms_off: { org_id: number; name: string; off: "free_text" | "all"; reason: string; at: string | null }[];
};

const NUM_FIELDS: [keyof Limits, string, string][] = [
  ["new_bulk_per_day", "Group messages a day (new gym)", "Bulk WhatsApp/SMS sends per day"],
  ["new_messages_per_day", "Own-wording messages a day (new gym)", "Group plus reworded automatic messages"],
  ["bulk_per_day", "Group messages a day (established)", ""],
  ["messages_per_day", "Own-wording messages a day (established)", ""],
  ["new_gym_days", "Days of clean sending before higher limits", "A blocked message restarts the count"],
  ["blocked_tries_per_day", "Blocked tries before a gym is held for the day", "You get an email when it happens"],
  ["recent_ended_days", "Group messages reach members who ended up to this many days ago", "Live members always"],
  ["number_share_percent", "Most of Meta's daily limit that gym wording may use (%)", "Leaves room for reminders and receipts"],
];
const TIER: Record<string, string> = { TIER_50: "50", TIER_250: "250", TIER_1K: "1,000", TIER_2K: "2,000", TIER_10K: "10,000", TIER_100K: "1,00,000", TIER_UNLIMITED: "Unlimited" };
const ratingTone = (r?: string) => (r === "GREEN" ? "green" : r === "YELLOW" ? "amber" : r === "RED" ? "red" : "slate");

export default function MessageSafety() {
  const { toast, confirm } = useFeedback();
  const d = useLoad<Overview>(() => api("/platform/messaging", { org: false }));
  const [form, setForm] = useState<Partial<Record<keyof Limits, string>>>({});
  const [busy, setBusy] = useState<string | null>(null);
  if (!d.data) return <PageSkeleton />;
  const x = d.data;
  const q = x.quality;
  const act = async (key: string, fn: () => Promise<unknown>, ok: string) => {
    setBusy(key);
    try { await fn(); toast(ok); d.reload(); } catch (e) { toast(errText(e), "error"); } finally { setBusy(null); }
  };
  const put = (body: object) => api("/platform/messaging", { org: false, method: "PUT", body });
  const pause = async (on: boolean) => {
    if (on && !(await confirm({ title: "Pause gym-written messages for every gym?", body: "Group messages and reworded automatic messages stop for all gyms until you resume. Reminders, receipts and login codes keep going out.", danger: true, confirm: "Pause for everyone" }))) return;
    act("pause", () => put({ manual_pause: on }), on ? "Paused for every gym" : "Resumed");
  };
  const changed = Object.entries(form).filter(([k, v]) => v !== "" && Number(v) !== x.limits[k as keyof Limits]);

  return (
    <>
      <PageTitle title="Message safety" eyebrow="Shared WhatsApp number"
        subtitle="Every gym sends from Gymozo's one WhatsApp number. These checks run by themselves so one gym can't get the number limited or banned for everyone." />
      {x.paused ? <div className="mb-6"><Callout tone="danger" title="Gym-written messages are paused for every gym">{x.paused}</Callout></div>
        : <div className="mb-6"><Callout tone="success" title="Gym-written messages are going out">Content filter, daily limits and the hourly quality check are on.</Callout></div>}

      <div className="adm-stagger mb-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Kpi label="Number quality (Meta)" value={0} format={() => q.rating ?? "Not checked"} icon={<Gauge className="h-5 w-5" />}
          sub={q.checked_at ? `Checked ${fmtTime(q.checked_at)}` : "Checked every hour once WhatsApp is connected"} />
        <Kpi label="Daily limit for the number" value={0} format={() => (q.tier ? `${TIER[q.tier] ?? q.tier}` : "Unknown")} icon={<MessageSquareWarning className="h-5 w-5" />}
          sub="People Meta lets the number message a day" />
        <Kpi label="Blocked, last 7 days" value={x.blocked_last_7_days} icon={<Ban className="h-5 w-5" />} sub="Messages the filter stopped" />
        <Kpi label="Gyms switched off" value={x.gyms_off.length} icon={<ShieldCheck className="h-5 w-5" />} sub="By you, from a gym's Messages tab" />
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        <div className="space-y-6 lg:col-span-2">
          <Panel title="Blocked messages" subtitle="Newest first. The gym was told why each one couldn't be sent." pad={false}>
            <div className="pt-2"><BlockList blocks={x.blocked} showGym /></div>
          </Panel>
          <Panel title="Daily limits" subtitle="New gyms start low. Higher limits apply by themselves after two weeks of sending with nothing blocked.">
            <div className="grid gap-4 sm:grid-cols-2">
              {NUM_FIELDS.map(([k, label, help]) => (
                <FormField key={k} label={label} help={help || undefined}>
                  <TextInput type="number" min={0} value={form[k] ?? String(x.limits[k])} onChange={(e) => setForm({ ...form, [k]: e.target.value })} />
                </FormField>
              ))}
            </div>
            <div className="mt-5 flex gap-2 border-t border-slate-100 pt-5">
              <Btn disabled={!changed.length} loading={busy === "limits"} onClick={() => act("limits", () => put(Object.fromEntries(changed.map(([k, v]) => [k, Number(v)]))).then(() => setForm({})), "Limits saved")}>Save limits</Btn>
              <Btn variant="ghost" onClick={() => act("limits", () => put(Object.fromEntries(NUM_FIELDS.map(([k]) => [k, x.defaults[k]]))).then(() => setForm({})), "Back to the standard limits")}>Use standard limits</Btn>
            </div>
          </Panel>
        </div>
        <div className="space-y-6">
          <Panel title="Quality watch">
            <div className="flex flex-wrap items-center gap-2">
              <Pill tone={ratingTone(q.rating)} dot>{q.rating ?? "Not checked yet"}</Pill>
              {q.status && <Pill tone={q.status === "CONNECTED" ? "green" : "red"}>{q.status}</Pill>}
              {q.number && <span className="text-sm text-slate-500">{q.number}</span>}
            </div>
            {q.since && q.rating !== "GREEN" && <p className="mt-2 text-sm text-slate-600">Since {fmtDate(q.since)}.</p>}
            {q.error && <p className="mt-2 text-sm text-rose-700">Last check failed: {q.error}</p>}
            <div className="mt-4 flex items-center justify-between gap-3 border-t border-slate-100 pt-4">
              <div className="text-sm"><div className="font-semibold">Pause by itself</div><div className="text-slate-500">When quality turns Yellow or Red. Resumes on Green.</div></div>
              <Toggle on={x.limits.auto_pause} disabled={busy === "auto"} label="Pause by itself when quality drops" onChange={(v) => act("auto", () => put({ auto_pause: v }), v ? "Auto pause on" : "Auto pause off")} />
            </div>
            <div className="mt-4 flex flex-wrap gap-2">
              <Btn variant="secondary" size="sm" loading={busy === "check"} onClick={() => act("check", () => api("/platform/messaging/check-quality", { org: false, method: "POST" }), "Checked with Meta")}><RefreshCw className="h-4 w-4" />Check now</Btn>
              {x.limits.manual_pause
                ? <Btn size="sm" loading={busy === "pause"} onClick={() => pause(false)}><Play className="h-4 w-4" />Resume for everyone</Btn>
                : <Btn variant="danger" size="sm" loading={busy === "pause"} onClick={() => pause(true)}><Pause className="h-4 w-4" />Pause for everyone</Btn>}
            </div>
          </Panel>
          <Panel title="Gyms switched off" pad={false}>
            {x.gyms_off.length ? (
              <ul className="divide-y divide-slate-100 pt-2">
                {x.gyms_off.map((g) => (
                  <li key={g.org_id} className="px-5 py-3 text-sm">
                    <a href={`/admin/tenants/${g.org_id}?tab=messages`} className="font-semibold hover:text-brand-700">{g.name}</a>
                    <div className="text-xs text-slate-500">{g.off === "all" ? "All WhatsApp and SMS off" : "Own wording off"}{g.reason ? ` · ${g.reason}` : ""}</div>
                  </li>
                ))}
              </ul>
            ) : <p className="px-5 pb-5 pt-2 text-sm text-slate-500">None. Switch a gym off from its Messages tab.</p>}
          </Panel>
          <Panel title="Rules owners accept">
            <ol className="list-decimal space-y-1.5 pl-5 text-sm text-slate-600">{x.rules.map((r) => <li key={r}>{r}</li>)}</ol>
          </Panel>
        </div>
      </div>
    </>
  );
}
