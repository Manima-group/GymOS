"use client";
import { motion } from "framer-motion";
import { Apple, Dumbbell, Plus, Send, Sparkles } from "lucide-react";
import { useState } from "react";
import { MemberPicker, type PickedMember } from "@/components/member-picker";
import { PlanContent, PlanEditor, cleanContent, emptyContent, type Template } from "@/components/plan-view";
import { Locked, PageHeader } from "@/components/shell";
import { Tabs } from "@/components/tabs";
import { toast } from "@/components/toast";
import { Badge, Button, Card, Empty, ErrorBox, Field, Input, Modal, Select, Spinner, Textarea, useLoad, useSubmit } from "@/components/ui";
import { api } from "@/lib/api";
import { useSession } from "@/lib/session";

const LEVEL: Record<string, string> = { beginner: "Beginner", intermediate: "Intermediate", advanced: "Advanced" };

export default function Workouts() {
  const { has, org } = useSession();
  const [kind, setKind] = useState<"workout" | "diet">("workout");
  const list = useLoad<Template[]>(() => api("/workout-templates", { params: { kind } }), [kind]);
  const [view, setView] = useState<Template | null>(null);
  const [edit, setEdit] = useState<Partial<Template> | null>(null);
  const [give, setGive] = useState<Template | null>(null);
  const starter = useSubmit();
  const canWrite = !!org && ["owner", "manager", "trainer"].includes(org.role);
  if (!has("workouts")) return <Locked feature="workouts" />;
  const addStarter = () => starter.run(async () => {
    const r = await api<{ added: number }>("/workout-templates/starter", { body: {} });
    toast.success(r.added ? `${r.added} ready-made plans added` : "You already have the ready-made plans"); list.reload();
  });

  return (
    <>
      <PageHeader title="Workout & diet plans" subtitle="Keep a library of plans. Give one to a member in two taps; they see it in their app."
        action={canWrite && <Button onClick={() => setEdit({ kind, level: "beginner", content: emptyContent(kind) })}><Plus className="h-4 w-4" />New {kind === "diet" ? "diet" : "workout"}</Button>} />
      <Tabs id="plans" value={kind} onChange={setKind} tabs={[{ key: "workout", label: "Workouts", icon: Dumbbell }, { key: "diet", label: "Diet charts", icon: Apple }]} />
      <ErrorBox error={list.error} />
      {list.loading && !list.data ? <Spinner /> : list.data?.length ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {list.data.map((t, i) => {
            const blocks = t.kind === "diet" ? t.content.meals?.length ?? 0 : t.content.days?.length ?? 0;
            return (
              <motion.div key={t.id} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: i * 0.03 }}>
                <Card className="flex h-full flex-col">
                  <div className="flex items-start justify-between gap-2">
                    <button className="text-left font-bold hover:text-brand-700" onClick={() => setView(t)}>{t.name}</button>
                    <Badge tone={t.level === "beginner" ? "green" : t.level === "advanced" ? "red" : "amber"}>{LEVEL[t.level] ?? t.level}</Badge>
                  </div>
                  <div className="mt-1 text-sm text-slate-500">{blocks} {t.kind === "diet" ? "meals a day" : "days"}{t.goal ? ` · ${t.goal}` : ""}</div>
                  {t.description && <p className="mt-2 line-clamp-2 text-sm text-slate-600">{t.description}</p>}
                  <div className="mt-auto flex gap-2 pt-4">
                    {canWrite && <Button size="sm" variant="soft" onClick={() => setGive(t)}><Send className="h-4 w-4" />Give to member</Button>}
                    <Button size="sm" variant="ghost" onClick={() => setView(t)}>Open</Button>
                  </div>
                </Card>
              </motion.div>
            );
          })}
        </div>
      ) : (
        <Empty icon={kind === "diet" ? Apple : Dumbbell} title={`No ${kind === "diet" ? "diet charts" : "workouts"} yet`}
          action={canWrite && <Button loading={starter.busy} onClick={addStarter}><Sparkles className="h-4 w-4" />Add ready-made plans</Button>}>
          Start with our ready-made plans (beginner full body, push/pull/legs, Indian veg and non-veg diets) and change them as you like.
        </Empty>
      )}
      {canWrite && !!list.data?.length && (
        <div className="mt-6 text-center"><Button variant="ghost" size="sm" loading={starter.busy} onClick={addStarter}><Sparkles className="h-4 w-4" />Add ready-made plans</Button></div>
      )}

      <Modal open={!!view} onClose={() => setView(null)} wide title={view?.name ?? ""} subtitle={view?.description}>
        {view && (
          <div className="space-y-5">
            <PlanContent kind={view.kind} content={view.content} />
            {canWrite && (
              <div className="flex flex-wrap justify-end gap-2">
                <Button variant="ghost" onClick={() => { if (confirm("Remove this plan from the library? Members who already have it keep their copy.")) api(`/workout-templates/${view.id}`, { method: "PATCH", body: { is_active: false } }).then(() => { toast.success("Removed from library"); setView(null); list.reload(); }); }}>Remove</Button>
                <Button variant="secondary" onClick={() => { setEdit(view); setView(null); }}>Edit</Button>
                <Button onClick={() => { setGive(view); setView(null); }}><Send className="h-4 w-4" />Give to member</Button>
              </div>
            )}
          </div>
        )}
      </Modal>
      <TemplateForm value={edit} onClose={() => setEdit(null)} onDone={() => { setEdit(null); list.reload(); }} />
      <GivePlan template={give} onClose={() => setGive(null)} />
    </>
  );
}

