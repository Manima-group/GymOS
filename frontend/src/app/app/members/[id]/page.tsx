"use client";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { ArrowRightLeft, CalendarCheck, CalendarClock, Gift, Link2, MessageCircle, Pause, Play, Plus, Receipt, Repeat2, Wallet } from "lucide-react";
import { toast } from "@/components/toast";
import { PageHeader } from "@/components/shell";
import { Badge, Button, Card, Empty, ErrorBox, Field, Input, Modal, Select, Spinner, Table, Td, statusTone, useLoad, useSubmit } from "@/components/ui";
import { SubBadge, type Sub } from "@/components/members";
import {
  AddonPicker, ChangePlanModal, DueChip, DueDateModal, ExtendModal, NotesList, PaymentFields, SaleSummary, TransferModal, VisitsMeter, useSaleTotal,
} from "@/components/membership-actions";
import { MemberMeasurements, MemberPlans, MemberPt } from "@/components/member-programs";
import { api, fmtDate, fmtTime, inr, openAuthed } from "@/lib/api";
import { CouponField, couponAmount, type AppliedCoupon } from "@/components/coupon-field";
import { useSession } from "@/lib/session";

export default function MemberDetail() {
  const { id } = useParams<{ id: string }>();
  const { has, org } = useSession();
  const role = org?.role ?? "";
  const m = useLoad(() => api(`/members/${id}`), [id]);
  const [subOpen, setSubOpen] = useState(false);
  const [payFor, setPayFor] = useState<Sub | null>(null);
  const [changeFor, setChangeFor] = useState<Sub | null>(null);
  const [transferFor, setTransferFor] = useState<Sub | null>(null);
  const [extendFor, setExtendFor] = useState<Sub | null>(null);
  const [dueFor, setDueFor] = useState<Sub | null>(null);
  const router = useRouter();
  const act = useSubmit();

  if (m.loading && !m.data) return <Spinner />;
  if (m.error) return <ErrorBox error={m.error} />;
  const x = m.data;
  const cur: Sub | null = x.subscription;

  const action = (path: string) => act.run(async () => { await api(path, { method: "POST" }); m.reload(); });

  return (
    <>
      <PageHeader title={x.full_name} subtitle={`${x.display_id ?? x.member_code} • ${x.phone}${x.email ? " • " + x.email : ""}`}
        action={<div className="flex flex-wrap gap-2">
          {has("whatsapp_click_to_chat") && (
            <Button variant="secondary" onClick={() => act.run(async () => { const r = await api(`/members/${x.id}/whatsapp`); window.open(r.whatsapp_url, "_blank", "noopener"); })}>
              <MessageCircle className="h-4 w-4 text-emerald-600" />WhatsApp
            </Button>
          )}
          <Button variant="secondary" onClick={() => act.run(async () => { await api("/attendance/checkin", { body: { member_id: x.id } }); m.reload(); })}>
            <CalendarCheck className="h-4 w-4" />Check in
          </Button>
          <Button onClick={() => setSubOpen(true)}><Plus className="h-4 w-4" />{cur ? "Renew" : "Add membership"}</Button>
        </div>} />
      <div className="mb-4"><ErrorBox error={act.error} /></div>
      <div className="grid gap-6 lg:grid-cols-3">
        <Card title="Current membership" className="lg:col-span-2">
          {cur ? (
            <div className="space-y-4">
              <div className="flex flex-wrap items-center gap-3">
                <span className="text-lg font-semibold">{cur.plan_name}</span><SubBadge s={cur} /><DueChip s={cur} />
                {cur.change_kind === "transfer" && <span className="text-xs text-slate-500">Transferred</span>}
              </div>
              <div className="grid grid-cols-2 gap-4 text-sm sm:grid-cols-4">
                <div><div className="text-slate-500">Start</div>{fmtDate(cur.start_date)}</div>
                <div><div className="text-slate-500">Ends</div>{fmtDate(cur.end_date)}</div>
                <div><div className="text-slate-500">Paid</div>{inr(Number(cur.amount_paid) + Number(cur.credit ?? 0))}</div>
                <div><div className="text-slate-500">Due</div><span className={cur.amount_due > 0 ? "font-semibold text-red-600" : ""}>{inr(cur.amount_due)}</span>
                  {cur.amount_due > 0 && cur.due_date && has("dues_tracking") && <div className={cur.overdue ? "text-xs font-semibold text-red-600" : "text-xs text-slate-500"}>by {fmtDate(cur.due_date)}</div>}</div>
              </div>
              {!!cur.visits_allowed && <div className="max-w-md"><VisitsMeter s={cur} /></div>}
              {!!cur.addons?.length && <div className="flex flex-wrap gap-1.5">{cur.addons.map((a) => <Badge key={a.id} tone="orange">{a.name}</Badge>)}</div>}
              <div className="flex flex-wrap gap-2">
                {cur.amount_due > 0 && <Button size="sm" onClick={() => setPayFor(cur)}><Wallet className="h-4 w-4" />Collect {inr(cur.amount_due)}</Button>}
                {cur.amount_due > 0 && has("online_payments") && (
                  <Button size="sm" variant="secondary" loading={act.busy} onClick={() => act.run(async () => {
                    const l = await api(`/subscriptions/${cur.id}/payment-link`, { body: { send: true } });
                    await navigator.clipboard?.writeText(l.short_url).catch(() => {});
                    toast.success("Payment link sent", "Sent to the member. The link is also copied, so you can paste it anywhere.");
                  })}><Link2 className="h-4 w-4" />Send payment link</Button>
                )}
                {has("membership_freeze") && cur.status === "active" && <Button size="sm" variant="secondary" onClick={() => action(`/subscriptions/${cur.id}/freeze`)}><Pause className="h-4 w-4" />Freeze</Button>}
                {cur.status === "frozen" && <Button size="sm" variant="secondary" onClick={() => action(`/subscriptions/${cur.id}/unfreeze`)}><Play className="h-4 w-4" />Unfreeze</Button>}
                {has("dues_tracking") && cur.amount_due > 0 && <Button size="sm" variant="ghost" onClick={() => setDueFor(cur)}><CalendarClock className="h-4 w-4" />Due date</Button>}
              </div>
              {has("membership_tools") && cur.days_left >= 0 && (
                <div className="flex flex-wrap gap-2 border-t border-slate-100 pt-4">
                  <Button size="sm" variant="secondary" onClick={() => setChangeFor(cur)}><Repeat2 className="h-4 w-4" />Change plan</Button>
                  <Button size="sm" variant="secondary" onClick={() => setExtendFor(cur)}><Gift className="h-4 w-4" />Add days</Button>
                  {cur.status === "active" && <Button size="sm" variant="ghost" onClick={() => setTransferFor(cur)}><ArrowRightLeft className="h-4 w-4" />Transfer</Button>}
                </div>
              )}
              <NotesList notes={cur.notes} />
            </div>
          ) : <Empty>No active membership. Add one to allow check-ins.</Empty>}
        </Card>
        <Card title="Profile">
          <dl className="space-y-2 text-sm">
            {[["Joined", fmtDate(x.joined_on)], ["Gender", x.gender ?? "—"], ["Birthday", fmtDate(x.dob)],
              ["Emergency", x.emergency_contact ?? "—"], ["App login", x.has_app_login ? "Yes" : "Not yet"],
              ...(x.gstin ? [["GSTIN", x.gstin]] : []),
              ["All branches", x.all_branch_access ? "Yes" : "Home branch only"]].map(([k, v]) => (
              <div key={k} className="flex justify-between gap-4"><dt className="text-slate-500">{k}</dt><dd className="text-right">{v}</dd></div>
            ))}
          </dl>
        </Card>
        <Card title="Membership history" className="lg:col-span-2">
          {x.subscriptions.length ? (
            <Table head={["Plan", "Period", "Price", "Due", "Status", ""]}>
              {x.subscriptions.map((s: Sub) => (
                <tr key={s.id}>
                  <Td>{s.plan_name}{s.visits_allowed ? <div className="text-xs text-slate-500">{s.visits_used}/{s.visits_allowed} visits</div> : null}</Td><Td>{fmtDate(s.start_date)} – {fmtDate(s.end_date)}</Td>
                  <Td>{inr(s.price - s.discount)}</Td><Td>{inr(s.amount_due)} {s.status !== "cancelled" && <DueChip s={s} />}</Td>
                  <Td><Badge tone={statusTone(s.status)}>{s.status}</Badge></Td>
                  <Td>{s.amount_due > 0 && s.status !== "cancelled" && <Button size="sm" variant="ghost" onClick={() => setPayFor(s)}>Collect</Button>}</Td>
                </tr>
              ))}
            </Table>
          ) : <Empty>No history yet.</Empty>}
        </Card>
        <Card title="Recent visits">
          {x.attendance.length ? (
            <ul className="space-y-2 text-sm">
              {x.attendance.slice(0, 10).map((a: { check_in_at: string; method: string }) => (
                <li key={a.check_in_at} className="flex justify-between"><span>{fmtDate(a.check_in_at)}</span><span className="text-slate-500">{fmtTime(a.check_in_at)}</span></li>
              ))}
            </ul>
          ) : <p className="text-sm text-slate-500">No visits yet.</p>}
        </Card>
        <Card title="Payments" className="lg:col-span-3">
          {x.payments.length ? (
            <Table head={["Invoice", "Date", "Method", "Amount", ""]}>
              {x.payments.map((p: { id: number; invoice_no: string; paid_at: string; method: string; amount: number }) => (
                <tr key={p.id}>
                  <Td>{p.invoice_no}</Td><Td>{fmtDate(p.paid_at)}</Td><Td className="uppercase">{p.method}</Td><Td>{inr(p.amount)}</Td>
                  <Td>{has("invoices") && <Button size="sm" variant="ghost" onClick={() => openAuthed(`/payments/${p.id}/receipt`)}><Receipt className="h-4 w-4" />Receipt</Button>}</Td>
                </tr>
              ))}
            </Table>
          ) : <Empty>No payments yet.</Empty>}
        </Card>
        {has("trainers") && <MemberPt memberId={x.id} canSell={["owner", "manager", "front_desk"].includes(role)} />}
        {has("workouts") && <MemberPlans memberId={x.id} canWrite={["owner", "manager", "trainer"].includes(role)} />}
        {has("workouts") && <MemberMeasurements memberId={x.id} canWrite={["owner", "manager", "trainer"].includes(role)} />}
      </div>
      <SubscribeModal open={subOpen} memberId={x.id} firstTime={!x.subscriptions.some((s: Sub) => s.status !== "cancelled")} onClose={() => setSubOpen(false)} onDone={() => { setSubOpen(false); m.reload(); }} />
      <PayModal sub={payFor} onClose={() => setPayFor(null)} onDone={() => { setPayFor(null); m.reload(); }} />
      <ChangePlanModal sub={changeFor} onClose={() => setChangeFor(null)} onDone={() => { setChangeFor(null); m.reload(); }} />
      <TransferModal sub={transferFor} onClose={() => setTransferFor(null)} onDone={(to) => { setTransferFor(null); router.push(`/app/members/${to}`); }} />
      <ExtendModal sub={extendFor} onClose={() => setExtendFor(null)} onDone={() => { setExtendFor(null); m.reload(); }} />
      <DueDateModal sub={dueFor} onClose={() => setDueFor(null)} onDone={() => { setDueFor(null); m.reload(); }} />
    </>
  );
}

