"use client";
import { motion } from "framer-motion";
import {
  AlarmClock, Cake, CheckCircle2, ShieldAlert, ShieldCheck, Clock, Coins, Copy, Gift, HeartHandshake, Hourglass, Megaphone, MessageCircle, Pencil, Plus, Send,
  Smartphone, Sparkles, TicketPercent, UserPlus, Users, Wallet, Zap,
} from "lucide-react";
import { useEffect, useMemo, useState, type ComponentType } from "react";
import { CountUp, Stagger, StaggerItem } from "@/components/motion";
import { PageHeader } from "@/components/shell";
import { Tabs } from "@/components/tabs";
import { toast } from "@/components/toast";
import { Badge, Button, Card, Empty, ErrorBox, Field, Input, Modal, Select, Skeleton, Textarea, Toggle, cx, useLoad, useSubmit } from "@/components/ui";
import { api, fmtDate, inr } from "@/lib/api";
import { useSession } from "@/lib/session";

type TabKey = "auto" | "send" | "log" | "coupons" | "invite";

export default function Growth() {
  const { has, can } = useSession();
  const tabs = ([
    has("message_automation") && { key: "auto", label: "Automatic messages", icon: Zap },
    has("bulk_messages") && { key: "send", label: "Send a message", icon: Send },
    has("bulk_messages") && { key: "log", label: "Message log", icon: MessageCircle },
    has("coupons") && { key: "coupons", label: "Coupons", icon: TicketPercent },
    has("referrals") && { key: "invite", label: "Invite a friend", icon: HeartHandshake },
  ].filter(Boolean)) as { key: TabKey; label: string; icon: ComponentType<{ className?: string }> }[];
  const [tab, setTab] = useState<TabKey | null>(null);
  const current = tab ?? tabs[0]?.key;
  if (!tabs.length) return <Empty title="Growth tools aren't switched on yet">Ask Manima to turn on message automation, bulk messages, coupons or invite a friend for your gym.</Empty>;
  return (
    <>
      <PageHeader title="Growth" subtitle="Bring members back, fill your gym with their friends, and keep everyone renewing."
        eyebrow={<span className="inline-flex items-center gap-1.5"><Sparkles className="h-4 w-4" />Good for your members, good for your gym</span>} />
      {tabs.length > 1 && <Tabs id="growth" value={current!} onChange={setTab} tabs={tabs} />}
      {(current === "auto" || current === "send") && <MessageSafety canEdit={can("settings.write")} />}
      {current === "auto" && <Automations canEdit={can("settings.write")} />}
      {current === "send" && <SendMessage onSent={() => setTab("log")} />}
      {current === "log" && <MessageLog />}
      {current === "coupons" && <Coupons canEdit={can("plans.write")} />}
      {current === "invite" && <Invite canEdit={can("settings.write")} />}
    </>
  );
}

/* ======================= shared-number safety ======================= */
type Safety = {
  rules: string[]; rules_accepted: boolean; established: boolean; higher_limits_from: string | null; new_gym_days: number;
  bulk_per_day: number; messages_per_day: number; used_today: { bulk: number; messages: number; blocked: number };
  recent_ended_days: number; paused: string | null; off: string | null; held: string | null;
};

function MessageSafety({ canEdit }: { canEdit: boolean }) {
  const d = useLoad<Safety>(() => api("/growth/safety"));
  const [open, setOpen] = useState(false);
  const { busy, error, run } = useSubmit();
  if (!d.data) return null;
  const s = d.data;
  const accept = () => run(async () => { await api("/growth/message-rules/accept", { method: "POST" }); toast.success("Thanks. You can send messages in your own words now."); setOpen(false); d.reload(); });
  const stop = s.off ?? s.paused ?? s.held;
  return (
    <div className="mb-5 space-y-3">
      {stop && (
        <div className="flex items-start gap-3 rounded-2xl bg-rose-50 p-4 text-sm text-rose-900 ring-1 ring-rose-200">
          <ShieldAlert className="mt-0.5 h-5 w-5 shrink-0 text-rose-600" /><span>{stop}</span>
        </div>
      )}
      {!s.rules_accepted ? (
        <div className="flex flex-wrap items-center gap-3 rounded-2xl bg-amber-50 p-4 text-sm ring-1 ring-amber-200">
          <ShieldAlert className="h-5 w-5 shrink-0 text-amber-600" />
          <span className="min-w-0 flex-1 text-amber-900"><b>Read the message rules first.</b> Messages in your own words go out from Gymozo&apos;s WhatsApp number, shared with other gyms.</span>
          <Button size="sm" onClick={() => setOpen(true)}>Read the rules</Button>
        </div>
      ) : (
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 rounded-2xl bg-white px-4 py-3 text-sm text-slate-600 ring-1 ring-slate-200/70">
          <span className="inline-flex items-center gap-1.5 font-semibold text-slate-800"><ShieldCheck className="h-4 w-4 text-emerald-600" />Today</span>
          <span>Group messages <b className="text-slate-900">{s.used_today.bulk} of {s.bulk_per_day}</b></span>
          <span>Messages in your words <b className="text-slate-900">{s.used_today.messages} of {s.messages_per_day}</b></span>
          {!s.established && <span className="text-xs text-slate-500">{s.higher_limits_from ? `Higher limits from ${fmtDate(s.higher_limits_from)}` : `Limits go up after ${s.new_gym_days} days of messages with nothing blocked`}</span>}
          <button type="button" onClick={() => setOpen(true)} className="ml-auto text-xs font-semibold text-slate-500 hover:text-brand-700">Message rules</button>
        </div>
      )}
      <Modal open={open} onClose={() => setOpen(false)} title="Message rules" subtitle="Gymozo sends your WhatsApp and SMS from one number shared by many gyms. If members report messages as spam, every gym loses it.">
        <ol className="space-y-2.5">
          {s.rules.map((r, i) => (
            <li key={r} className="flex gap-3 text-sm text-slate-700"><span className="grid h-6 w-6 shrink-0 place-items-center rounded-full bg-brand-50 text-xs font-bold text-brand-700">{i + 1}</span>{r}</li>
          ))}
        </ol>
        <p className="mt-4 rounded-2xl bg-slate-50 p-3 text-xs text-slate-500">Group messages reach members with a live membership or one that ended in the last {s.recent_ended_days} days. For anyone else, use &quot;From the desk phone&quot;.</p>
        <ErrorBox error={error} />
        <div className="mt-4 flex justify-end gap-2">
          <Button variant="secondary" onClick={() => setOpen(false)}>Close</Button>
          {!s.rules_accepted && (canEdit ? <Button loading={busy} onClick={accept}><ShieldCheck className="h-4 w-4" />I agree</Button>
            : <span className="self-center text-xs text-slate-500">Ask the owner to accept these.</span>)}
        </div>
      </Modal>
    </div>
  );
}

