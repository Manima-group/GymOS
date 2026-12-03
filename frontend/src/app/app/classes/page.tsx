"use client";
import { AnimatePresence, motion } from "framer-motion";
import { CalendarDays, CheckCircle2, ChevronLeft, ChevronRight, Clock, Plus, UserPlus, Users, XCircle } from "lucide-react";
import { useState } from "react";
import { MemberPicker, type PickedMember } from "@/components/member-picker";
import { Locked, PageHeader } from "@/components/shell";
import { toast } from "@/components/toast";
import { AffixInput, Badge, Button, Empty, ErrorBox, Field, Input, Modal, Select, Spinner, Toggle, cx, useLoad, useSubmit } from "@/components/ui";
import { api, fmtTime } from "@/lib/api";
import { useMemberId, useSession } from "@/lib/session";

type GymClass = { id: number; series_id: string | null; name: string; description: string; trainer_user_id: number | null; trainer_name: string | null;
  starts_at: string; ends_at: string; duration_minutes: number; capacity: number; booked: number; waitlisted: number; spots_left: number; status: string };
type Booking = { id: number; member_id: number; member_name: string; member_code: string; phone: string; status: string };
type Trainer = { user_id: number; name: string; role: string };

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const iso = (d: Date) => d.toLocaleDateString("en-CA");
const addDays = (d: Date, n: number) => { const x = new Date(d); x.setDate(x.getDate() + n); return x; };
const monday = (d: Date) => addDays(d, -((d.getDay() + 6) % 7));

export default function Classes() {
  const { has, org } = useSession();
  const canPlan = !!org && ["owner", "manager"].includes(org.role);
  const [week, setWeek] = useState(() => monday(new Date()));
  const list = useLoad<GymClass[]>(() => api("/classes", { params: { date_from: iso(week), date_to: iso(addDays(week, 6)) } }), [week.getTime()]);
  const [creating, setCreating] = useState(false);
  const [open, setOpen] = useState<number | null>(null);
  if (!has("classes")) return <Locked feature="classes" />;
  const days = Array.from({ length: 7 }, (_, i) => addDays(week, i));
  const today = iso(new Date());

  return (
    <>
      <PageHeader title="Group classes" subtitle="Plan Zumba, Yoga, HIIT and other batches. Members book a seat from their phone; you mark who came."
        action={canPlan && <Button onClick={() => setCreating(true)}><Plus className="h-4 w-4" />New class</Button>} />
      <div className="mb-5 flex items-center gap-2">
        <Button variant="secondary" size="sm" aria-label="Previous week" onClick={() => setWeek(addDays(week, -7))}><ChevronLeft className="h-4 w-4" /></Button>
        <div className="min-w-48 text-center text-sm font-semibold">
          {days[0].toLocaleDateString("en-IN", { day: "numeric", month: "short" })} – {days[6].toLocaleDateString("en-IN", { day: "numeric", month: "short" })}
        </div>
        <Button variant="secondary" size="sm" aria-label="Next week" onClick={() => setWeek(addDays(week, 7))}><ChevronRight className="h-4 w-4" /></Button>
        {iso(week) !== iso(monday(new Date())) && <Button variant="ghost" size="sm" onClick={() => setWeek(monday(new Date()))}>This week</Button>}
      </div>
      <ErrorBox error={list.error} />
      {list.loading && !list.data ? <Spinner /> : !list.data?.length ? (
        <Empty icon={CalendarDays} title="No classes this week"
          action={canPlan && <Button onClick={() => setCreating(true)}><Plus className="h-4 w-4" />Plan a class</Button>}>
          Create a class once and repeat it every week. Members see it in their app and book a seat.
        </Empty>
      ) : (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
          {days.map((d) => {
            const items = list.data!.filter((c) => iso(new Date(c.starts_at)) === iso(d));
            if (!items.length) return null;
            return (
              <div key={iso(d)}>
                <div className={cx("mb-2 text-xs font-bold uppercase tracking-wide", iso(d) === today ? "text-brand-600" : "text-slate-400")}>
                  {iso(d) === today ? "Today" : DAYS[(d.getDay() + 6) % 7]} · {d.getDate()}
                </div>
                <div className="space-y-3">
                  {items.map((c) => (
                    <motion.button key={c.id} whileHover={{ y: -2 }} onClick={() => setOpen(c.id)}
                      className="w-full rounded-2xl bg-white p-4 text-left shadow-soft ring-1 ring-slate-200/70 transition hover:ring-brand-300">
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0"><div className="truncate font-bold">{c.name}</div>
                          <div className="mt-0.5 flex items-center gap-1 text-xs text-slate-500"><Clock className="h-3 w-3" />{fmtTime(c.starts_at)} · {c.duration_minutes} min</div></div>
                        <Badge tone={c.spots_left === 0 ? "red" : c.spots_left <= 3 ? "amber" : "green"}>{c.spots_left === 0 ? "Full" : `${c.spots_left} left`}</Badge>
                      </div>
                      <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-slate-100">
                        <div className="h-full rounded-full bg-brand-500" style={{ width: `${(c.booked / Math.max(1, c.capacity)) * 100}%` }} />
                      </div>
                      <div className="mt-2 flex justify-between text-xs text-slate-500">
                        <span>{c.booked}/{c.capacity} booked{c.waitlisted ? ` · ${c.waitlisted} waiting` : ""}</span>
                        {c.trainer_name && <span className="truncate">{c.trainer_name}</span>}
                      </div>
                    </motion.button>
                  ))}
                </div>
              </div>
            );
          })}
        </div>
      )}
      <NewClass open={creating} onClose={() => setCreating(false)} onDone={() => { setCreating(false); list.reload(); }} />
      <ClassDetail id={open} canPlan={canPlan} onClose={() => setOpen(null)} onChange={list.reload} />
    </>
  );
}

