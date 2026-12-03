"use client";
import { Download, Receipt, RotateCcw, Undo2, Wallet } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { PageHeader } from "@/components/shell";
import { toast } from "@/components/toast";
import {
  AffixInput, Badge, Button, Card, Empty, ErrorBox, Field, Input, Modal, Select, Spinner, Stat, Table, Td, useLoad, useSubmit,
} from "@/components/ui";
import { api, fmtDate, inr, openAuthed } from "@/lib/api";
import { useSession } from "@/lib/session";

type P = { id: number; invoice_no: string; member_id: number; amount: number; method: string; paid_at: string; reference: string | null;
  status: "paid" | "refunded" | "void"; refunded_amount: number; net_amount: number; void_reason: string | null };

const STATUS: Record<string, { label: string; tone: "green" | "amber" | "red" }> = {
  paid: { label: "Paid", tone: "green" }, refunded: { label: "Refunded", tone: "amber" }, void: { label: "Cancelled", tone: "red" },
};

export default function Payments() {
  const { has, org } = useSession();
  const now = new Date();
  const [from, setFrom] = useState(new Date(now.getFullYear(), now.getMonth(), 1).toLocaleDateString("en-CA"));
  const [to, setTo] = useState(now.toLocaleDateString("en-CA"));
  const [method, setMethod] = useState("");
  const [status, setStatus] = useState("");
  const list = useLoad(() => api("/payments", { params: { date_from: from, date_to: to, method, status } }), [from, to, method, status]);
  const [fix, setFix] = useState<{ p: P; kind: "void" | "refund" } | null>(null);
  const canFix = !!org && ["owner", "manager", "accountant"].includes(org.role);

  return (
    <>
      <PageHeader title="Payments" subtitle="Every payment with its receipt. Made a mistake? Cancel it or give a refund from here."
        action={has("data_export") && (
          <Button variant="secondary" onClick={() => openAuthed(`/exports/payments.xlsx?date_from=${from}&date_to=${to}`, `payments-${from}-to-${to}.xlsx`)}>
            <Download className="h-4 w-4" />Download Excel
          </Button>
        )} />
      {has("cash_summary") && <CashSummary />}
      <div className="mb-5 flex flex-wrap gap-3">
        <Input type="date" aria-label="From" value={from} onChange={(e) => setFrom(e.target.value)} className="w-44" />
        <Input type="date" aria-label="To" value={to} onChange={(e) => setTo(e.target.value)} className="w-44" />
        <Select aria-label="Method" value={method} onChange={(e) => setMethod(e.target.value)} className="w-40">
          <option value="">All methods</option>{["cash", "upi", "card", "bank", "online"].map((m) => <option key={m} value={m}>{m.toUpperCase()}</option>)}
        </Select>
        <Select aria-label="Status" value={status} onChange={(e) => setStatus(e.target.value)} className="w-40">
          <option value="">Any status</option><option value="paid">Paid</option><option value="refunded">Refunded</option><option value="void">Cancelled</option>
        </Select>
      </div>
      <ErrorBox error={list.error} />
      {list.data && (
        <div className="mb-5 grid grid-cols-2 gap-4 sm:max-w-md">
          <Stat label="Collected" tone="brand" value={inr(list.data.total_amount)} icon={<Wallet className="h-4 w-4" />} />
          <Stat label="Payments" value={list.data.count} icon={<Receipt className="h-4 w-4" />} />
        </div>
      )}
      <Card>
        {list.loading && !list.data ? <Spinner /> : list.data?.items.length ? (
          <Table head={["Receipt no.", "Date", "Member", "Method", "Amount", "Status", ""]}>
            {list.data.items.map((p: P) => {
              const st = STATUS[p.status] ?? STATUS.paid;
              return (
                <tr key={p.id} className={p.status === "void" ? "opacity-60" : ""}>
                  <Td className="font-mono text-xs">{p.invoice_no}</Td><Td>{fmtDate(p.paid_at)}</Td>
                  <Td><Link className="font-semibold text-brand-600" href={`/app/members/${p.member_id}`}>View member</Link></Td>
                  <Td className="uppercase">{p.method}</Td>
                  <Td>
                    <div className={p.status === "void" ? "font-semibold line-through" : "font-semibold"}>{inr(p.amount)}</div>
                    {Number(p.refunded_amount) > 0 && <div className="text-xs text-amber-700">−{inr(p.refunded_amount)} refunded</div>}
                  </Td>
                  <Td><Badge tone={st.tone} dot>{st.label}</Badge>{p.void_reason && <div className="mt-1 max-w-40 truncate text-xs text-slate-400" title={p.void_reason}>{p.void_reason}</div>}</Td>
                  <Td>
                    <div className="flex justify-end gap-1">
                      {has("invoices") && <Button size="sm" variant="ghost" title="Receipt" aria-label="Receipt" onClick={() => openAuthed(`/payments/${p.id}/receipt`)}><Receipt className="h-4 w-4" /></Button>}
                      {canFix && p.status !== "void" && Number(p.refunded_amount) === 0 && (
                        <Button size="sm" variant="ghost" title="Cancel this entry (it was a mistake)" onClick={() => setFix({ p, kind: "void" })}><Undo2 className="h-4 w-4" />Cancel</Button>
                      )}
                      {canFix && p.status === "paid" && (
                        <Button size="sm" variant="ghost" title="Give money back" onClick={() => setFix({ p, kind: "refund" })}><RotateCcw className="h-4 w-4" />Refund</Button>
                      )}
                    </div>
                  </Td>
                </tr>
              );
            })}
          </Table>
        ) : <Empty title="No payments in this period">Payments you record on a member&apos;s page show up here with their receipt.</Empty>}
      </Card>
      <FixPayment fix={fix} onClose={() => setFix(null)} onDone={() => { setFix(null); list.reload(); }} />
    </>
  );
}

