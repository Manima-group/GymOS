"use client";
import { useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { CalendarCheck, CheckCircle2, LogOut, Search } from "lucide-react";
import { toast } from "@/components/toast";
import { PageHeader } from "@/components/shell";
import { Badge, Button, Card, Empty, ErrorBox, Input, Spinner, Table, Td, useLoad, useSubmit } from "@/components/ui";
import { api, fmtTime } from "@/lib/api";
import { memberId, useSession } from "@/lib/session";

type Row = { id: number; member_name: string | null; member_code: string | null; staff_name: string | null; check_in_at: string; check_out_at: string | null; method: string };

export default function Attendance() {
  const { has, org } = useSession();
  const today = new Date().toISOString().slice(0, 10);
  const [day, setDay] = useState(today);
  const list = useLoad(() => api("/attendance", { params: { day } }), [day]);
  const [q, setQ] = useState("");
  const found = useLoad(() => (q.length >= 2 ? api("/members", { params: { q, size: 6 } }) : Promise.resolve(null)), [q]);
  const [ok, setOk] = useState<string | null>(null);
  const { error, run } = useSubmit();

  const [lastId, setLastId] = useState<number | null>(null);
  const checkin = (id: number, force = false) => run(async () => {
    setLastId(id);
    const r = await api("/attendance/checkin", { body: { member_id: id, force } });
    if (r.warning) toast.error(`${r.member.name} is in, but has dues`, r.warning); else toast.success(`${r.member.name} is in`);
    setOk(`${r.member.name} checked in${r.duplicate ? " (already in)" : ""}${r.subscription ? ` • ${r.subscription.visits_allowed ? `${r.subscription.visits_left} visits` : `${r.subscription.days_left} days`} left` : ""}`);
    setQ(""); list.reload();
  });
  const canForce = org && ["owner", "manager", "front_desk"].includes(org.role);

  return (
    <>
      <PageHeader title="Check-ins" subtitle="Members scan the QR poster with their phone. You can also check someone in here by typing their name."
        action={has("staff_attendance") && <Button variant="secondary" onClick={() => api("/attendance/staff/checkin", { method: "POST" }).then(list.reload)}>My staff check-in/out</Button>} />
      <div className="grid gap-6 lg:grid-cols-3">
        <Card title="Quick check-in">
          <div className="relative">
            <Search className="absolute left-3.5 top-3.5 h-4 w-4 text-slate-400" />
            <Input aria-label="Find member" autoFocus placeholder="Name, phone or ID" className="pl-9" value={q} onChange={(e) => { setQ(e.target.value); setOk(null); }} />
          </div>
          <ul className="mt-3 divide-y divide-slate-100">
            {found.data?.items.map((m: { id: number; full_name: string; member_code: string; subscription: { days_left: number } | null }) => (
              <li key={m.id} className="flex items-center justify-between py-2">
                <div><div className="text-sm font-medium">{m.full_name}</div><div className="font-mono text-xs text-slate-500">{memberId(org, m.member_code)}</div></div>
                <Button size="sm" onClick={() => checkin(m.id)}>Check in</Button>
              </li>
            ))}
          </ul>
          <AnimatePresence>
            {ok && (
              <motion.div initial={{ opacity: 0, scale: 0.95 }} animate={{ opacity: 1, scale: 1 }} exit={{ opacity: 0 }}
                className="mt-3 flex items-center gap-2.5 rounded-2xl bg-emerald-50 p-3.5 text-sm font-medium text-emerald-800 ring-1 ring-emerald-200">
                <motion.span initial={{ scale: 0, rotate: -45 }} animate={{ scale: 1, rotate: 0 }} transition={{ type: "spring", stiffness: 500, damping: 18 }}>
                  <CheckCircle2 className="h-5 w-5 text-emerald-600" />
                </motion.span>{ok}
              </motion.div>
            )}
          </AnimatePresence>
          {!q && !ok && <p className="mt-3 text-xs text-slate-400">Type at least 2 letters of a name or the last digits of a phone number.</p>}
          <div className="mt-3"><ErrorBox error={error} /></div>
          {!!error && canForce && (error as { code?: string }).code === "membership_expired" && (
            <p className="mt-2 text-xs text-slate-500">Membership expired. Renew it from the member&apos;s page before letting them in.</p>
          )}
          {!!error && ["dues_overdue", "no_visits_left"].includes((error as { code?: string }).code ?? "") && lastId && ["owner", "manager"].includes(org?.role ?? "") && (
            <Button size="sm" variant="secondary" className="mt-2" onClick={() => checkin(lastId, true)}>Let them in anyway</Button>
          )}
        </Card>
        <Card title={`Visits (${list.data?.length ?? 0})`} className="lg:col-span-2"
          action={<Input type="date" value={day} max={today} onChange={(e) => setDay(e.target.value)} className="w-40" aria-label="Day" />}>
          {list.loading && !list.data ? <Spinner /> : list.data?.length ? (
            <Table head={["Who", "In", "Out", "Via"]}>
              {list.data.map((a: Row) => (
                <tr key={a.id}>
                  <Td><div className="font-medium">{a.member_name ?? a.staff_name}</div><div className="text-xs text-slate-500">{a.member_code ? memberId(org, a.member_code) : "Staff"}</div></Td>
                  <Td>{fmtTime(a.check_in_at)}</Td>
                  <Td>{a.check_out_at ? fmtTime(a.check_out_at) : (
                    <Button size="sm" variant="ghost" onClick={() => api(`/attendance/${a.id}/checkout`, { method: "POST" }).then(list.reload)}><LogOut className="h-3.5 w-3.5" />Out</Button>)}</Td>
                  <Td><Badge tone={a.method.startsWith("qr") ? "green" : "slate"}>{a.method.replace("_", " ")}</Badge></Td>
                </tr>
              ))}
            </Table>
          ) : <Empty icon={CalendarCheck} title="No check-ins yet">When members scan the QR poster, they show up here instantly.</Empty>}
        </Card>
      </div>
    </>
  );
}