function TemplateForm({ value, onClose, onDone }: { value: Partial<Template> | null; onClose: () => void; onDone: () => void }) {
  const [f, setF] = useState<Partial<Template>>({});
  const [key, setKey] = useState<unknown>(null);
  if (value !== key) { setKey(value); setF(value ?? {}); }
  const { busy, error, run } = useSubmit();
  const kind = f.kind ?? "workout";
  return (
    <Modal open={!!value} onClose={onClose} wide title={f.id ? "Edit plan" : kind === "diet" ? "New diet chart" : "New workout"}>
      <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); run(async () => {
        const body = { name: f.name, level: f.level ?? "beginner", goal: f.goal ?? "", description: f.description ?? "", content: cleanContent(kind, f.content ?? {}) };
        if (f.id) await api(`/workout-templates/${f.id}`, { method: "PATCH", body }); else await api("/workout-templates", { body: { ...body, kind } });
        toast.success("Plan saved"); onDone();
      }); }}>
        <div className="grid gap-4 sm:grid-cols-3">
          <div className="sm:col-span-3"><Field label="Name"><Input value={f.name ?? ""} onChange={(e) => setF({ ...f, name: e.target.value })} required minLength={2} placeholder={kind === "diet" ? "Fat loss – veg" : "Beginner full body"} /></Field></div>
          <Field label="Level"><Select value={f.level ?? "beginner"} onChange={(e) => setF({ ...f, level: e.target.value })}>{Object.entries(LEVEL).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</Select></Field>
          <div className="sm:col-span-2"><Field label="Goal" optional><Input value={f.goal ?? ""} onChange={(e) => setF({ ...f, goal: e.target.value })} placeholder="fat loss, muscle gain…" maxLength={40} /></Field></div>
          <div className="sm:col-span-3"><Field label="Short note" optional><Textarea rows={2} value={f.description ?? ""} onChange={(e) => setF({ ...f, description: e.target.value })} placeholder="Mon / Wed / Fri. Drink 3 litres of water." /></Field></div>
        </div>
        <Field label={kind === "diet" ? "Meals" : "Days and exercises"}><PlanEditor kind={kind} value={f.content ?? emptyContent(kind)} onChange={(content) => setF({ ...f, content })} /></Field>
        <ErrorBox error={error} /><Button className="w-full" loading={busy}>Save plan</Button>
      </form>
    </Modal>
  );
}

/** Pick a member and give them a copy of this template. */
function GivePlan({ template, onClose }: { template: Template | null; onClose: () => void }) {
  const [m, setM] = useState<PickedMember | null>(null);
  const [notes, setNotes] = useState("");
  const { busy, error, run } = useSubmit();
  const close = () => { setM(null); setNotes(""); onClose(); };
  return (
    <Modal open={!!template} onClose={close} title="Give plan to a member" subtitle={template ? `${template.name}. It replaces their current ${template.kind === "diet" ? "diet chart" : "workout"}.` : undefined}>
      <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); run(async () => {
        if (!m || !template) return;
        await api(`/members/${m.id}/plans`, { body: { template_id: template.id, notes } });
        toast.success("Plan given", `${m.full_name} can see it in their app now`); close();
      }); }}>
        <Field label="Member"><MemberPicker value={m} onChange={setM} /></Field>
        <Field label="Note for the member" optional><Textarea rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="Start with light weights for the first 2 weeks" /></Field>
        <ErrorBox error={error} /><Button className="w-full" disabled={!m} loading={busy}><Send className="h-4 w-4" />Give plan</Button>
      </form>
    </Modal>
  );
}
