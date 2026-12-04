"use client";
import { AnimatePresence, motion } from "framer-motion";
import {
  AlarmClock, CalendarClock, Check, Copy, Download, ExternalLink, Footprints, Globe, MessageCircle, NotebookPen, Phone, PhoneCall,
  Plus, Sparkles, Target, Timer, Upload, UserCheck, UserPlus, X,
} from "lucide-react";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";
import { AddMember } from "./members";
import { CountUp, Stagger, StaggerItem } from "./motion";
import { PageHeader } from "./shell";
import { toast } from "./toast";
import { Badge, Button, Card, Empty, ErrorBox, Field, Input, Modal, Select, Skeleton, Textarea, cx, useLoad, useSubmit } from "./ui";
import { api, fmtDate, openAuthed, upload } from "@/lib/api";
import { useSession } from "@/lib/session";

export type BoardLead = {
  id: number; full_name: string; phone: string; interest: string; source: string; status: string; follow_up_on: string | null;
  created_at: string; assigned_to: number | null; assigned_name: string | null; lost_reason: string | null; last_contacted_at: string | null;
  contact_count: number; bucket: "overdue" | "today" | "upcoming" | "none" | "closed"; age_days: number; notes: string;
};
type Board = {
  today: string; open: BoardLead[]; closed: BoardLead[]; counts: Record<string, number>;
  stats: { enquiries: number; converted: number; lost: number; conversion_pct: number; median_hours_to_first_contact: number | null; never_contacted: number };
  by_source: { source: string; enquiries: number; converted: number; lost: number; conversion_pct: number }[];
  lost_reasons: { reason: string; count: number }[]; staff: { user_id: number; name: string }[]; lost_reason_options: string[];
};
type Note = { id: number; kind: string; text: string; at: string; who: string };

const STAGES = [
  { key: "new", label: "New", tone: "bg-brand-500" },
  { key: "contacted", label: "Contacted", tone: "bg-blue-500" },
  { key: "trial", label: "Trial", tone: "bg-violet-500" },
] as const;
const SOURCE_LABEL: Record<string, string> = { qr: "Poster QR", walk_in: "Walk-in", website: "Website", instagram: "Instagram", referral: "Referral", ads: "Ads", other: "Other" };
const KINDS = [
  { key: "call", label: "Called", icon: PhoneCall },
  { key: "whatsapp", label: "WhatsApp", icon: MessageCircle },
  { key: "visit", label: "Visited", icon: Footprints },
  { key: "trial", label: "Trial done", icon: Sparkles },
  { key: "note", label: "Note", icon: NotebookPen },
] as const;
type View = "due" | "open" | "mine" | "closed";

const plusDays = (n: number) => { const d = new Date(); d.setDate(d.getDate() + n); return d.toISOString().slice(0, 10); };
const first = (n: string) => n.split(" ")[0];
const waLink = (phone: string, text: string) => `https://wa.me/91${phone.slice(-10)}?text=${encodeURIComponent(text)}`;

function BucketChip({ l }: { l: BoardLead }) {
  if (l.bucket === "overdue") return <span className="inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-full bg-red-50 px-2 py-0.5 text-[11px] font-semibold text-red-700" title={`Was due ${fmtDate(l.follow_up_on)}`}><AlarmClock className="h-3 w-3" />Overdue</span>;
  if (l.bucket === "today") return <span className="inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-full bg-brand-50 px-2 py-0.5 text-[11px] font-semibold text-brand-700"><CalendarClock className="h-3 w-3" />Call today</span>;
  if (l.bucket === "upcoming") return <span className="inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-semibold text-slate-600"><CalendarClock className="h-3 w-3" />{fmtDate(l.follow_up_on).slice(0, 6)}</span>;
  return null;
}

