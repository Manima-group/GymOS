"use client";
import { Dumbbell, Plus, Ruler, Send, Trash2 } from "lucide-react";
import { useState } from "react";
import { PtCard, type PtPackage, type PtSub } from "./pt-card";
import { PlanContent, PlanEditor, cleanContent, type PlanContentT, type Template } from "./plan-view";
import { toast } from "./toast";
import { AffixInput, Badge, Button, Card, ChoiceCards, ErrorBox, Field, Input, Modal, Select, Spinner, Table, Td, Textarea, useLoad, useSubmit } from "./ui";
import { api, fmtDate, inr } from "@/lib/api";

/* ---------------- Personal training on the member page ---------------- */
export function MemberPt({ memberId, canSell }: { memberId: number; canSell: boolean }) {
  const list = useLoad<PtSub[]>(() => api("/pt/subscriptions", { params: { member_id: memberId, status: "all" } }), [memberId]);
  const [open, setOpen] = useState(false);
  const active = list.data?.filter((s) => s.status === "active") ?? [];
  return (
    <Card title="Personal training" className="lg:col-span-3"
      action={canSell && <Button size="sm" variant="secondary" onClick={() => setOpen(true)}><Plus className="h-4 w-4" />Sell PT package</Button>}>
      {list.loading && !list.data ? <Spinner /> : active.length ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">{active.map((s) => <PtCard key={s.id} s={s} onChange={list.reload} showMember={false} />)}</div>
      ) : <p className="text-sm text-slate-500">No active personal training.{list.data?.length ? ` ${list.data.length} older package${list.data.length > 1 ? "s" : ""}.` : ""}</p>}
      <SellPt open={open} memberId={memberId} onClose={() => setOpen(false)} onDone={() => { setOpen(false); list.reload(); }} />
    </Card>
  );
}

function SellPt({ open, memberId, onClose, onDone }: { open: boolean; memberId: number; onClose: () => void; onDone: () => void }) {
  const pkgs = useLoad<PtPackage[]>(() => (open ? api("/pt/packages") : Promise.resolve([])), [open]);
  const trainers = useLoad<{ user_id: number; name: string; role: string }[]>(() => (open ? api("/trainers") : Promise.resolve([])), [open]);
  const [pkg, setPkg] = useState("");
  const [trainer, setTrainer] = useState("");
  const [discount, setDiscount] = useState("");
  const [paid, setPaid] = useState("");
  const [method, setMethod] = useState("cash");
  const { busy, error, run } = useSubmit();
  const p = pkgs.data?.find((x) => String(x.id) === pkg);
  const price = p ? Number(p.price) - Number(discount || 0) : 0;
  return (
    <Modal open={open} onClose={onClose} title="Sell PT package">
      {pkgs.loading && !pkgs.data ? <Spinner /> : !pkgs.data?.length ? (
        <p className="text-sm text-slate-500">Create a PT package first in <a className="font-semibold text-brand-600" href="/app/trainers">Personal training → Packages</a>.</p>
      ) : (
        <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); run(async () => {
          await api(`/members/${memberId}/pt`, { body: { package_id: Number(pkg), trainer_user_id: Number(trainer), discount: Number(discount || 0),
            payment: Number(paid) > 0 ? { amount: Number(paid), method } : null } });
          toast.success("PT package sold"); setPkg(""); setTrainer(""); setDiscount(""); setPaid(""); onDone();
        }); }}>
          <Field label="Package"><Select value={pkg} onChange={(e) => { setPkg(e.target.value); const x = pkgs.data!.find((y) => String(y.id) === e.target.value); setPaid(x ? String(x.price) : ""); }} required>
            <option value="">Choose a package</option>{pkgs.data.map((x) => <option key={x.id} value={x.id}>{x.name} – {x.sessions} sessions, {inr(x.price)}</option>)}
          </Select></Field>
          <Field label="Trainer"><Select value={trainer} onChange={(e) => setTrainer(e.target.value)} required>
            <option value="">Choose a trainer</option>{trainers.data?.map((t) => <option key={t.user_id} value={t.user_id}>{t.name}</option>)}
          </Select></Field>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Discount" optional><AffixInput prefix="₹" type="number" min={0} max={p?.price} value={discount} onChange={(e) => { setDiscount(e.target.value); if (p) setPaid(String(Number(p.price) - Number(e.target.value || 0))); }} /></Field>
            <Field label="Paid now" hint={p ? `Total ${inr(price)}` : undefined}><AffixInput prefix="₹" type="number" min={0} max={price || undefined} value={paid} onChange={(e) => setPaid(e.target.value)} /></Field>
          </div>
          {Number(paid) > 0 && <ChoiceCards value={method} onChange={setMethod} columns={4} options={["cash", "upi", "card", "bank"].map((m) => ({ value: m, label: m.toUpperCase() }))} />}
          <ErrorBox error={error} /><Button className="w-full" loading={busy}>Sell package</Button>
        </form>
      )}
    </Modal>
  );
}