function FixPayment({ fix, onClose, onDone }: { fix: { p: P; kind: "void" | "refund" } | null; onClose: () => void; onDone: () => void }) {
  const [reason, setReason] = useState("");
  const [amount, setAmount] = useState("");
  const { busy, error, run } = useSubmit();
  const left = fix ? Number(fix.p.amount) - Number(fix.p.refunded_amount) : 0;
  const isVoid = fix?.kind === "void";
  return (
    <Modal open={!!fix} onClose={onClose} title={isVoid ? "Cancel this payment?" : "Refund money"}
      subtitle={isVoid ? "Use this when the entry was a mistake (wrong member, wrong amount). The member's due goes back up and the receipt shows CANCELLED."
        : "Use this when you give money back to the member. The amount comes off your collections."}>
      {fix && (
        <form className="space-y-5" onSubmit={(e) => { e.preventDefault(); run(async () => {
          if (isVoid) await api(`/payments/${fix.p.id}/void`, { body: { reason } });
          else await api(`/payments/${fix.p.id}/refund`, { body: { amount: Number(amount || left), reason } });
          toast.success(isVoid ? "Payment cancelled" : "Refund recorded", `Receipt ${fix.p.invoice_no}`);
          setReason(""); setAmount(""); onDone();
        }); }}>
          <div className="flex items-center justify-between rounded-2xl bg-slate-50 p-4 text-sm">
            <span className="font-mono text-xs text-slate-500">{fix.p.invoice_no}</span><span className="font-display text-lg font-bold">{inr(fix.p.amount)}</span>
          </div>
          {!isVoid && <Field label="How much are you giving back?" hint={`Up to ${inr(left)}`}><AffixInput prefix="₹" type="number" min={1} max={left} step="0.01" placeholder={String(left)} value={amount} onChange={(e) => setAmount(e.target.value)} /></Field>}
          <Field label="Reason" hint="Saved in the history so everyone knows why"><Input value={reason} onChange={(e) => setReason(e.target.value)} required minLength={3} placeholder={isVoid ? "Entered for the wrong member" : "Member moved to another city"} /></Field>
          <ErrorBox error={error} />
          <div className="flex justify-end gap-2">
            <Button type="button" variant="ghost" onClick={onClose}>Keep it</Button>
            <Button variant="danger" loading={busy}>{isVoid ? "Cancel payment" : "Record refund"}</Button>
          </div>
        </form>
      )}
    </Modal>
  );
}

type Cash = { cash_in_hand: number; total: number; by_method: Record<string, number>; scope: string;
  staff: { user_id: number | null; name: string; total: number; by_method: Record<string, number>; payments: number }[] };

function CashSummary() {
  const [day, setDay] = useState(new Date().toLocaleDateString("en-CA"));
  const c = useLoad<Cash>(() => api("/reports/cash-summary", { params: { day } }), [day]);
  return (
    <Card title="Money collected today" subtitle={c.data?.scope === "mine" ? "What you collected" : "By each staff member, after cancellations and refunds"} className="mb-6"
      action={<Input type="date" aria-label="Day" value={day} max={new Date().toLocaleDateString("en-CA")} onChange={(e) => setDay(e.target.value)} className="w-44" />}>
      {c.loading && !c.data ? <Spinner /> : c.data && (
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <div className="rounded-2xl bg-emerald-50 p-4"><div className="text-xs font-semibold text-emerald-700">Cash in hand</div><div className="mt-1 font-display text-2xl font-bold text-emerald-900">{inr(c.data.cash_in_hand)}</div></div>
            {["upi", "card", "online"].map((m) => (
              <div key={m} className="rounded-2xl bg-slate-50 p-4"><div className="text-xs font-semibold uppercase text-slate-500">{m}</div><div className="mt-1 font-display text-2xl font-bold">{inr(c.data!.by_method[m] ?? 0)}</div></div>
            ))}
          </div>
          {c.data.staff.length > 0 && (
            <ul className="divide-y divide-slate-100 text-sm">
              {c.data.staff.map((s) => (
                <li key={String(s.user_id)} className="flex items-center gap-3 py-2.5">
                  <span className="grid h-8 w-8 place-items-center rounded-full bg-slate-100 text-xs font-bold">{s.name[0]}</span>
                  <span className="flex-1 font-medium">{s.name}</span>
                  <span className="text-xs text-slate-500">{s.payments} payments • cash {inr(s.by_method.cash ?? 0)}</span>
                  <span className="font-semibold">{inr(s.total)}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </Card>
  );
}