export function LeadsBoard() {
  const { org, can } = useSession();
  const router = useRouter();
  const [view, setView] = useState<View>("due");
  const b = useLoad<Board>(() => api("/leads/board"));
  const [open, setOpen] = useState<BoardLead | null>(null);
  const [adding, setAdding] = useState(false);
  const [importing, setImporting] = useState(false);
  const [webForm, setWebForm] = useState(false);
  const [convert, setConvert] = useState<BoardLead | null>(null);
  const me = useSession().me;

  const list = useMemo(() => {
    const d = b.data;
    if (!d) return [];
    if (view === "closed") return d.closed;
    if (view === "due") return d.open.filter((l) => l.bucket === "overdue" || l.bucket === "today");
    if (view === "mine") return d.open.filter((l) => l.assigned_to === me?.id);
    return d.open;
  }, [b.data, view, me?.id]);

  const gym = org?.name ?? "our gym";
  const hello = (l: BoardLead) => `Hi ${first(l.full_name)}, this is ${first(me?.full_name ?? "")} from ${gym}. Thanks for your interest${l.interest ? ` in ${l.interest.split(" · ")[0].toLowerCase()}` : ""}! When would you like to come in for a free trial?`;

  const quickLog = async (l: BoardLead, kind: string) => {
    await api(`/leads/${l.id}/notes`, { body: { kind } });
    b.reload();
  };

  const d = b.data;
  const hrs = d?.stats.median_hours_to_first_contact ?? 0;
  return (
    <>
      <PageHeader title="Enquiries" subtitle="Every walk-in, call and website enquiry in one place, with who to follow up today."
        action={<>
          <Button variant="secondary" onClick={() => setWebForm(true)}><Globe className="h-4 w-4" />Website form</Button>
          <Button variant="secondary" onClick={() => setImporting(true)}><Upload className="h-4 w-4" />Import</Button>
          {can("reports.read") && <Button variant="secondary" onClick={() => openAuthed("/exports/leads.xlsx", "enquiries.xlsx")}><Download className="h-4 w-4" />Excel</Button>}
          <Button onClick={() => setAdding(true)}><Plus className="h-4 w-4" />Add enquiry</Button>
        </>} />

      {!d ? (b.error ? <ErrorBox error={b.error} /> : <div className="grid gap-4 sm:grid-cols-4">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-28" />)}</div>) : (
        <div className="space-y-6">
          <Stagger className="grid grid-cols-2 gap-3 lg:grid-cols-4 lg:gap-4">
            {[
              { label: "Follow up today", v: d.counts.today + d.counts.overdue, hint: d.counts.overdue ? `${d.counts.overdue} overdue` : "All on time", icon: CalendarClock, tone: d.counts.overdue ? "bg-red-50 text-red-600" : "bg-brand-50 text-brand-600" },
              { label: "Not called yet", v: d.stats.never_contacted, hint: "Call new enquiries within the hour", icon: Phone, tone: "bg-amber-50 text-amber-700" },
              { label: "Joined (90 days)", v: d.stats.conversion_pct, suffix: "%", hint: `${d.stats.converted} of ${d.stats.enquiries} enquiries`, icon: Target, tone: "bg-emerald-50 text-emerald-600" },
              { label: "First call after", v: hrs > 48 ? Math.round(hrs / 24) : hrs, suffix: hrs > 48 ? " days" : " h", hint: d.stats.median_hours_to_first_contact == null ? "No calls logged yet" : "Typical time to first contact", icon: Timer, tone: "bg-blue-50 text-blue-600" },
            ].map((t) => (
              <StaggerItem key={t.label}>
                <div className="h-full rounded-3xl bg-white p-4 shadow-soft ring-1 ring-slate-200/70 sm:p-5">
                  <div className="flex items-center justify-between gap-2 text-sm font-medium text-slate-500">{t.label}
                    <span className={cx("grid h-9 w-9 shrink-0 place-items-center rounded-xl", t.tone)}><t.icon className="h-4 w-4" /></span></div>
                  <div className="mt-2 font-display text-3xl font-bold tracking-tight text-slate-900"><CountUp value={t.v} />{t.suffix}</div>
                  <div className="mt-0.5 text-xs text-slate-500">{t.hint}</div>
                </div>
              </StaggerItem>
            ))}
          </Stagger>

          <div className="flex flex-wrap gap-1 rounded-2xl bg-white p-1 shadow-soft ring-1 ring-slate-200/70 sm:inline-flex">
            {([["due", "To call today", d.counts.today + d.counts.overdue], ["open", "All open", d.open.length],
              ["mine", "Mine", d.open.filter((l) => l.assigned_to === me?.id).length], ["closed", "Joined & lost", d.closed.length]] as const).map(([k, label, n]) => (
              <button key={k} onClick={() => setView(k)} className={cx("relative inline-flex items-center gap-2 rounded-xl px-4 py-2 text-sm font-semibold transition-colors",
                view === k ? "text-white" : "text-slate-600 hover:bg-brand-50 hover:text-brand-700")}>
                {view === k && <motion.span layoutId="lead-view" className="absolute inset-0 rounded-xl bg-ink" transition={{ type: "spring", stiffness: 500, damping: 38 }} />}
                <span className="relative">{label}</span>
                <span className={cx("relative rounded-full px-1.5 text-xs", view === k ? "bg-white/20" : "bg-slate-100")}>{n}</span>
              </button>
            ))}
          </div>

          <div className="grid gap-6 xl:grid-cols-[1fr_300px]">
            <div>
              {list.length === 0 ? (
                <Empty title={view === "due" ? "Nobody to call today" : "No enquiries here"} icon={UserCheck}>
                  {view === "due" ? "You're all caught up. New enquiries from your poster QR and website form land here." : "Add an enquiry or share your website form."}
                </Empty>
              ) : view === "closed" ? (
                <Card className="!p-0"><ul className="divide-y divide-slate-100">
                  {list.map((l) => (
                    <li key={l.id}><button onClick={() => setOpen(l)} className="flex w-full items-center gap-3 px-5 py-3 text-left hover:bg-slate-50">
                      <span className={cx("grid h-9 w-9 place-items-center rounded-xl", l.status === "converted" ? "bg-emerald-50 text-emerald-600" : "bg-slate-100 text-slate-500")}>
                        {l.status === "converted" ? <Check className="h-4 w-4" /> : <X className="h-4 w-4" />}</span>
                      <div className="min-w-0 flex-1"><div className="truncate font-medium">{l.full_name}</div>
                        <div className="text-xs text-slate-500">{SOURCE_LABEL[l.source] ?? l.source}{l.lost_reason ? ` · ${l.lost_reason}` : ""}</div></div>
                      <Badge tone={l.status === "converted" ? "green" : "slate"}>{l.status === "converted" ? "Joined" : "Lost"}</Badge>
                    </button></li>
                  ))}
                </ul></Card>
              ) : (
                <div className="grid gap-4 md:grid-cols-3">
                  {STAGES.map((s) => {
                    const col = list.filter((l) => l.status === s.key);
                    return (
                      <div key={s.key} className="min-w-0 rounded-3xl bg-slate-50/80 p-3 ring-1 ring-slate-200/60">
                        <div className="mb-3 flex items-center gap-2 px-1 text-sm font-semibold text-slate-700">
                          <span className={cx("h-2 w-2 rounded-full", s.tone)} />{s.label}<span className="text-slate-400">{col.length}</span></div>
                        <div className="space-y-2.5">
                          <AnimatePresence initial={false}>
                            {col.map((l) => (
                              <motion.div key={l.id} layout initial={{ opacity: 0, scale: 0.97 }} animate={{ opacity: 1, scale: 1 }} exit={{ opacity: 0, scale: 0.97 }}
                                className="group rounded-2xl bg-white p-3.5 shadow-soft ring-1 ring-slate-200/70 transition-shadow hover:shadow-lift">
                                <button onClick={() => setOpen(l)} className="block w-full text-left">
                                  <div className="flex items-start justify-between gap-2">
                                    <div className="min-w-0 font-semibold text-slate-900">{l.full_name}</div>
                                    <BucketChip l={l} />
                                  </div>
                                  {l.interest && <div className="mt-1 line-clamp-2 text-xs text-slate-500">{l.interest}</div>}
                                  <div className="mt-2 flex flex-wrap items-center gap-1.5 text-[11px] text-slate-500">
                                    <span className="rounded-full bg-slate-100 px-2 py-0.5 font-medium">{SOURCE_LABEL[l.source] ?? l.source}</span>
                                    <span>{l.age_days === 0 ? "today" : `${l.age_days}d ago`}</span>
                                    {l.contact_count > 0 && <span>· {l.contact_count} contact{l.contact_count === 1 ? "" : "s"}</span>}
                                    {l.assigned_name && <span className="ml-auto inline-flex items-center gap-1"><span className="grid h-5 w-5 place-items-center rounded-full bg-brand-100 text-[10px] font-bold text-brand-700">{l.assigned_name[0]}</span>{first(l.assigned_name)}</span>}
                                  </div>
                                </button>
                                <div className="mt-3 flex gap-1.5">
                                  <a href={`tel:${l.phone}`} onClick={() => quickLog(l, "call")} className="inline-flex h-8 flex-1 items-center justify-center gap-1 rounded-lg bg-slate-100 text-xs font-semibold text-slate-700 transition hover:bg-slate-200"><Phone className="h-3.5 w-3.5" />Call</a>
                                  <a href={waLink(l.phone, hello(l))} target="_blank" rel="noreferrer" onClick={() => quickLog(l, "whatsapp")} className="inline-flex h-8 flex-1 items-center justify-center gap-1 rounded-lg bg-emerald-50 text-xs font-semibold text-emerald-700 transition hover:bg-emerald-100"><MessageCircle className="h-3.5 w-3.5" />WhatsApp</a>
                                  <button onClick={() => setConvert(l)} className="inline-flex h-8 flex-1 items-center justify-center gap-1 rounded-lg bg-brand-600 text-xs font-semibold text-white transition hover:bg-brand-700"><UserPlus className="h-3.5 w-3.5" />Join</button>
                                </div>
                              </motion.div>
                            ))}
                          </AnimatePresence>
                          {col.length === 0 && <div className="rounded-2xl border border-dashed border-slate-200 p-4 text-center text-xs text-slate-400">Nobody here</div>}
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
            <div className="space-y-4">
              <Card title="Where joiners come from" subtitle="Last 90 days">
                {d.by_source.length === 0 ? <p className="text-sm text-slate-500">No enquiries in the last 90 days.</p> : (
                  <ul className="space-y-3">
                    {d.by_source.map((s) => (
                      <li key={s.source}>
                        <div className="flex items-center justify-between text-sm"><span className="font-medium text-slate-700">{SOURCE_LABEL[s.source] ?? s.source}</span>
                          <span className="text-slate-500">{s.converted}/{s.enquiries} · <b className="text-slate-800">{s.conversion_pct}%</b></span></div>
                        <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-slate-100">
                          <motion.div className="h-full rounded-full bg-gradient-to-r from-emerald-400 to-emerald-600" initial={{ width: 0 }} animate={{ width: `${s.conversion_pct}%` }} transition={{ duration: 0.8, ease: [0.22, 1, 0.36, 1] }} />
                        </div>
                      </li>
                    ))}
                  </ul>
                )}
              </Card>
              {d.lost_reasons.length > 0 && (
                <Card title="Why people didn't join">
                  <ul className="space-y-2 text-sm">{d.lost_reasons.map((r) => (
                    <li key={r.reason} className="flex justify-between"><span className="text-slate-600">{r.reason}</span><b>{r.count}</b></li>))}</ul>
                </Card>
              )}
            </div>
          </div>
        </div>
      )}

      {open && d && <LeadDrawer lead={open} board={d} onClose={() => setOpen(null)} onChanged={(l) => { setOpen(l); b.reload(); }}
        onJoin={() => { setConvert(open); setOpen(null); }} hello={hello} />}
      <AddLead open={adding} onClose={() => setAdding(false)} onDone={() => { setAdding(false); b.reload(); }} />
      <ImportLeads open={importing} onClose={() => setImporting(false)} onDone={() => { setImporting(false); b.reload(); }} />
      <WebsiteForm open={webForm} onClose={() => setWebForm(false)} />
      {convert && <AddMember open leadId={convert.id} preset={{ full_name: convert.full_name, phone: convert.phone }}
        onClose={() => setConvert(null)} onDone={(id) => router.push(`/app/members/${id}?new=1`)} />}
    </>
  );
}

function LeadDrawer({ lead, board, onClose, onChanged, onJoin, hello }: {
  lead: BoardLead; board: Board; onClose: () => void; onChanged: (l: BoardLead) => void; onJoin: () => void; hello: (l: BoardLead) => string;
}) {
  const notes = useLoad<Note[]>(() => api(`/leads/${lead.id}/notes`), [lead.id, lead.contact_count, lead.status]);
  const [kind, setKind] = useState<string>("call");
  const [text, setText] = useState("");
  const [next, setNext] = useState(plusDays(2));
  const [losing, setLosing] = useState(false);
  const { busy, error, run } = useSubmit();
  const closed = lead.status === "converted" || lead.status === "lost";

  const patch = (body: Record<string, unknown>) => run(async () => onChanged(await api(`/leads/${lead.id}/board`, { method: "PATCH", body })));
  const log = () => run(async () => {
    const l = await api<BoardLead>(`/leads/${lead.id}/notes`, { body: { kind, text, next_follow_up_on: next || undefined } });
    setText(""); toast.success("Saved", l.follow_up_on ? `Next follow-up ${fmtDate(l.follow_up_on)}` : undefined); onChanged(l);
  });

  return (
    <Modal open onClose={onClose} wide title={lead.full_name} subtitle={`${SOURCE_LABEL[lead.source] ?? lead.source} enquiry · ${fmtDate(lead.created_at)}`}>
      <div className="grid gap-6 md:grid-cols-[1fr_260px]">
        <div className="space-y-5">
          <div className="flex flex-wrap gap-2">
            <a href={`tel:${lead.phone}`} className="inline-flex h-10 items-center gap-2 rounded-xl bg-slate-100 px-4 text-sm font-semibold text-slate-800 hover:bg-slate-200"><Phone className="h-4 w-4" />{lead.phone}</a>
            <a href={waLink(lead.phone, hello(lead))} target="_blank" rel="noreferrer" className="inline-flex h-10 items-center gap-2 rounded-xl bg-emerald-50 px-4 text-sm font-semibold text-emerald-700 hover:bg-emerald-100"><MessageCircle className="h-4 w-4" />WhatsApp</a>
            {!closed && <Button onClick={onJoin}><UserPlus className="h-4 w-4" />Make member</Button>}
          </div>
          {lead.interest && <p className="rounded-2xl bg-slate-50 p-3 text-sm text-slate-700">{lead.interest}</p>}

          {!closed && (
            <div className="rounded-2xl p-4 ring-1 ring-slate-200">
              <div className="mb-3 text-sm font-semibold text-slate-800">Log what happened</div>
              <div className="flex flex-wrap gap-1.5">
                {KINDS.map((k) => (
                  <button key={k.key} type="button" onClick={() => setKind(k.key)} className={cx("inline-flex items-center gap-1.5 rounded-full px-3 py-1.5 text-xs font-semibold ring-1 transition",
                    kind === k.key ? "bg-ink text-white ring-ink" : "bg-white text-slate-600 ring-slate-200 hover:ring-brand-300")}><k.icon className="h-3.5 w-3.5" />{k.label}</button>
                ))}
              </div>
              <Textarea className="mt-3" rows={2} value={text} onChange={(e) => setText(e.target.value)} placeholder="What did they say? e.g. Wants evening batch, will come Saturday" />
              <div className="mt-3 flex flex-wrap items-center gap-1.5 text-xs">
                <span className="mr-1 font-medium text-slate-500">Next follow-up</span>
                {[["Tomorrow", 1], ["2 days", 2], ["1 week", 7]].map(([lab, n]) => (
                  <button key={lab} type="button" onClick={() => setNext(plusDays(n as number))} className={cx("rounded-full px-2.5 py-1 font-semibold ring-1",
                    next === plusDays(n as number) ? "bg-brand-50 text-brand-700 ring-brand-200" : "text-slate-600 ring-slate-200")}>{lab}</button>
                ))}
                <Input type="date" aria-label="Next follow-up date" className="!h-8 !w-auto !py-0 text-xs" value={next} onChange={(e) => setNext(e.target.value)} />
              </div>
              <ErrorBox error={error} />
              <Button className="mt-3" loading={busy} onClick={log}><Check className="h-4 w-4" />Save</Button>
            </div>
          )}

          <div>
            <div className="mb-2 text-sm font-semibold text-slate-800">History</div>
            {!notes.data ? <Skeleton className="h-16" /> : notes.data.length === 0 ? <p className="text-sm text-slate-500">No contact logged yet.</p> : (
              <ol className="space-y-2.5">
                {notes.data.map((n) => {
                  const K = KINDS.find((k) => k.key === n.kind) ?? KINDS[4];
                  return (
                    <li key={n.id} className="flex gap-3 text-sm">
                      <span className="grid h-8 w-8 shrink-0 place-items-center rounded-xl bg-slate-100 text-slate-600"><K.icon className="h-4 w-4" /></span>
                      <div className="min-w-0 flex-1"><div className="text-slate-800"><b className="font-semibold">{n.who}</b> · {K.label.toLowerCase()}</div>
                        {n.text && <div className="text-slate-600">{n.text}</div>}
                        <div className="text-xs text-slate-400">{new Date(n.at).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}</div></div>
                    </li>
                  );
                })}
              </ol>
            )}
          </div>
        </div>

        <aside className="space-y-4 rounded-2xl bg-slate-50 p-4">
          <Field label="Stage">
            <Select value={lead.status} disabled={busy || lead.status === "converted"} onChange={(e) => e.target.value === "lost" ? setLosing(true) : patch({ status: e.target.value })}>
              <option value="new">New</option><option value="contacted">Contacted</option><option value="trial">Trial</option>
              <option value="lost">Lost</option>{lead.status === "converted" && <option value="converted">Joined</option>}
            </Select>
          </Field>
          <Field label="Owner">
            <Select value={lead.assigned_to ?? ""} disabled={busy} onChange={(e) => patch({ assigned_to: e.target.value ? Number(e.target.value) : null })}>
              <option value="">Nobody yet</option>
              {board.staff.map((s) => <option key={s.user_id} value={s.user_id}>{s.name}</option>)}
            </Select>
          </Field>
          {!closed && <Field label="Follow up on">
            <Input type="date" value={lead.follow_up_on ?? ""} disabled={busy} onChange={(e) => e.target.value && patch({ follow_up_on: e.target.value })} />
          </Field>}
          {lead.lost_reason && <div className="text-sm"><span className="text-slate-500">Lost because: </span><b>{lead.lost_reason}</b></div>}
          <AnimatePresence>
            {losing && (
              <motion.div initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: "auto" }} exit={{ opacity: 0, height: 0 }} className="overflow-hidden">
                <div className="mb-2 text-xs font-semibold text-slate-600">Why didn&apos;t they join?</div>
                <div className="flex flex-wrap gap-1.5">
                  {board.lost_reason_options.map((r) => (
                    <button key={r} type="button" onClick={() => { setLosing(false); patch({ status: "lost", lost_reason: r }); }}
                      className="rounded-full bg-white px-2.5 py-1 text-xs font-semibold text-slate-700 ring-1 ring-slate-200 hover:ring-brand-300">{r}</button>
                  ))}
                </div>
              </motion.div>
            )}
          </AnimatePresence>
          <div className="border-t border-slate-200 pt-3 text-xs text-slate-500">
            {lead.contact_count ? `${lead.contact_count} contact${lead.contact_count === 1 ? "" : "s"}, last ${fmtDate(lead.last_contacted_at)}` : "Not contacted yet"}
          </div>
        </aside>
      </div>
    </Modal>
  );
}

function AddLead({ open, onClose, onDone }: { open: boolean; onClose: () => void; onDone: () => void }) {
  const [f, setF] = useState({ full_name: "", phone: "", interest: "", source: "walk_in", follow_up_on: plusDays(0) });
  const { busy, error, run } = useSubmit();
  return (
    <Modal open={open} onClose={onClose} title="Add enquiry" subtitle="Someone who walked in, called or messaged you.">
      <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); run(async () => { await api("/leads", { body: f }); setF({ ...f, full_name: "", phone: "", interest: "" }); onDone(); }); }}>
        <Field label="Name"><Input value={f.full_name} onChange={(e) => setF({ ...f, full_name: e.target.value })} required /></Field>
        <Field label="Mobile"><Input inputMode="tel" value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} required /></Field>
        <Field label="Interested in" optional><Input value={f.interest} onChange={(e) => setF({ ...f, interest: e.target.value })} placeholder="Weight loss, PT, Zumba…" /></Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Came from"><Select value={f.source} onChange={(e) => setF({ ...f, source: e.target.value })}>
            {["walk_in", "instagram", "website", "referral", "ads", "other"].map((s) => <option key={s} value={s}>{SOURCE_LABEL[s]}</option>)}</Select></Field>
          <Field label="Follow up on"><Input type="date" value={f.follow_up_on} onChange={(e) => setF({ ...f, follow_up_on: e.target.value })} /></Field>
        </div>
        <ErrorBox error={error} /><Button className="w-full" loading={busy}>Save</Button>
      </form>
    </Modal>
  );
}