/* ======================= automatic messages ======================= */
type Rule = { key: string; label: string; when: string; vars: string[]; default: string; has_days: boolean; has_coupon: boolean; on: boolean; text: string; days?: number[]; coupon_code?: string };
const RULE_ICON: Record<string, ComponentType<{ className?: string }>> = {
  renewal: AlarmClock, expired: Hourglass, dues: Wallet, birthday: Cake, inactive: Clock, win_back: HeartHandshake, welcome: Sparkles,
};
const SAMPLE: Record<string, string> = { name: "Ravi", gym: "your gym", plan: "Monthly", end_date: "12 Dec", amount: "1,500", days: "10" };
const fillSample = (t: string, gym: string, code?: string, days?: number[] | string) => t.replace(/\{([a-z_]+)\}/g, (m, k) => (
  k === "days" && days && String(days).split(",")[0].trim() ? String(days).split(",")[0].trim() :
  k === "gym" ? gym : k === "code" ? code ?? "" : k === "offer" ? (code ? `. Use code ${code} when you renew` : "") : SAMPLE[k] ?? m));

function Automations({ canEdit }: { canEdit: boolean }) {
  const { org } = useSession();
  const d = useLoad<{ channels: string[]; credits: number; rules: Rule[] }>(() => api("/growth/automations"));
  const [edit, setEdit] = useState<Rule | null>(null);
  const toggle = async (r: Rule, on: boolean) => {
    await api(`/growth/automations/${r.key}`, { method: "PUT", body: { on, text: r.text, days: r.days, coupon_code: r.coupon_code } });
    toast.success(on ? `${r.label} is on` : `${r.label} is off`); d.reload();
  };
  if (d.error) return <ErrorBox error={d.error} />;
  if (!d.data) return <div className="grid gap-4 md:grid-cols-2">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-40" />)}</div>;
  const ch = d.data.channels[0];
  return (
    <div className="space-y-5">
      <div className={cx("flex flex-wrap items-center gap-3 rounded-2xl p-4 text-sm ring-1", ch ? "bg-emerald-50/60 ring-emerald-100" : "bg-amber-50 ring-amber-200")}>
        <MessageCircle className={cx("h-5 w-5", ch ? "text-emerald-600" : "text-amber-600")} />
        <span className="flex-1 text-slate-700">{ch ? <>Messages go out by <b>{ch === "whatsapp" ? "WhatsApp" : ch.toUpperCase()}</b> every morning. Each message uses one credit.</>
          : <>No reminder channel is on for your gym yet. Ask Manima to switch on WhatsApp or SMS reminders.</>}</span>
        <Badge tone={d.data.credits > 50 ? "green" : "amber"}><Coins className="h-3 w-3" />{d.data.credits.toLocaleString("en-IN")} credits</Badge>
      </div>
      <Stagger className="grid gap-4 md:grid-cols-2">
        {d.data.rules.map((r) => {
          const Icon = RULE_ICON[r.key] ?? Zap;
          return (
            <StaggerItem key={r.key}>
              <div className={cx("flex h-full flex-col rounded-3xl bg-white p-5 shadow-soft ring-1 transition", r.on ? "ring-slate-200/70" : "opacity-75 ring-slate-200/50")}>
                <div className="flex items-start gap-3">
                  <span className={cx("grid h-10 w-10 shrink-0 place-items-center rounded-2xl", r.on ? "bg-brand-50 text-brand-600" : "bg-slate-100 text-slate-400")}><Icon className="h-5 w-5" /></span>
                  <div className="min-w-0 flex-1">
                    <div className="font-semibold text-slate-900">{r.label}</div>
                    <div className="text-xs text-slate-500">{r.when}{r.days?.length ? `: ${[...r.days].sort((a, b) => a - b).join(", ")} day${r.days.length === 1 && r.days[0] === 1 ? "" : "s"}` : ""}</div>
                  </div>
                  {canEdit && <Toggle checked={r.on} onChange={(v) => toggle(r, v)} />}
                </div>
                <div className="relative mt-4 flex-1 rounded-2xl rounded-tl-md bg-[#e7fbe6] p-3 text-[13px] leading-relaxed text-slate-800 shadow-[inset_0_0_0_1px_rgba(16,185,129,0.12)]">
                  {fillSample(r.text || r.default, org?.name ?? "your gym", r.coupon_code, r.days)}
                  {r.text && <span className="ml-1 text-[11px] font-semibold text-emerald-700">· your words</span>}
                </div>
                <div className="mt-3 flex items-center justify-between">
                  {r.has_coupon && r.coupon_code ? <Badge tone="orange"><TicketPercent className="h-3 w-3" />{r.coupon_code}</Badge> : <span />}
                  {canEdit && <Button size="sm" variant="ghost" onClick={() => setEdit(r)}><Pencil className="h-3.5 w-3.5" />Change</Button>}
                </div>
              </div>
            </StaggerItem>
          );
        })}
      </Stagger>
      {edit && <RuleEditor rule={edit} onClose={() => setEdit(null)} onSaved={() => { setEdit(null); d.reload(); }} />}
    </div>
  );
}

