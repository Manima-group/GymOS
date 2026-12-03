"use client";
import { BarChart3, Dumbbell, Package, Plus, UserCheck } from "lucide-react";
import { useState } from "react";
import { PtCard, type PtPackage, type PtSub } from "@/components/pt-card";
import { Locked, PageHeader } from "@/components/shell";
import { Tabs } from "@/components/tabs";
import { toast } from "@/components/toast";
import { AffixInput, Badge, Button, Card, Empty, ErrorBox, Field, Input, Modal, Spinner, Table, Td, cx, useLoad, useSubmit } from "@/components/ui";
import { api, inr } from "@/lib/api";
import { useSession } from "@/lib/session";

export default function Trainers() {
  const { has, org } = useSession();
  const isTrainer = org?.role === "trainer";
  const [tab, setTab] = useState<"clients" | "packages" | "report">("clients");
  if (!has("trainers")) return <Locked feature="trainers" />;
  return (
    <>
      <PageHeader title={isTrainer ? "My PT clients" : "Personal training"}
        subtitle={isTrainer ? "Tap “Session done” after each training session." : "Sell PT packages, see each trainer's clients and track sessions."} />
      {!isTrainer && (
        <Tabs id="pt" value={tab} onChange={setTab} tabs={[
          { key: "clients", label: "Clients", icon: UserCheck }, { key: "packages", label: "Packages", icon: Package },
          { key: "report", label: "Trainer report", icon: BarChart3 },
        ]} />
      )}
      {tab === "clients" && <Clients />}
      {tab === "packages" && <Packages />}
      {tab === "report" && <Report />}
    </>
  );
}

function Clients() {
  const list = useLoad<PtSub[]>(() => api("/pt/subscriptions"));
  if (list.loading && !list.data) return <Spinner />;
  if (!list.data?.length) return <Empty icon={Dumbbell} title="No PT clients yet">Sell a PT package from a member&apos;s page. Their sessions show up here.</Empty>;
  return (
    <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
      {list.data.map((s) => <PtCard key={s.id} s={s} onChange={list.reload} />)}
    </div>
  );
}

function Packages() {
  const list = useLoad<PtPackage[]>(() => api("/pt/packages", { params: { include_inactive: true } }));
  const [edit, setEdit] = useState<Partial<PtPackage> | null>(null);
  const { busy, error, run } = useSubmit();
  return (
    <>
      <div className="mb-4 flex justify-end"><Button onClick={() => setEdit({ sessions: 12, validity_days: 45 })}><Plus className="h-4 w-4" />New package</Button></div>
      {list.loading && !list.data ? <Spinner /> : list.data?.length ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {list.data.map((p) => (
            <Card key={p.id} className={cx(!p.is_active && "opacity-60")}>
              <div className="flex items-start justify-between"><div className="font-bold">{p.name}</div>{!p.is_active && <Badge>Hidden</Badge>}</div>
              <div className="mt-1 text-sm text-slate-500">{p.sessions} sessions in {p.validity_days} days</div>
              <div className="mt-3 font-display text-2xl font-bold">{inr(p.price)}</div>
              <div className="mt-4 flex gap-2">
                <Button size="sm" variant="secondary" onClick={() => setEdit(p)}>Edit</Button>
                <Button size="sm" variant="ghost" onClick={() => api(`/pt/packages/${p.id}`, { method: "PATCH", body: { is_active: !p.is_active } }).then(list.reload)}>{p.is_active ? "Hide" : "Show"}</Button>
              </div>
            </Card>
          ))}
        </div>
      ) : <Empty icon={Package} title="No PT packages yet" action={<Button onClick={() => setEdit({ name: "12 sessions", sessions: 12, validity_days: 45 })}><Plus className="h-4 w-4" />Create one</Button>}>For example: 12 sessions in 45 days for ₹6,000.</Empty>}
      <Modal open={!!edit} onClose={() => setEdit(null)} title={edit?.id ? "Edit PT package" : "New PT package"}>
        {edit && (
          <form className="grid gap-4 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); run(async () => {
            const body = { name: edit.name, sessions: Number(edit.sessions), validity_days: Number(edit.validity_days), price: Number(edit.price), description: edit.description ?? "" };
            if (edit.id) await api(`/pt/packages/${edit.id}`, { method: "PATCH", body }); else await api("/pt/packages", { body });
            toast.success("Package saved"); setEdit(null); list.reload();
          }); }}>
            <div className="sm:col-span-2"><Field label="Name"><Input value={edit.name ?? ""} onChange={(e) => setEdit({ ...edit, name: e.target.value })} required placeholder="12 sessions" /></Field></div>
            <Field label="Number of sessions"><Input type="number" min={1} value={edit.sessions ?? ""} onChange={(e) => setEdit({ ...edit, sessions: Number(e.target.value) })} required /></Field>
            <Field label="Must be used within"><AffixInput type="number" min={1} suffix="days" value={edit.validity_days ?? ""} onChange={(e) => setEdit({ ...edit, validity_days: Number(e.target.value) })} required /></Field>
            <div className="sm:col-span-2"><Field label="Price"><AffixInput prefix="₹" type="number" min={0} value={edit.price ?? ""} onChange={(e) => setEdit({ ...edit, price: Number(e.target.value) })} required /></Field></div>
            <div className="space-y-3 sm:col-span-2"><ErrorBox error={error} /><Button className="w-full" loading={busy}>Save package</Button></div>
          </form>
        )}
      </Modal>
    </>
  );
}

function Report() {
  const [month, setMonth] = useState(new Date().toLocaleDateString("en-CA").slice(0, 7));
  const r = useLoad<{ trainers: { trainer_user_id: number; name: string; active_clients: number; sessions_this_month: number; pt_sales: number; pt_collected: number }[] }>(
    () => api("/reports/trainers", { params: { month } }), [month]);
  return (
    <Card title="How each trainer is doing" action={<Input type="month" aria-label="Month" value={month} onChange={(e) => setMonth(e.target.value)} className="w-44" />}>
      {r.loading && !r.data ? <Spinner /> : r.data?.trainers.length ? (
        <Table head={["Trainer", "Active clients", "Sessions this month", "PT sold", "Collected"]}>
          {r.data.trainers.map((t) => (
            <tr key={t.trainer_user_id}><Td className="font-semibold">{t.name}</Td><Td>{t.active_clients}</Td><Td>{t.sessions_this_month}</Td><Td>{inr(t.pt_sales)}</Td><Td>{inr(t.pt_collected)}</Td></tr>
          ))}
        </Table>
      ) : <p className="text-sm text-slate-500">Add staff with the Trainer role to see them here.</p>}
    </Card>
  );
}