type ImpRow = { row: number; status: "ok" | "skipped" | "error"; name: string; phone: string; message: string };
type ImpRes = { summary: { ok: number; skipped: number; error: number; created?: number }; rows: ImpRow[] };

function ImportLeads({ open, onClose, onDone }: { open: boolean; onClose: () => void; onDone: () => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [check, setCheck] = useState<ImpRes | null>(null);
  const { busy, error, run, setError } = useSubmit();
  const reset = () => { setFile(null); setCheck(null); setError(null); };
  return (
    <Modal open={open} onClose={() => { reset(); onClose(); }} wide title="Import enquiries" subtitle="Move old enquiries from a register, Excel or another app. We check every row before adding anything.">
      <div className="space-y-4">
        <div className="flex flex-wrap items-center gap-3 rounded-2xl bg-slate-50 p-4 text-sm">
          <div className="flex-1"><b>Columns:</b> Full name, Phone (required), Interested in, Source, Enquiry date, Follow up on, Notes</div>
          <Button size="sm" variant="secondary" onClick={() => openAuthed("/leads/import/template.xlsx", "enquiries-template.xlsx")}><Download className="h-4 w-4" />Template</Button>
        </div>
        <label className="flex cursor-pointer flex-col items-center gap-2 rounded-2xl border-2 border-dashed border-slate-200 p-8 text-center text-sm text-slate-500 transition hover:border-brand-300 hover:bg-brand-50/30">
          <Upload className="h-7 w-7 text-brand-500" />{file ? <b className="text-slate-800">{file.name}</b> : "Choose an .xlsx or .csv file"}
          <input type="file" accept=".xlsx,.csv" className="sr-only" onChange={(e) => {
            const f = e.target.files?.[0]; if (!f) return; reset(); setFile(f);
            run(async () => setCheck(await upload<ImpRes>("/leads/import", f, { dry_run: true })));
          }} />
        </label>
        {check && (
          <>
            <div className="flex flex-wrap gap-2"><Badge tone="green">{check.summary.ok} ready</Badge>{check.summary.skipped > 0 && <Badge>{check.summary.skipped} already on the board</Badge>}
              {check.summary.error > 0 && <Badge tone="red">{check.summary.error} need fixing</Badge>}</div>
            <div className="max-h-64 overflow-auto rounded-2xl ring-1 ring-slate-200"><table className="w-full text-sm"><tbody className="divide-y divide-slate-100">
              {check.rows.map((r) => (
                <tr key={r.row}><td className="px-3 py-2 text-xs text-slate-400">{r.row}</td><td className="px-3 py-2 font-medium">{r.name || "—"}</td>
                  <td className="px-3 py-2 text-slate-500">{r.phone}</td>
                  <td className={cx("px-3 py-2 text-xs", r.status === "error" ? "text-red-600" : r.status === "skipped" ? "text-slate-500" : "text-emerald-700")}>{r.message}</td></tr>
              ))}
            </tbody></table></div>
          </>
        )}
        <ErrorBox error={error} />
        <Button className="w-full" disabled={!check?.summary.ok} loading={busy} onClick={() => run(async () => {
          const r = await upload<ImpRes>("/leads/import", file!, { dry_run: false });
          toast.success(`${r.summary.created ?? 0} enquiries added`); reset(); onDone();
        })}>Import {check?.summary.ok ?? 0} enquiries</Button>
      </div>
    </Modal>
  );
}

function WebsiteForm({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { org } = useSession();
  const url = typeof window !== "undefined" && org?.gym_code ? `${window.location.origin}/e/${org.gym_code}` : "";
  const button = `<a href="${url}" target="_blank" rel="noopener" style="display:inline-block;padding:12px 22px;border-radius:12px;background:#ea580c;color:#fff;font:600 15px system-ui,sans-serif;text-decoration:none">Book a free trial</a>`;
  const copy = (t: string, what: string) => navigator.clipboard.writeText(t).then(() => toast.success(`${what} copied`));
  return (
    <Modal open={open} onClose={onClose} wide title="Website enquiry form" subtitle="Put this link on your website, Instagram bio, Google profile or WhatsApp status. Every enquiry lands on this board.">
      <div className="space-y-5">
        <div className="rounded-2xl bg-gradient-to-br from-brand-50 to-white p-4 ring-1 ring-brand-100">
          <div className="text-xs font-semibold uppercase tracking-[0.12em] text-brand-700">Your form link</div>
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <code className="min-w-0 flex-1 truncate rounded-xl bg-white px-3 py-2.5 text-sm font-semibold text-slate-800 ring-1 ring-slate-200">{url}</code>
            <Button size="sm" onClick={() => copy(url, "Link")}><Copy className="h-4 w-4" />Copy</Button>
            <a href={url} target="_blank" rel="noreferrer" className="inline-flex h-9 items-center gap-1 rounded-xl px-3 text-sm font-semibold text-brand-700 hover:bg-brand-50"><ExternalLink className="h-4 w-4" />Open</a>
          </div>
        </div>
        <div>
          <div className="mb-2 flex items-center justify-between text-sm font-semibold text-slate-800">Button for your website <Button size="sm" variant="ghost" onClick={() => copy(button, "Button code")}><Copy className="h-4 w-4" />Copy code</Button></div>
          <pre className="overflow-x-auto rounded-2xl bg-ink p-4 text-xs leading-relaxed text-slate-200">{button}</pre>
          <p className="mt-2 text-xs text-slate-500">Send this to whoever made your website. It adds an orange &quot;Book a free trial&quot; button that opens your form.</p>
        </div>
        <p className="text-xs text-slate-500">Enquiries from the form are marked &quot;Website&quot; and show on today&apos;s call list. If the same number enquires again, it moves to the top instead of making a duplicate.</p>
      </div>
    </Modal>
  );
}