function NewClass({ open, onClose, onDone }: { open: boolean; onClose: () => void; onDone: () => void }) {
  const trainers = useLoad<Trainer[]>(() => (open ? api("/trainers") : Promise.resolve([])), [open]);
  const [f, setF] = useState({ name: "", date: iso(new Date()), time: "07:00", duration: 60, capacity: 20, trainer: "", repeat: true, until: iso(addDays(new Date(), 56)), weekdays: [] as number[] });
  const { busy, error, run } = useSubmit();
  const dayOfDate = (new Date(f.date).getDay() + 6) % 7;
  const wd = f.weekdays.length ? f.weekdays : [dayOfDate];
  return (
    <Modal open={open} onClose={onClose} title="New class" subtitle="Tip: tick “Repeat every week” so you don't have to create it again.">
      <form className="grid gap-4 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); run(async () => {
        const made = await api<{ created: number }>("/classes", { body: {
          name: f.name, starts_at: `${f.date}T${f.time}:00`, duration_minutes: Number(f.duration), capacity: Number(f.capacity),
          trainer_user_id: f.trainer ? Number(f.trainer) : null, repeat_weekly_until: f.repeat ? f.until : null, weekdays: f.repeat ? wd : null,
        } });
        toast.success("Class created", made.created > 1 ? `${made.created} classes added to the schedule` : undefined); onDone();
      }); }}>
        <div className="sm:col-span-2"><Field label="Class name"><Input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} required minLength={2} placeholder="Morning Zumba" /></Field></div>
        <Field label="First class on"><Input type="date" value={f.date} min={iso(new Date())} onChange={(e) => setF({ ...f, date: e.target.value, weekdays: [] })} required /></Field>
        <Field label="Starts at"><Input type="time" value={f.time} onChange={(e) => setF({ ...f, time: e.target.value })} required /></Field>
        <Field label="Length"><AffixInput type="number" min={10} max={300} suffix="min" value={f.duration} onChange={(e) => setF({ ...f, duration: Number(e.target.value) })} /></Field>
        <Field label="Seats"><AffixInput type="number" min={1} max={500} suffix="people" value={f.capacity} onChange={(e) => setF({ ...f, capacity: Number(e.target.value) })} /></Field>
        <div className="sm:col-span-2"><Field label="Trainer" optional>
          <Select value={f.trainer} onChange={(e) => setF({ ...f, trainer: e.target.value })}>
            <option value="">No trainer</option>{trainers.data?.map((t) => <option key={t.user_id} value={t.user_id}>{t.name}</option>)}
          </Select>
        </Field></div>
        <div className="space-y-3 rounded-2xl bg-slate-50 p-4 sm:col-span-2">
          <Toggle checked={f.repeat} onChange={(v) => setF({ ...f, repeat: v })} label="Repeat every week" description="Same time on the days you pick" />
          {f.repeat && (
            <>
              <div className="flex flex-wrap gap-1.5">
                {DAYS.map((d, i) => (
                  <button key={d} type="button" onClick={() => setF({ ...f, weekdays: wd.includes(i) ? wd.filter((x) => x !== i) : [...wd, i] })}
                    className={cx("h-9 w-12 rounded-xl text-sm font-semibold ring-1 transition", wd.includes(i) ? "bg-brand-500 text-white ring-brand-500" : "bg-white text-slate-600 ring-slate-200 hover:ring-brand-300")}>{d}</button>
                ))}
              </div>
              <Field label="Until"><Input type="date" value={f.until} min={f.date} onChange={(e) => setF({ ...f, until: e.target.value })} /></Field>
            </>
          )}
        </div>
        <div className="space-y-3 sm:col-span-2"><ErrorBox error={error} /><Button className="w-full" loading={busy}>Create class</Button></div>
      </form>
    </Modal>
  );
}