function RuleEditor({ rule, onClose, onSaved }: { rule: Rule; onClose: () => void; onSaved: () => void }) {
  const { org, has } = useSession();
  const [text, setText] = useState(rule.text || rule.default);
  const [days, setDays] = useState((rule.days ?? []).join(", "));
  const [code, setCode] = useState(rule.coupon_code ?? "");
  const coupons = useLoad<{ code: string; label: string; is_active: boolean }[]>(() => (rule.has_coupon && has("coupons") ? api("/coupons") : Promise.resolve([])));
  const { busy, error, run } = useSubmit();
  const save = () => run(async () => {
    const d = days.split(/[,\s]+/).map(Number).filter((n) => n > 0);
    await api(`/growth/automations/${rule.key}`, { method: "PUT", body: { on: rule.on, text: text.trim() === rule.default ? "" : text, days: rule.has_days ? d : undefined, coupon_code: rule.has_coupon ? code : undefined } });
    toast.success("Saved"); onSaved();
  });
  return (
    <Modal open onClose={onClose} wide title={rule.label} subtitle={rule.when}>
      <div className="grid gap-6 md:grid-cols-[1fr_260px]">
        <div className="space-y-4">
          <Field label="Message"><Textarea rows={5} value={text} maxLength={600} onChange={(e) => setText(e.target.value)} /></Field>
          <div className="flex flex-wrap gap-1.5">
            {[...rule.vars, ...(rule.key === "win_back" ? ["offer"] : [])].map((v) => (
              <button key={v} type="button" onClick={() => setText((t) => `${t}{${v}}`)} className="rounded-full bg-slate-100 px-2.5 py-1 font-mono text-xs text-slate-700 hover:bg-brand-50 hover:text-brand-700">{`{${v}}`}</button>
            ))}
            <button type="button" onClick={() => setText(rule.default)} className="ml-auto text-xs font-semibold text-slate-500 hover:text-brand-700">Use standard wording</button>
          </div>
          {rule.has_days && <Field label="Days" hint={rule.key === "renewal" ? "Days before the membership ends, e.g. 7, 3, 1" : rule.key === "win_back" ? "Days after it ended, e.g. 7, 30" : "Days without a visit"}>
            <Input value={days} onChange={(e) => setDays(e.target.value)} /></Field>}
          {rule.has_coupon && has("coupons") && <Field label="Add a coupon" optional>
            <Select value={code} onChange={(e) => setCode(e.target.value)}>
              <option value="">No coupon</option>
              {coupons.data?.filter((c) => c.is_active).map((c) => <option key={c.code} value={c.code}>{c.code} · {c.label}</option>)}
            </Select></Field>}
          <p className="text-xs text-slate-500">Your own wording goes out through a general WhatsApp/SMS message template. Until Manima has that template approved, members get the standard wording instead. Gymozo checks your wording for words, links and phone numbers that aren&apos;t allowed; on days your gym is over its limit, members get the standard wording.</p>
          <ErrorBox error={error} />
          <div className="flex justify-end gap-2"><Button variant="secondary" onClick={onClose}>Cancel</Button><Button loading={busy} onClick={save}>Save</Button></div>
        </div>
        <PhonePreview text={fillSample(text, org?.name ?? "your gym", code, days)} gym={org?.name} />
      </div>
    </Modal>
  );
}

function PhonePreview({ text, gym }: { text: string; gym?: string }) {
  return (
    <div className="mx-auto w-full max-w-[260px] rounded-[2rem] bg-ink p-2.5 shadow-lift">
      <div className="overflow-hidden rounded-[1.6rem] bg-[#efeae2]">
        <div className="flex items-center gap-2 bg-[#075e54] px-3 py-2.5 text-white">
          <span className="grid h-7 w-7 place-items-center rounded-full bg-white/20 text-xs font-bold">{(gym ?? "G").slice(0, 1)}</span>
          <span className="truncate text-sm font-semibold">{gym ?? "Your gym"}</span>
        </div>
        <div className="min-h-[220px] p-3">
          <motion.div key={text} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }}
            className="max-w-[92%] whitespace-pre-wrap rounded-xl rounded-tl-sm bg-white p-2.5 text-[12.5px] leading-snug text-slate-800 shadow-sm">
            {text}<div className="mt-1 text-right text-[10px] text-slate-400">9:00 am</div>
          </motion.div>
        </div>
      </div>
    </div>
  );
}

