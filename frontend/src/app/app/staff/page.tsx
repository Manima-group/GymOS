"use client";
import { useState } from "react";
import { BarChart3, Plus, ShieldCheck, UsersRound } from "lucide-react";
import { PageHeader } from "@/components/shell";
import { Badge, Button, Card, Empty, ErrorBox, Field, Input, Modal, Select, Spinner, Table, Td, useLoad, useSubmit } from "@/components/ui";
import { api } from "@/lib/api";
import { ROLE_LABEL, useSession } from "@/lib/session";
import { toast } from "@/components/toast";
import { Tabs } from "@/components/tabs";
import { PermissionsModal, Scorecard, type StaffRow } from "@/components/staff-tools";

type S = StaffRow;

export default function Staff() {
  const { org, has } = useSession();
  const [tab, setTab] = useState<"team" | "score">("team");
  const [perms, setPerms] = useState<S | null>(null);
  const list = useLoad(() => api("/staff"));
  const branches = useLoad(() => api("/branches"));
  const [open, setOpen] = useState(false);
  const [f, setF] = useState({ full_name: "", phone: "", email: "", password: "", role: "front_desk", branch_id: "" });
  const { busy, error, run } = useSubmit();
  const isOwner = org?.role === "owner";
  const bname = (id: number | null) => (id ? branches.data?.find((b: { id: number }) => b.id === id)?.name : "All branches");
  const showScore = has("staff_scorecard") && (isOwner || org?.role === "manager");

  return (
    <>
      <PageHeader title="Staff" subtitle={`Each role sees only what it needs. Staff log in with gym code ${org?.gym_code ?? ""}.`}
        action={isOwner && <Button onClick={() => setOpen(true)}><Plus className="h-4 w-4" />Add staff</Button>} />
      {showScore && <Tabs id="staff" value={tab} onChange={setTab} tabs={[{ key: "team", label: "Team", icon: UsersRound }, { key: "score", label: "Scorecard", icon: BarChart3 }]} />}
      {tab === "score" && showScore ? <Scorecard /> : <Card>
        {list.loading && !list.data ? <Spinner /> : list.data?.length ? (
          <Table head={["Name", "Staff ID", "Login", "Role", "Branch", ""]}>
            {list.data.map((s: S) => (
              <tr key={s.id}>
                <Td className="font-medium">{s.full_name}</Td>
                <Td><span className="font-mono text-xs font-semibold text-slate-600">{s.staff_id ?? "—"}</span></Td>
                <Td>{s.email ?? s.phone}</Td>
                <Td>
                  <div className="flex flex-wrap items-center gap-1.5">
                    <Badge tone={s.role === "owner" ? "orange" : "slate"}>{ROLE_LABEL[s.role]}</Badge>
                    {has("staff_permissions") && ((s.grants?.length ?? 0) + (s.revokes?.length ?? 0) > 0) && (
                      <span className="text-xs font-semibold text-brand-700" title="Custom permissions">
                        {s.grants?.length ? `+${s.grants.length}` : ""}{s.grants?.length && s.revokes?.length ? " / " : ""}{s.revokes?.length ? `−${s.revokes.length}` : ""}
                      </span>)}
                  </div>
                </Td>
                <Td>{bname(s.branch_id)}</Td>
                <Td>{isOwner && s.role !== "owner" && (
                  <div className="flex justify-end gap-1">
                    {has("staff_permissions") && (
                      <Button size="sm" variant="ghost" onClick={() => setPerms(s)}><ShieldCheck className="h-4 w-4" />Permissions</Button>
                    )}
                    <Button size="sm" variant="ghost" title="Log this person out of every phone and computer now"
                      onClick={() => window.confirm(`Log ${s.full_name} out of every device now?`) && api(`/staff/${s.id}/sign-out`, { body: {} }).then(() => toast.success(`${s.full_name} has been logged out everywhere`))}>
                      Sign out
                    </Button>
                    <Button size="sm" variant="ghost" onClick={() => api(`/staff/${s.id}`, { method: "PATCH", body: { is_active: !s.is_active } }).then(list.reload)}>
                      {s.is_active ? "Disable" : "Enable"}
                    </Button>
                  </div>)}</Td>
              </tr>
            ))}
          </Table>
        ) : <Empty>No staff yet.</Empty>}
      </Card>}
      {perms && <PermissionsModal staff={perms} onClose={() => setPerms(null)} onSaved={list.reload} />}
      <Modal open={open} onClose={() => setOpen(false)} title="Add staff member">
        <form className="grid gap-4 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); run(async () => {
          await api("/staff", { body: { ...f, email: f.email || undefined, branch_id: f.branch_id ? Number(f.branch_id) : null } });
          setOpen(false); list.reload();
        }); }}>
          <Field label="Name"><Input value={f.full_name} onChange={(e) => setF({ ...f, full_name: e.target.value })} required /></Field>
          <Field label="Mobile (login)"><Input value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} required /></Field>
          <Field label="Email (optional)"><Input type="email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} /></Field>
          <Field label="Temporary password"><Input type="password" minLength={8} value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} required /></Field>
          <Field label="Role">
            <Select value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })}>
              {["manager", "front_desk", "trainer", "accountant"].map((r) => <option key={r} value={r}>{ROLE_LABEL[r]}</option>)}
            </Select>
          </Field>
          <Field label="Branch">
            <Select value={f.branch_id} onChange={(e) => setF({ ...f, branch_id: e.target.value })}>
              <option value="">All branches</option>
              {branches.data?.map((b: { id: number; name: string }) => <option key={b.id} value={b.id}>{b.name}</option>)}
            </Select>
          </Field>
          <div className="space-y-3 sm:col-span-2"><ErrorBox error={error} /><Button className="w-full" loading={busy}>Add</Button></div>
        </form>
      </Modal>
    </>
  );
}