function ClassDetail({ id, canPlan, onClose, onChange }: { id: number | null; canPlan: boolean; onClose: () => void; onChange: () => void }) {
  const c = useLoad<GymClass & { bookings: Booking[] }>(() => (id ? api(`/classes/${id}`) : Promise.resolve(null as never)), [id]);
  const [pick, setPick] = useState<PickedMember | null>(null);
  const [cancelling, setCancelling] = useState(false);
  const { busy, error, run } = useSubmit();
  const fullId = useMemberId();
  const refresh = () => { c.reload(); onChange(); };
  const act = (path: string, body: object, msg: string) => run(async () => { await api(path, { body }); toast.success(msg); refresh(); });
  const d = id ? c.data : null;
  const active = d?.bookings.filter((b) => b.status !== "cancelled") ?? [];
  return (
    <Modal open={!!id} onClose={() => { setPick(null); setCancelling(false); onClose(); }} wide
      title={d?.name ?? "Class"} subtitle={d ? `${new Date(d.starts_at).toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "short" })} · ${fmtTime(d.starts_at)} – ${fmtTime(d.ends_at)}${d.trainer_name ? ` · ${d.trainer_name}` : ""}` : undefined}>
      {!d ? <Spinner /> : (
        <div className="space-y-5">
          <div className="grid grid-cols-3 gap-3 text-center">
            {[["Booked", d.booked], ["Seats left", d.spots_left], ["Waiting", d.waitlisted]].map(([l, v]) => (
              <div key={l} className="rounded-2xl bg-slate-50 p-3"><div className="font-display text-2xl font-bold">{v}</div><div className="text-xs text-slate-500">{l}</div></div>
            ))}
          </div>
          <div className="flex gap-2">
            <div className="flex-1"><MemberPicker value={pick} onChange={setPick} placeholder="Book a member: search name or phone" /></div>
            <Button disabled={!pick} loading={busy} onClick={() => { if (pick) { act(`/classes/${d.id}/bookings`, { member_id: pick.id }, `${pick.full_name} booked`); setPick(null); } }}><UserPlus className="h-4 w-4" />Book</Button>
          </div>
          <ErrorBox error={error} />
          {active.length ? (
            <ul className="divide-y divide-slate-100 rounded-2xl ring-1 ring-slate-200">
              <AnimatePresence initial={false}>
                {active.map((b) => (
                  <motion.li key={b.id} layout initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} className="flex flex-wrap items-center gap-3 px-4 py-3">
                    <span className="grid h-8 w-8 place-items-center rounded-full bg-slate-100 text-xs font-bold">{b.member_name[0]}</span>
                    <div className="min-w-0 flex-1"><div className="truncate text-sm font-semibold">{b.member_name}</div><div className="font-mono text-xs text-slate-500">{fullId(b.member_code)}</div></div>
                    <Badge tone={b.status === "attended" ? "green" : b.status === "no_show" ? "red" : b.status === "waitlisted" ? "amber" : "blue"}>
                      {{ attended: "Came", no_show: "Didn't come", waitlisted: "Waiting", booked: "Booked" }[b.status] ?? b.status}
                    </Badge>
                    {b.status !== "waitlisted" && (
                      <div className="flex gap-1">
                        <Button size="sm" variant={b.status === "attended" ? "soft" : "ghost"} title="Came" aria-label="Mark came" onClick={() => act(`/classes/${d.id}/bookings/${b.id}/mark`, { status: b.status === "attended" ? "booked" : "attended" }, "Saved")}><CheckCircle2 className="h-4 w-4" /></Button>
                        <Button size="sm" variant="ghost" title="Didn't come" aria-label="Mark didn't come" onClick={() => act(`/classes/${d.id}/bookings/${b.id}/mark`, { status: b.status === "no_show" ? "booked" : "no_show" }, "Saved")}><XCircle className="h-4 w-4" /></Button>
                      </div>
                    )}
                    <Button size="sm" variant="ghost" onClick={() => act(`/classes/${d.id}/bookings/${b.id}/cancel`, {}, "Booking removed")}>Remove</Button>
                  </motion.li>
                ))}
              </AnimatePresence>
            </ul>
          ) : <Empty icon={Users} title="Nobody booked yet">Members can book from their app, or you can book them here.</Empty>}
          {canPlan && (cancelling ? (
            <div className="flex flex-wrap items-center gap-2 rounded-2xl bg-red-50 p-4 text-sm">
              <span className="flex-1 font-medium text-red-800">Cancel this class? Booked members will see it as cancelled.</span>
              <Button size="sm" variant="ghost" onClick={() => setCancelling(false)}>Keep it</Button>
              <Button size="sm" variant="danger" loading={busy} onClick={() => run(async () => { await api(`/classes/${d.id}/cancel`, { body: {} }); toast.success("Class cancelled"); onChange(); onClose(); setCancelling(false); })}>Just this one</Button>
              {d.series_id && <Button size="sm" variant="danger" loading={busy} onClick={() => run(async () => { await api(`/classes/${d.id}/cancel`, { body: {}, params: { apply_to_series: true } }); toast.success("All upcoming classes cancelled"); onChange(); onClose(); setCancelling(false); })}>This and all later</Button>}
            </div>
          ) : <button className="text-sm font-semibold text-red-600 hover:underline" onClick={() => setCancelling(true)}>Cancel class</button>)}
        </div>
      )}
    </Modal>
  );
}