/* ======================= send a message ======================= */
type Preview = { count: number; reachable?: number; too_many: boolean; sample: { id: number; name: string; phone: string }[]; channels: string[]; credits: number; audiences: { key: string; label: string }[] };
const AUD_ICON: Record<string, ComponentType<{ className?: string }>> = { active: Users, expiring: AlarmClock, expired: Hourglass, inactive: Clock, dues: Wallet, birthday_month: Cake, all: Megaphone };
const AUD_SHORT: Record<string, string> = { active: "Live members", expiring: "Ending soon", expired: "Recently ended", inactive: "Not coming", dues: "Balance due", birthday_month: "Birthdays", all: "Everyone" };
const AUD_DAYS: Record<string, number> = { expiring: 7, expired: 30, inactive: 10 };

function SendMessage({ onSent }: { onSent: () => void }) {
  const { org, has } = useSession();
  const [aud, setAud] = useState("expired");
  const [days, setDays] = useState(30);
  const [text, setText] = useState("Hi {name}, we miss you at {gym}! Come back this week and get back on track 💪");
  const [couponId, setCouponId] = useState("");
  const [channel, setChannel] = useState<string>("");
  const [links, setLinks] = useState<{ member_id: number; name: string; url: string }[] | null>(null);
  const [confirm, setConfirm] = useState(false);
  const pv = useLoad<Preview>(() => api("/growth/audience", { body: { audience: aud, days } }), [aud, days]);
  const coupons = useLoad<{ id: number; code: string; label: string; is_active: boolean }[]>(() => (has("coupons") ? api("/coupons") : Promise.resolve([])));
  const { busy, error, run } = useSubmit();
  const ch = channel || pv.data?.channels[0] || "phone";
  const reach = ch === "phone" ? pv.data?.count ?? 0 : pv.data?.reachable ?? pv.data?.count ?? 0;
  const coupon = coupons.data?.find((c) => String(c.id) === couponId);
  const preview = text.replace(/\{([a-z_]+)\}/g, (m, k) => ({ name: pv.data?.sample[0]?.name.split(" ")[0] ?? "Ravi", gym: org?.name ?? "", code: coupon?.code ?? "", offer: coupon?.label ?? "" } as Record<string, string>)[k] ?? m);
  const send = () => run(async () => {
    const r = await api("/growth/campaigns", { body: { audience: aud, days, channel: ch, text, coupon_id: couponId ? Number(couponId) : undefined } });
    setConfirm(false);
    if (r.mode === "phone") setLinks(r.links);
    else { toast.success(`Queued for ${r.campaign.recipients} members`, "They go out within a few minutes."); onSent(); }
  });

  return (
    <div className="grid gap-6 lg:grid-cols-[1fr_300px]">
      <div className="space-y-6">
        <Card title="1. Who should get it?">
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
            {(pv.data?.audiences ?? Object.keys(AUD_SHORT).map((key) => ({ key, label: "" }))).map((a) => {
              const Icon = AUD_ICON[a.key] ?? Users;
              return (
                <button key={a.key} type="button" title={a.label} onClick={() => { setAud(a.key); if (AUD_DAYS[a.key]) setDays(AUD_DAYS[a.key]); }}
                  className={cx("flex flex-col items-start gap-2 rounded-2xl p-3 text-left ring-1 transition active:scale-[0.98]",
                    aud === a.key ? "bg-ink text-white ring-ink" : "bg-white text-slate-700 ring-slate-200 hover:ring-brand-300")}>
                  <Icon className={cx("h-5 w-5", aud === a.key ? "text-brand-300" : "text-brand-600")} />
                  <span className="text-sm font-semibold">{AUD_SHORT[a.key]}</span>
                </button>
              );
            })}
          </div>
          {AUD_DAYS[aud] && (
            <div className="mt-4 flex flex-wrap items-center gap-2 text-sm text-slate-600">
              {aud === "expiring" ? "Ending in the next" : aud === "expired" ? "Ended in the last" : "No visit for"}
              {[7, 15, 30, 60].map((n) => (
                <button key={n} type="button" onClick={() => setDays(n)} className={cx("rounded-full px-3 py-1 font-semibold ring-1", days === n ? "bg-brand-50 text-brand-700 ring-brand-200" : "ring-slate-200")}>{n} days</button>
              ))}
            </div>
          )}
          <div className="mt-4 flex items-center gap-3 rounded-2xl bg-slate-50 p-3">
            <span className="font-display text-3xl font-bold text-slate-900">{pv.data ? <CountUp value={pv.data.count} /> : "…"}</span>
            <div className="min-w-0 flex-1 text-sm text-slate-600">members{pv.data?.sample.length ? <> · {pv.data.sample.slice(0, 3).map((s) => s.name.split(" ")[0]).join(", ")}{pv.data.count > 3 ? " and more" : ""}</> : null}</div>
          </div>
        </Card>
        <Card title="2. What should it say?">
          <Textarea rows={4} value={text} maxLength={600} onChange={(e) => setText(e.target.value)} />
          <div className="mt-2 flex flex-wrap gap-1.5">
            {["name", "gym", ...(couponId ? ["code", "offer"] : [])].map((v) => (
              <button key={v} type="button" onClick={() => setText((t) => `${t}{${v}}`)} className="rounded-full bg-slate-100 px-2.5 py-1 font-mono text-xs text-slate-700 hover:bg-brand-50">{`{${v}}`}</button>
            ))}
            <span className="ml-auto text-xs text-slate-400">{text.length}/600</span>
          </div>
          {has("coupons") && (
            <Field label="Attach a coupon" optional>
              <Select value={couponId} onChange={(e) => setCouponId(e.target.value)}>
                <option value="">No coupon</option>
                {coupons.data?.filter((c) => c.is_active).map((c) => <option key={c.id} value={c.id}>{c.code} · {c.label}</option>)}
              </Select>
            </Field>
          )}
        </Card>
        <Card title="3. How should it go out?">
          <div className="grid gap-2 sm:grid-cols-3">
            {[...(pv.data?.channels ?? []), "phone"].map((c) => (
              <button key={c} type="button" onClick={() => setChannel(c)} className={cx("rounded-2xl p-3 text-left ring-1 transition",
                ch === c ? "bg-brand-50 ring-brand-300" : "bg-white ring-slate-200 hover:ring-brand-200")}>
                <div className="flex items-center gap-2 text-sm font-semibold text-slate-800">{c === "phone" ? <Smartphone className="h-4 w-4" /> : <MessageCircle className="h-4 w-4" />}
                  {c === "phone" ? "From the desk phone" : c === "whatsapp" ? "WhatsApp" : "SMS"}</div>
                <div className="mt-1 text-xs text-slate-500">{c === "phone" ? "Free. Tap each link to send from your WhatsApp." : `Automatic. ${pv.data?.reachable ?? pv.data?.count ?? 0} credits (you have ${pv.data?.credits ?? 0}).`}</div>
              </button>
            ))}
          </div>
          {ch !== "phone" && pv.data && reach < pv.data.count && (
            <p className="mt-3 rounded-xl bg-slate-50 px-3 py-2 text-xs text-slate-600">{pv.data.count - reach} of these members haven&apos;t had a live membership lately, so they&apos;re left out of WhatsApp/SMS. Reach them from the desk phone.</p>
          )}
          <ErrorBox error={error} />
          <Button className="mt-4 w-full" size="lg" disabled={!reach || text.trim().length < 5} loading={busy}
            onClick={() => (ch === "phone" ? send() : setConfirm(true))}><Send className="h-4 w-4" />{ch === "phone" ? "Get WhatsApp links" : `Send to ${reach} members`}</Button>
        </Card>
      </div>
      <div className="lg:sticky lg:top-6 lg:self-start"><PhonePreview text={preview} gym={org?.name} /></div>

      <Modal open={confirm} onClose={() => setConfirm(false)} title={`Send to ${reach} members?`} subtitle={`By ${ch === "whatsapp" ? "WhatsApp" : "SMS"}. This uses ${reach} message credits and can't be undone.`}>
        <p className="rounded-2xl bg-slate-50 p-3 text-sm text-slate-700">{preview}</p>
        <ErrorBox error={error} />
        <div className="mt-4 flex justify-end gap-2"><Button variant="secondary" onClick={() => setConfirm(false)}>Cancel</Button><Button loading={busy} onClick={send}><Send className="h-4 w-4" />Send now</Button></div>
      </Modal>
      <Modal open={!!links} onClose={() => setLinks(null)} wide title="Send from your phone" subtitle="Tap each name to open WhatsApp with the message ready. Ticked names are done.">
        <LinkList links={links ?? []} />
      </Modal>
    </div>
  );
}