/* ---------------- Workout / diet plans + body measurements ---------------- */
type MPlan = { id: number; kind: "workout" | "diet"; title: string; notes: string; content: PlanContentT; start_date: string; assigned_by_name: string | null; updated_at: string };

export function MemberPlans({ memberId, canWrite }: { memberId: number; canWrite: boolean }) {
  const plans = useLoad<MPlan[]>(() => api(`/members/${memberId}/plans`), [memberId]);
  const [give, setGive] = useState<"workout" | "diet" | null>(null);
  const [edit, setEdit] = useState<MPlan | null>(null);
  return (
    <Card title="Workout & diet" className="lg:col-span-2"
      action={canWrite && <div className="flex gap-2"><Button size="sm" variant="secondary" onClick={() => setGive("workout")}><Dumbbell className="h-4 w-4" />Give workout</Button><Button size="sm" variant="secondary" onClick={() => setGive("diet")}>Give diet</Button></div>}>
      {plans.loading && !plans.data ? <Spinner /> : plans.data?.length ? (
        <div className="space-y-5">
          {plans.data.map((p) => (
            <div key={p.id}>
              <div className="mb-2 flex flex-wrap items-center gap-2">
                <Badge tone={p.kind === "diet" ? "green" : "blue"}>{p.kind === "diet" ? "Diet" : "Workout"}</Badge>
                <span className="font-semibold">{p.title}</span>
                <span className="text-xs text-slate-500">since {fmtDate(p.start_date)}{p.assigned_by_name ? ` · by ${p.assigned_by_name}` : ""}</span>
                {canWrite && <button className="ml-auto text-sm font-semibold text-brand-600" onClick={() => setEdit(p)}>Change</button>}
              </div>
              {p.notes && <p className="mb-2 rounded-xl bg-amber-50 px-3 py-2 text-sm text-amber-900">{p.notes}</p>}
              <PlanContent kind={p.kind} content={p.content} />
            </div>
          ))}
        </div>
      ) : <p className="text-sm text-slate-500">No plan given yet. {canWrite && "Give a workout or diet chart from your library."}</p>}
      <GiveFromLibrary kind={give} memberId={memberId} onClose={() => setGive(null)} onDone={() => { setGive(null); plans.reload(); }} />
      <EditPlan plan={edit} onClose={() => setEdit(null)} onDone={() => { setEdit(null); plans.reload(); }} />
    </Card>
  );
}

function GiveFromLibrary({ kind, memberId, onClose, onDone }: { kind: "workout" | "diet" | null; memberId: number; onClose: () => void; onDone: () => void }) {
  const lib = useLoad<Template[]>(() => (kind ? api("/workout-templates", { params: { kind } }) : Promise.resolve([])), [kind]);
  const [pick, setPick] = useState("");
  const [notes, setNotes] = useState("");
  const { busy, error, run } = useSubmit();
  return (
    <Modal open={!!kind} onClose={onClose} title={kind === "diet" ? "Give a diet chart" : "Give a workout"} subtitle="It replaces the member's current one. You can change it for them after.">
      {lib.loading && !lib.data ? <Spinner /> : !lib.data?.length ? (
        <p className="text-sm text-slate-500">Your library is empty. Add plans in <a className="font-semibold text-brand-600" href="/app/workouts">Workout & diet plans</a> first.</p>
      ) : (
        <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); run(async () => {
          await api(`/members/${memberId}/plans`, { body: { template_id: Number(pick), notes } });
          toast.success("Plan given"); setPick(""); setNotes(""); onDone();
        }); }}>
          <ChoiceCards value={pick} onChange={setPick} columns={2} options={lib.data.map((t) => ({ value: String(t.id), label: t.name, description: t.goal || t.description }))} />
          <Field label="Note for the member" optional><Textarea rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} /></Field>
          <ErrorBox error={error} /><Button className="w-full" disabled={!pick} loading={busy}><Send className="h-4 w-4" />Give plan</Button>
        </form>
      )}
    </Modal>
  );
}

function EditPlan({ plan, onClose, onDone }: { plan: MPlan | null; onClose: () => void; onDone: () => void }) {
  const [f, setF] = useState<MPlan | null>(null);
  const [key, setKey] = useState<unknown>(null);
  if (plan !== key) { setKey(plan); setF(plan); }
  const { busy, error, run } = useSubmit();
  return (
    <Modal open={!!plan} onClose={onClose} wide title="Change this member's plan" subtitle="Only this member's copy changes. The library stays the same.">
      {f && (
        <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); run(async () => {
          await api(`/member-plans/${f.id}`, { method: "PATCH", body: { title: f.title, notes: f.notes, content: cleanContent(f.kind, f.content) } });
          toast.success("Plan updated"); onDone();
        }); }}>
          <Field label="Title"><Input value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} required /></Field>
          <Field label="Note for the member" optional><Textarea rows={2} value={f.notes} onChange={(e) => setF({ ...f, notes: e.target.value })} /></Field>
          <PlanEditor kind={f.kind} value={f.content} onChange={(content) => setF({ ...f, content })} />
          <ErrorBox error={error} /><Button className="w-full" loading={busy}>Save changes</Button>
        </form>
      )}
    </Modal>
  );
}