function SubscribeModal({ open, memberId, firstTime, onClose, onDone }: { open: boolean; memberId: number; firstTime: boolean; onClose: () => void; onDone: () => void }) {
  const { has } = useSession();
  const plans = useLoad(() => (open ? api("/membership-plans") : Promise.resolve([])), [open]);
  const settings = useLoad<{ tax_percent: number }>(() => (open ? api("/settings") : Promise.resolve({ tax_percent: 0 })), [open]);
  const [planId, setPlanId] = useState("");
  const [discount, setDiscount] = useState("0");
  const [paid, setPaid] = useState("");
  const [method, setMethod] = useState("cash");
  const [start, setStart] = useState("");
  const [due, setDue] = useState("");
  const [addons, setAddons] = useState<number[]>([]);
  const [waive, setWaive] = useState(false);
  const { busy, error, run } = useSubmit();
  const plan = plans.data?.find((p: { id: number }) => String(p.id) === planId);
  const sale = useSaleTotal(plan, addons, waive, firstTime, Number(discount || 0), Number(settings.data?.tax_percent ?? 0));
  const [coupon, setCoupon] = useState<AppliedCoupon | null>(null);
  const couponOff = coupon ? couponAmount(coupon, sale.total) : 0;
  const total = Math.max(0, sale.total - couponOff);
  const rows = coupon ? [...sale.rows, [`Coupon ${coupon.code}`, `− ${inr(couponOff)}`] as [string, string]] : sale.rows;

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    run(async () => {
      await api(`/members/${memberId}/subscriptions`, { body: {
        plan_id: Number(planId), discount: Number(discount || 0), start_date: start || undefined, addon_ids: addons, waive_admission: waive,
        coupon_code: coupon?.code,
        balance_due_on: due || undefined, payment: Number(paid) > 0 ? { amount: Number(paid), method } : undefined,
      } });
      setAddons([]); setDue(""); setPaid(""); setWaive(false); setCoupon(null);
      onDone();
    });
  };
  return (
    <Modal open={open} onClose={onClose} title="Add / renew membership" wide>
      {plans.data && !plans.data.length ? <Empty>Create a membership plan first (Membership plans menu).</Empty> : (
        <form onSubmit={submit} className="grid gap-6 lg:grid-cols-[1fr_260px]">
          <div className="space-y-4">
            <Field label="Plan">
              <Select value={planId} onChange={(e) => { setPlanId(e.target.value); setPaid(""); setCoupon(null); }} required>
                <option value="">Select a plan</option>
                {plans.data?.map((p: { id: number; name: string; price: number; duration_days: number; visit_limit: number | null; tax_inclusive: boolean }) => (
                  <option key={p.id} value={p.id}>{p.name} — {inr(p.price)}{p.tax_inclusive ? "" : " + GST"} / {p.duration_days} days{p.visit_limit ? ` · ${p.visit_limit} visits` : ""}</option>
                ))}
              </Select>
            </Field>
            {has("membership_tools") && <AddonPicker value={addons} onChange={setAddons} />}
            {has("membership_tools") && firstTime && Number(plan?.admission_fee) > 0 && (
              <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={waive} onChange={(e) => setWaive(e.target.checked)} />Waive the {inr(plan.admission_fee)} admission fee</label>
            )}
            <div className="grid grid-cols-2 gap-4">
              <Field label="Discount (₹)"><Input type="number" min={0} value={discount} onChange={(e) => setDiscount(e.target.value)} /></Field>
              <Field label="Start date" hint="Blank = today / after current ends"><Input type="date" value={start} onChange={(e) => setStart(e.target.value)} /></Field>
            </div>
            {has("coupons") && <CouponField planId={planId ? Number(planId) : null} memberId={memberId} value={coupon} onChange={setCoupon} />}
            <PaymentFields total={total} paid={paid} setPaid={setPaid} method={method} setMethod={setMethod} due={due} setDue={setDue} />
            <ErrorBox error={error} />
            <Button className="w-full" size="lg" loading={busy}>Save</Button>
          </div>
          <div className="lg:pt-7"><SaleSummary rows={rows} total={total} /></div>
        </form>
      )}
    </Modal>
  );
}

function PayModal({ sub, onClose, onDone }: { sub: Sub | null; onClose: () => void; onDone: () => void }) {
  const [amount, setAmount] = useState("");
  const [method, setMethod] = useState("cash");
  const [reference, setRef] = useState("");
  const [due, setDue] = useState("");
  const { busy, error, run } = useSubmit();
  useEffect(() => { if (sub) setAmount(String(sub.amount_due)); }, [sub]);
  return (
    <Modal open={!!sub} onClose={onClose} title={`Collect payment${sub ? ` — due ${inr(sub.amount_due)}` : ""}`}>
      <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); run(async () => {
        await api(`/subscriptions/${sub!.id}/payments`, { body: { amount: Number(amount || sub!.amount_due), method, reference: reference || undefined, next_due_on: due || undefined } });
        setAmount(""); setRef(""); setDue(""); onDone();
      }); }}>
        {sub && <PaymentFields total={Number(sub.amount_due)} paid={amount} setPaid={setAmount} method={method} setMethod={setMethod}
          due={due} setDue={setDue} reference={reference} setReference={setRef} />}
        <ErrorBox error={error} />
        <Button className="w-full" loading={busy}>Record payment</Button>
      </form>
    </Modal>
  );
}