function LinkList({ links }: { links: { member_id: number; name: string; url: string }[] }) {
  const [done, setDone] = useState<Set<number>>(new Set());
  return (
    <div>
      <div className="mb-3 h-1.5 overflow-hidden rounded-full bg-slate-100"><motion.div className="h-full bg-emerald-500" animate={{ width: `${(100 * done.size) / Math.max(1, links.length)}%` }} /></div>
      <ul className="grid max-h-[55vh] gap-2 overflow-auto sm:grid-cols-2">
        {links.map((l) => (
          <li key={l.member_id}>
            <a href={l.url} target="_blank" rel="noreferrer" onClick={() => setDone((s) => new Set(s).add(l.member_id))}
              className={cx("flex items-center gap-2 rounded-xl px-3 py-2.5 text-sm font-medium ring-1 transition", done.has(l.member_id) ? "bg-emerald-50 text-emerald-800 ring-emerald-200" : "bg-white text-slate-800 ring-slate-200 hover:ring-emerald-300")}>
              {done.has(l.member_id) ? <CheckCircle2 className="h-4 w-4 text-emerald-600" /> : <MessageCircle className="h-4 w-4 text-emerald-600" />}{l.name}
            </a>
          </li>
        ))}
      </ul>
      <p className="mt-3 text-xs text-slate-500">{done.size} of {links.length} sent</p>
    </div>
  );
}

/* ======================= message log ======================= */
type LogItem = { id: number; at: string; channel: string; status: string; error: string; kind: string; member: string | null; recipient: string; text: string; campaign_id: number | null };
type Campaign = { id: number; audience_label: string; channel: string; text: string; recipients: number; created_at: string; stats: Record<string, number> };
const STATUS_TONE: Record<string, "green" | "red" | "amber" | "blue"> = { sent: "green", failed: "red", skipped: "amber", queued: "blue" };