export type MeasureRow = { id: number; measured_on: string; weight_kg: number | null; height_cm: number | null; body_fat_percent: number | null;
  chest_cm: number | null; waist_cm: number | null; hips_cm: number | null; arms_cm: number | null; bmi?: number; notes: string };
export type Progress = Record<string, { start: number; latest: number; change: number }>;
export const MEASURE: [keyof MeasureRow, string, string][] = [["weight_kg", "Weight", "kg"], ["body_fat_percent", "Body fat", "%"], ["waist_cm", "Waist", "cm"],
  ["chest_cm", "Chest", "cm"], ["hips_cm", "Hips", "cm"], ["arms_cm", "Arms", "cm"], ["height_cm", "Height", "cm"]];

/** "Weight 82 → 78 kg (−4)" chips. */
export function ProgressChips({ progress }: { progress: Progress }) {
  const keys = MEASURE.filter(([k]) => progress[k as string] && k !== "height_cm");
  if (!keys.length) return null;
  return (
    <div className="flex flex-wrap gap-2">
      {keys.map(([k, l, u]) => {
        const p = progress[k as string]; const ch = Number(p.change);
        return (
          <div key={k} className="rounded-2xl bg-slate-50 px-3 py-2 text-sm">
            <div className="text-xs text-slate-500">{l}</div>
            <div className="font-semibold">{Number(p.start)} → {Number(p.latest)} {u} <span className={ch < 0 ? "text-emerald-600" : ch > 0 ? "text-amber-600" : "text-slate-400"}>({ch > 0 ? "+" : ""}{ch.toFixed(1).replace(/\.0$/, "")})</span></div>
          </div>
        );
      })}
    </div>
  );
}

export function MemberMeasurements({ memberId, canWrite }: { memberId: number; canWrite: boolean }) {
  const m = useLoad<{ items: MeasureRow[]; progress: Progress }>(() => api(`/members/${memberId}/measurements`), [memberId]);
  const [open, setOpen] = useState(false);
  const [f, setF] = useState<Record<string, string>>({});
  const { busy, error, run } = useSubmit();
  return (
    <Card title="Body measurements" action={canWrite && <Button size="sm" variant="secondary" onClick={() => setOpen(true)}><Ruler className="h-4 w-4" />Add</Button>}>
      {m.loading && !m.data ? <Spinner /> : m.data?.items.length ? (
        <div className="space-y-4">
          <ProgressChips progress={m.data.progress} />
          <Table head={["Date", "Weight", "Waist", "BMI", ""]}>
            {m.data.items.slice(0, 6).map((r) => (
              <tr key={r.id}><Td>{fmtDate(r.measured_on)}</Td><Td>{r.weight_kg ? `${Number(r.weight_kg)} kg` : "—"}</Td><Td>{r.waist_cm ? `${Number(r.waist_cm)} cm` : "—"}</Td><Td>{r.bmi ?? "—"}</Td>
                <Td>{canWrite && <Button size="sm" variant="ghost" aria-label="Delete" onClick={() => { if (confirm("Delete this entry?")) api(`/measurements/${r.id}`, { method: "DELETE" }).then(m.reload); }}><Trash2 className="h-4 w-4" /></Button>}</Td></tr>
            ))}
          </Table>
        </div>
      ) : <p className="text-sm text-slate-500">No measurements yet. Add weight and waist every month to show progress.</p>}
      <Modal open={open} onClose={() => setOpen(false)} title="Add measurements" subtitle="Fill only what you measured.">
        <form className="grid grid-cols-2 gap-4" onSubmit={(e) => { e.preventDefault(); run(async () => {
          const body: Record<string, unknown> = { notes: f.notes ?? "", measured_on: f.measured_on || undefined };
          MEASURE.forEach(([k]) => { if (f[k as string]) body[k as string] = Number(f[k as string]); });
          await api(`/members/${memberId}/measurements`, { body });
          toast.success("Measurements saved"); setF({}); setOpen(false); m.reload();
        }); }}>
          <div className="col-span-2"><Field label="Date"><Input type="date" max={new Date().toLocaleDateString("en-CA")} value={f.measured_on ?? new Date().toLocaleDateString("en-CA")} onChange={(e) => setF({ ...f, measured_on: e.target.value })} /></Field></div>
          {MEASURE.map(([k, l, u]) => (
            <Field key={k} label={l} optional><AffixInput type="number" step="0.1" suffix={u} value={f[k as string] ?? ""} onChange={(e) => setF({ ...f, [k]: e.target.value })} /></Field>
          ))}
          <div className="col-span-2 space-y-3"><ErrorBox error={error} /><Button className="w-full" loading={busy}>Save</Button></div>
        </form>
      </Modal>
    </Card>
  );
}
