"use client";
import { useState } from "react";
import { CalendarPlus, Footprints, Plus, Receipt, Ticket } from "lucide-react";
import { AddonsCard, ExtendAllModal } from "@/components/membership-actions";
import { PageHeader } from "@/components/shell";
import { Badge, Button, Card, ChoiceCards, Empty, ErrorBox, Field, Input, Modal, Spinner, Toggle, useLoad, useSubmit } from "@/components/ui";
import { api, inr } from "@/lib/api";
import { useSession } from "@/lib/session";

type Plan = { id: number; name: string; duration_days: number; price: number; all_branch_access: boolean; max_freeze_days: number; is_active: boolean; description: string;
  admission_fee: number; visit_limit: number | null; tax_inclusive: boolean };
const PRESETS = [["Monthly", 30], ["Quarterly", 90], ["Half-yearly", 180], ["Yearly", 365]] as const;

export default function Plans() {
  const { has, org } = useSession();
  const list = useLoad(() => api("/membership-plans", { params: { include_inactive: true } }));
  const settings = useLoad<{ tax_percent: number }>(() => api("/settings"));
  const [edit, setEdit] = useState<Partial<Plan> | null>(null);
  const [kind, setKind] = useState<"time" | "visits">("time");
  const [extendAll, setExtendAll] = useState(false);
  const { busy, error, run } = useSubmit();
  const rate = Number(settings.data?.tax_percent ?? 0);
  const tools = has("membership_tools");

  const open = (p: Partial<Plan>) => { setEdit(p); setKind(p.visit_limit ? "visits" : "time"); };
  const save = (e: React.FormEvent) => {
    e.preventDefault();
    run(async () => {
      const body = { name: edit!.name, duration_days: Number(edit!.duration_days), price: Number(edit!.price),
        all_branch_access: !!edit!.all_branch_access, max_freeze_days: Number(edit!.max_freeze_days || 0), description: edit!.description ?? "",
        tax_inclusive: edit!.tax_inclusive ?? true,
        ...(tools ? { admission_fee: Number(edit!.admission_fee || 0) } : {}),
        ...(has("visit_plans") ? { visit_limit: kind === "visits" ? Number(edit!.visit_limit) || null : null } : {}) };
      if (edit!.id) await api(`/membership-plans/${edit!.id}`, { method: "PATCH", body });
      else await api("/membership-plans", { body });
      setEdit(null); list.reload();
    });
  };
  const toggle = (p: Plan) => api(`/membership-plans/${p.id}`, { method: "PATCH", body: { is_active: !p.is_active } }).then(list.reload);

  return (
    <>
      <PageHeader title="Membership plans" subtitle="What you sell to your members"
        action={<div className="flex flex-wrap gap-2">
          {tools && <Button variant="secondary" onClick={() => setExtendAll(true)}><CalendarPlus className="h-4 w-4" />Add days for everyone</Button>}
          <Button onClick={() => open({ duration_days: 30, max_freeze_days: 0, tax_inclusive: true })}><Plus className="h-4 w-4" />New plan</Button>
        </div>} />
      <div className={tools ? "grid gap-6 xl:grid-cols-[1fr_340px]" : ""}>
        {list.loading && !list.data ? <Spinner /> : list.data?.length ? (
          <div className="grid content-start gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-2 2xl:grid-cols-3">
            {list.data.map((p: Plan) => (
              <Card key={p.id} className={p.is_active ? "" : "opacity-60"}>
                <div className="flex items-start justify-between">
                  <div><div className="font-semibold">{p.name}</div><div className="text-sm text-slate-500">{p.duration_days} days{p.visit_limit ? ` · ${p.visit_limit} visits` : ""}</div></div>
                  {!p.is_active && <Badge>Hidden</Badge>}
                </div>
                <div className="my-3 font-display text-2xl font-bold">{inr(p.price)}{!p.tax_inclusive && rate > 0 && <span className="ml-1.5 text-sm font-medium text-slate-500">+ {rate}% GST</span>}</div>
                <div className="flex flex-wrap gap-1.5 text-xs">
                  {p.visit_limit && <Badge tone="orange"><Footprints className="h-3 w-3" />{p.visit_limit} visits</Badge>}
                  {Number(p.admission_fee) > 0 && <Badge tone="slate"><Ticket className="h-3 w-3" />{inr(p.admission_fee)} admission</Badge>}
                  {p.all_branch_access && <Badge tone="blue">All branches</Badge>}
                  {p.max_freeze_days > 0 && <Badge tone="blue">{p.max_freeze_days}d freeze</Badge>}
                </div>
                <div className="mt-4 flex gap-2">
                  <Button size="sm" variant="secondary" onClick={() => open(p)}>Edit</Button>
                  <Button size="sm" variant="ghost" onClick={() => toggle(p)}>{p.is_active ? "Hide" : "Show"}</Button>
                </div>
              </Card>
            ))}
          </div>
        ) : <Empty>No plans yet. Create Monthly / Quarterly / Yearly plans to start selling memberships.</Empty>}
        {tools && <div className="space-y-6"><AddonsCard /></div>}
      </div>

      <Modal open={!!edit} onClose={() => setEdit(null)} title={edit?.id ? "Edit plan" : "New plan"}>
        {edit && (
          <form onSubmit={save} className="space-y-4">
            {has("visit_plans") && (
              <ChoiceCards value={kind} onChange={setKind} options={[
                { value: "time", label: "By time", description: "Unlimited visits until the end date" },
                { value: "visits", label: "By visits", description: "A set number of check-ins", icon: Footprints },
              ]} />
            )}
            {!edit.id && (
              <div className="flex flex-wrap gap-2">
                {PRESETS.map(([n, d]) => <Button key={n} type="button" size="sm" variant="secondary" onClick={() => setEdit({ ...edit, name: n, duration_days: d })}>{n}</Button>)}
              </div>
            )}
            <Field label="Name"><Input value={edit.name ?? ""} onChange={(e) => setEdit({ ...edit, name: e.target.value })} placeholder={kind === "visits" ? "20 visits pack" : "Monthly"} required /></Field>
            <div className="grid grid-cols-2 gap-4">
              {kind === "visits" && <Field label="Visits allowed"><Input type="number" min={1} max={1000} value={edit.visit_limit ?? ""} onChange={(e) => setEdit({ ...edit, visit_limit: Number(e.target.value) })} required /></Field>}
              <Field label={kind === "visits" ? "Use within (days)" : "Duration (days)"}><Input type="number" min={1} value={edit.duration_days ?? ""} onChange={(e) => setEdit({ ...edit, duration_days: Number(e.target.value) })} required /></Field>
              <Field label="Price (₹)"><Input type="number" min={0} value={edit.price ?? ""} onChange={(e) => setEdit({ ...edit, price: Number(e.target.value) })} required /></Field>
              {tools && <Field label="Admission fee (₹)" optional hint="First membership only"><Input type="number" min={0} value={edit.admission_fee ?? ""} onChange={(e) => setEdit({ ...edit, admission_fee: Number(e.target.value) })} /></Field>}
              {has("membership_freeze") && <Field label="Max freeze days"><Input type="number" min={0} value={edit.max_freeze_days ?? 0} onChange={(e) => setEdit({ ...edit, max_freeze_days: Number(e.target.value) })} /></Field>}
            </div>
            {rate > 0 && (
              <div className="rounded-2xl bg-slate-50 p-4 ring-1 ring-slate-200/70">
                <Toggle checked={edit.tax_inclusive ?? true} onChange={(v) => setEdit({ ...edit, tax_inclusive: v })}
                  label={<span className="flex items-center gap-1.5"><Receipt className="h-4 w-4 text-slate-400" />Price includes {rate}% GST</span>}
                  description={(edit.tax_inclusive ?? true) ? `Member pays ${inr(edit.price ?? 0)}` : `Member pays ${inr(Math.round(Number(edit.price ?? 0) * (100 + rate)) / 100)} (GST added on top)`} />
              </div>
            )}
            {org?.type === "multi" && (
              <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={!!edit.all_branch_access} onChange={(e) => setEdit({ ...edit, all_branch_access: e.target.checked })} />Valid at all branches</label>
            )}
            <ErrorBox error={error} />
            <Button className="w-full" loading={busy}>Save plan</Button>
          </form>
        )}
      </Modal>
      <ExtendAllModal open={extendAll} onClose={() => setExtendAll(false)} />
    </>
  );
}