function MessageLog() {
  const [status, setStatus] = useState("");
  const [items, setItems] = useState<LogItem[]>([]);
  const [next, setNext] = useState<number | null>(null);
  const [month, setMonth] = useState<Record<string, number> | null>(null);
  const [credits, setCredits] = useState(0);
  const [err, setErr] = useState<unknown>(null);
  const camps = useLoad<Campaign[]>(() => api("/growth/campaigns"));
  const load = async (before?: number) => {
    try {
      const q = new URLSearchParams({ limit: "40" }); if (status) q.set("status", status); if (before) q.set("before_id", String(before));
      const r = await api(`/growth/log?${q}`);
      setItems((c) => (before ? [...c, ...r.items] : r.items)); setNext(r.next_before_id); setMonth(r.last_30_days); setCredits(r.credits);
    } catch (e) { setErr(e); }
  };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { load(); }, [status]);
  return (
    <div className="space-y-6">
      <Stagger className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {[["Sent", month?.sent, "bg-emerald-50 text-emerald-600", CheckCircle2], ["Waiting", month?.queued, "bg-blue-50 text-blue-600", Clock],
          ["Not sent", (month?.failed ?? 0) + (month?.skipped ?? 0), "bg-amber-50 text-amber-700", AlarmClock], ["Credits left", credits, "bg-brand-50 text-brand-600", Coins]].map(([l, v, tone, Icon]) => {
          const I = Icon as ComponentType<{ className?: string }>;
          return (
            <StaggerItem key={l as string}><div className="rounded-3xl bg-white p-4 shadow-soft ring-1 ring-slate-200/70">
              <div className="flex items-center justify-between text-sm text-slate-500">{l as string}<span className={cx("grid h-8 w-8 place-items-center rounded-xl", tone as string)}><I className="h-4 w-4" /></span></div>
              <div className="mt-2 font-display text-2xl font-bold">{month ? <CountUp value={Number(v ?? 0)} /> : "…"}</div>
              {l !== "Credits left" && <div className="text-xs text-slate-400">last 30 days</div>}
            </div></StaggerItem>
          );
        })}
      </Stagger>
      {!!camps.data?.length && (
        <Card title="Group messages">
          <ul className="divide-y divide-slate-100">
            {camps.data.slice(0, 5).map((c) => (
              <li key={c.id} className="flex flex-wrap items-center gap-3 py-3 text-sm">
                <span className="grid h-9 w-9 place-items-center rounded-xl bg-brand-50 text-brand-600"><Megaphone className="h-4 w-4" /></span>
                <div className="min-w-0 flex-1"><div className="truncate font-medium text-slate-800">{c.text}</div>
                  <div className="text-xs text-slate-500">{c.audience_label} · {c.recipients} members · {fmtDate(c.created_at)}</div></div>
                <div className="flex gap-1.5">{(["sent", "queued", "failed", "skipped"] as const).filter((s) => c.stats[s]).map((s) => <Badge key={s} tone={STATUS_TONE[s]}>{c.stats[s]} {s}</Badge>)}</div>
              </li>
            ))}
          </ul>
        </Card>
      )}
      <Card title="Every message" action={
        <Select aria-label="Status" className="!w-auto" value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="">All</option><option value="sent">Sent</option><option value="queued">Waiting</option><option value="failed">Failed</option><option value="skipped">Not sent</option>
        </Select>}>
        <ErrorBox error={err} />
        {!items.length ? <Empty title="No messages yet">Automatic reminders and group messages will show here with their delivery status.</Empty> : (
          <ul className="divide-y divide-slate-100">
            {items.map((i) => (
              <li key={i.id} className="flex gap-3 py-3 text-sm">
                <span className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-emerald-50 text-emerald-600"><MessageCircle className="h-4 w-4" /></span>
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2"><b className="font-semibold text-slate-800">{i.member ?? i.recipient}</b><span className="text-xs text-slate-400">{i.kind} · {i.channel}</span></div>
                  <div className="line-clamp-2 text-slate-600">{i.text}</div>
                  {i.error && i.status !== "sent" && <div className="text-xs text-amber-700">{i.error}</div>}
                </div>
                <div className="shrink-0 text-right"><Badge tone={STATUS_TONE[i.status] ?? "slate"}>{i.status === "skipped" ? "not sent" : i.status === "queued" ? "waiting" : i.status}</Badge>
                  <div className="mt-1 text-[11px] text-slate-400">{new Date(i.at).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}</div></div>
              </li>
            ))}
          </ul>
        )}
        {next && <div className="mt-3 text-center"><Button variant="secondary" size="sm" onClick={() => load(next)}>Show older</Button></div>}
      </Card>
    </div>
  );
}

/* ======================= coupons ======================= */
type Coupon = { id: number; code: string; description: string; kind: "percent" | "flat"; value: number; label: string; valid_from: string | null; valid_to: string | null; max_uses: number | null; used_count: number; once_per_member: boolean; plan_ids: number[] | null; show_in_app: boolean; is_active: boolean; discount_given: number };

function Coupons({ canEdit }: { canEdit: boolean }) {
  const list = useLoad<Coupon[]>(() => api("/coupons"));
  const [edit, setEdit] = useState<Coupon | "new" | null>(null);
  const today = new Date().toISOString().slice(0, 10);
  const state = (c: Coupon) => !c.is_active ? ["Paused", "slate"] : c.valid_to && c.valid_to < today ? ["Expired", "slate"]
    : c.max_uses != null && c.used_count >= c.max_uses ? ["Used up", "slate"] : c.valid_from && c.valid_from > today ? ["Starts soon", "blue"] : ["Live", "green"];
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-slate-500">Type a code at the desk when selling a membership. Offers marked &quot;in app&quot; appear in your members&apos; app.</p>
        {canEdit && <Button onClick={() => setEdit("new")}><Plus className="h-4 w-4" />New coupon</Button>}
      </div>
      {!list.data ? <Skeleton className="h-40" /> : !list.data.length ? (
        <Empty title="No coupons yet" icon={TicketPercent}>Create a festival offer, a win-back discount or a corporate code.</Empty>
      ) : (
        <Stagger className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {list.data.map((c) => {
            const [label, tone] = state(c);
            return (
              <StaggerItem key={c.id}>
                <button type="button" disabled={!canEdit} onClick={() => setEdit(c)} className="group relative block h-full w-full overflow-hidden rounded-3xl bg-white text-left shadow-soft ring-1 ring-slate-200/70 transition hover:shadow-lift">
                  <div className="flex items-stretch">
                    <div className="flex w-28 shrink-0 flex-col items-center justify-center bg-gradient-to-br from-brand-500 to-brand-700 p-4 text-white">
                      <div className="font-display text-2xl font-bold leading-none">{c.kind === "percent" ? `${Number(c.value)}%` : inr(c.value)}</div>
                      <div className="mt-1 text-[11px] font-semibold uppercase tracking-wider text-white/80">off</div>
                    </div>
                    <div className="relative min-w-0 flex-1 border-l-2 border-dashed border-slate-200 p-4">
                      <span className="absolute -left-[9px] -top-2 h-4 w-4 rounded-full bg-slate-50" /><span className="absolute -bottom-2 -left-[9px] h-4 w-4 rounded-full bg-slate-50" />
                      <div className="flex items-center gap-2"><span className="truncate font-mono text-base font-bold tracking-wider text-slate-900">{c.code}</span><Badge tone={tone as "green"}>{label}</Badge></div>
                      {c.description && <div className="mt-0.5 truncate text-xs text-slate-500">{c.description}</div>}
                      <div className="mt-2 flex flex-wrap gap-x-3 gap-y-1 text-xs text-slate-500">
                        <span>Used {c.used_count}{c.max_uses ? `/${c.max_uses}` : ""}</span>
                        {Number(c.discount_given) > 0 && <span>Saved members {inr(c.discount_given)}</span>}
                        {c.valid_to && <span>Till {fmtDate(c.valid_to)}</span>}
                        {c.show_in_app && <span className="font-semibold text-brand-700">In app</span>}
                      </div>
                    </div>
                  </div>
                </button>
              </StaggerItem>
            );
          })}
        </Stagger>
      )}
      {edit && <CouponEditor coupon={edit === "new" ? null : edit} onClose={() => setEdit(null)} onSaved={() => { setEdit(null); list.reload(); }} />}
    </div>
  );
}

function CouponEditor({ coupon, onClose, onSaved }: { coupon: Coupon | null; onClose: () => void; onSaved: () => void }) {
  const plans = useLoad<{ id: number; name: string }[]>(() => api("/membership-plans"));
  const [f, setF] = useState({
    code: coupon?.code ?? "", description: coupon?.description ?? "", kind: coupon?.kind ?? "percent", value: String(coupon?.value ?? "10"),
    valid_from: coupon?.valid_from ?? "", valid_to: coupon?.valid_to ?? "", max_uses: coupon?.max_uses ? String(coupon.max_uses) : "",
    once_per_member: coupon?.once_per_member ?? true, show_in_app: coupon?.show_in_app ?? false, is_active: coupon?.is_active ?? true,
    plan_ids: coupon?.plan_ids ?? [] as number[],
  });
  const { busy, error, run } = useSubmit();
  const save = () => run(async () => {
    const body = { ...f, value: Number(f.value), max_uses: f.max_uses ? Number(f.max_uses) : null, valid_from: f.valid_from || null, valid_to: f.valid_to || null, plan_ids: f.plan_ids.length ? f.plan_ids : null };
    await api(coupon ? `/coupons/${coupon.id}` : "/coupons", { method: coupon ? "PUT" : "POST", body });
    toast.success(coupon ? "Coupon saved" : `Coupon ${f.code.toUpperCase()} created`); onSaved();
  });
  return (
    <Modal open onClose={onClose} wide title={coupon ? `Coupon ${coupon.code}` : "New coupon"}>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Code"><Input className="font-mono uppercase" value={f.code} disabled={!!coupon} maxLength={20} placeholder="DIWALI20" onChange={(e) => setF({ ...f, code: e.target.value.toUpperCase() })} /></Field>
        <Field label="Description" optional><Input value={f.description} maxLength={200} placeholder="Diwali offer" onChange={(e) => setF({ ...f, description: e.target.value })} /></Field>
        <Field label="Discount">
          <div className="flex gap-2">
            <Select className="!w-28" value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value as "percent" })}><option value="percent">%</option><option value="flat">₹</option></Select>
            <Input type="number" min={1} value={f.value} onChange={(e) => setF({ ...f, value: e.target.value })} />
          </div>
        </Field>
        <Field label="Total uses" optional hint="Blank = no limit"><Input type="number" min={1} value={f.max_uses} onChange={(e) => setF({ ...f, max_uses: e.target.value })} /></Field>
        <Field label="Starts" optional><Input type="date" value={f.valid_from} onChange={(e) => setF({ ...f, valid_from: e.target.value })} /></Field>
        <Field label="Ends" optional><Input type="date" value={f.valid_to} onChange={(e) => setF({ ...f, valid_to: e.target.value })} /></Field>
        <div className="sm:col-span-2">
          <div className="mb-1.5 text-sm font-medium text-slate-700">Plans <span className="font-normal text-slate-400">(none ticked = every plan)</span></div>
          <div className="flex flex-wrap gap-1.5">
            {plans.data?.map((p) => {
              const on = f.plan_ids.includes(p.id);
              return <button key={p.id} type="button" onClick={() => setF({ ...f, plan_ids: on ? f.plan_ids.filter((x) => x !== p.id) : [...f.plan_ids, p.id] })}
                className={cx("rounded-full px-3 py-1.5 text-sm font-medium ring-1", on ? "bg-brand-600 text-white ring-brand-600" : "ring-slate-200 text-slate-600")}>{p.name}</button>;
            })}
          </div>
        </div>
        <div className="space-y-3 sm:col-span-2">
          <Toggle checked={f.once_per_member} onChange={(v) => setF({ ...f, once_per_member: v })} label="Once per member" />
          <Toggle checked={f.show_in_app} onChange={(v) => setF({ ...f, show_in_app: v })} label="Show as an offer in the member app" />
          {coupon && <Toggle checked={f.is_active} onChange={(v) => setF({ ...f, is_active: v })} label="Active" />}
        </div>
        <div className="space-y-3 sm:col-span-2"><ErrorBox error={error} /><Button className="w-full" loading={busy} onClick={save}>{coupon ? "Save" : "Create coupon"}</Button></div>
      </div>
    </Modal>
  );
}

/* ======================= invite a friend ======================= */
type Ref = { settings: { reward_days: number; friend_offer: string }; invited: number; joined: number; days_given: number;
  top: { member_id: number; name: string; friends: number }[]; rewards: { id: number; at: string; referrer: string; friend: string; days: number; status: string }[] };

function Invite({ canEdit }: { canEdit: boolean }) {
  const d = useLoad<Ref>(() => api("/referrals"));
  const [s, setS] = useState<{ reward_days: string; friend_offer: string } | null>(null);
  const { busy, error, run } = useSubmit();
  useEffect(() => { if (d.data && !s) setS({ reward_days: String(d.data.settings.reward_days), friend_offer: d.data.settings.friend_offer }); }, [d.data, s]);
  const conv = useMemo(() => (d.data?.invited ? Math.round((100 * d.data.joined) / d.data.invited) : 0), [d.data]);
  if (!d.data || !s) return <Skeleton className="h-60" />;
  return (
    <div className="grid gap-6 lg:grid-cols-[1fr_340px]">
      <div className="space-y-6">
        <Stagger className="grid grid-cols-3 gap-3">
          {[["Friends invited", d.data.invited, UserPlus], ["Joined", d.data.joined, CheckCircle2], ["Free days given", d.data.days_given, Gift]].map(([l, v, I]) => {
            const Icon = I as ComponentType<{ className?: string }>;
            return <StaggerItem key={l as string}><div className="rounded-3xl bg-white p-4 shadow-soft ring-1 ring-slate-200/70">
              <Icon className="h-5 w-5 text-brand-600" /><div className="mt-2 font-display text-2xl font-bold"><CountUp value={Number(v)} /></div><div className="text-xs text-slate-500">{l as string}</div></div></StaggerItem>;
          })}
        </Stagger>
        <Card title="Friends who joined" subtitle={d.data.invited ? `${conv}% of invited friends joined` : "Members share their link from the member app"}>
          {!d.data.rewards.length ? <Empty title="No one yet" icon={HeartHandshake}>When a friend enquires with a member&apos;s link and you make them a member from the enquiry, the reward is added here automatically.</Empty> : (
            <ul className="divide-y divide-slate-100">
              {d.data.rewards.map((r) => (
                <li key={r.id} className="flex items-center gap-3 py-3 text-sm">
                  <span className="grid h-9 w-9 place-items-center rounded-xl bg-emerald-50 text-emerald-600"><Gift className="h-4 w-4" /></span>
                  <div className="min-w-0 flex-1"><b className="font-semibold">{r.friend}</b> joined, invited by <b className="font-semibold">{r.referrer}</b><div className="text-xs text-slate-500">{fmtDate(r.at)}</div></div>
                  {r.status === "given" ? <Badge tone="green">+{r.days} days</Badge> : <Badge tone="amber">No live membership to add days to</Badge>}
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
      <div className="space-y-6">
        <Card title="Rewards" subtitle="Members see this in their app">
          <div className="space-y-4">
            <Field label="Free days for the member" hint="Added to their membership when the friend joins">
              <Input type="number" min={0} max={90} value={s.reward_days} disabled={!canEdit} onChange={(e) => setS({ ...s, reward_days: e.target.value })} /></Field>
            <Field label="What the friend gets" optional><Input value={s.friend_offer} maxLength={120} disabled={!canEdit} placeholder="Free trial session" onChange={(e) => setS({ ...s, friend_offer: e.target.value })} /></Field>
            <ErrorBox error={error} />
            {canEdit && <Button className="w-full" loading={busy} onClick={() => run(async () => { await api("/referrals/settings", { method: "PUT", body: { reward_days: Number(s.reward_days), friend_offer: s.friend_offer } }); toast.success("Rewards saved"); d.reload(); })}>Save</Button>}
          </div>
        </Card>
        {!!d.data.top.length && (
          <Card title="Top inviters">
            <ol className="space-y-2">{d.data.top.map((t, i) => (
              <li key={t.member_id} className="flex items-center gap-3 text-sm"><span className={cx("grid h-7 w-7 place-items-center rounded-full text-xs font-bold", i === 0 ? "bg-brand-500 text-white" : "bg-slate-100 text-slate-600")}>{i + 1}</span>
                <span className="flex-1 font-medium">{t.name}</span><span className="text-slate-500">{t.friends} friend{t.friends === 1 ? "" : "s"}</span></li>))}</ol>
          </Card>
        )}
        <p className="flex items-start gap-2 text-xs text-slate-500"><Copy className="mt-0.5 h-3.5 w-3.5 shrink-0" />Each member&apos;s link opens your enquiry form with their name on it. Their friend shows up on the Enquiries board marked &quot;Referral&quot;.</p>
      </div>
    </div>
  );
}
