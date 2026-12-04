"use client";
import { AnimatePresence, motion } from "framer-motion";
import { AlarmClock, CalendarClock, CheckCircle2, CircleDollarSign, MessageCircle, Wallet } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { DueChip, DueDateModal, PaymentFields } from "@/components/membership-actions";
import type { Sub } from "@/components/members";
import { CountUp } from "@/components/motion";
import { PageHeader } from "@/components/shell";
import { Tabs } from "@/components/tabs";
import { toast } from "@/components/toast";
import { Button, Empty, ErrorBox, Modal, Spinner, cx, useLoad, useSubmit } from "@/components/ui";
import { api, fmtDate, inr } from "@/lib/api";
import { useMemberId, useSession } from "@/lib/session";

type Row = { subscription: Sub; member: { id: number; name: string; phone: string; code: string }; due_date: string; days_overdue: number; amount_due: number };
type Dues = { total_due: number; overdue_amount: number; overdue_count: number; count: number; items: Row[] };

export default function DuesPage() {
  const { has } = useSession();
  const fullId = useMemberId();
  const [kind, setKind] = useState<"overdue" | "upcoming" | "all">("overdue");
  const all = useLoad<Dues>(() => api("/dues"));
  const list = useLoad<Dues>(() => api("/dues", { params: { kind } }), [kind]);
  const [collect, setCollect] = useState<Row | null>(null);
  const [due, setDue] = useState<Row | null>(null);
  const act = useSubmit();
  const reload = () => { all.reload(); list.reload(); };
  const week = (all.data?.items ?? []).filter((r) => r.days_overdue === 0 && new Date(r.due_date).getTime() - Date.now() < 7 * 86_400_000);

  const remind = (r: Row) => act.run(async () => {
    const msg = r.days_overdue > 0
      ? `Hi ${r.member.name.split(" ")[0]}, ${inr(r.amount_due)} for your membership was due on ${fmtDate(r.due_date)}. Please clear it at the desk or pay by UPI. Thank you!`
      : `Hi ${r.member.name.split(" ")[0]}, a reminder that ${inr(r.amount_due)} for your membership is due on ${fmtDate(r.due_date)}. Thank you!`;
    const x = await api(`/members/${r.member.id}/whatsapp`, { params: { message: msg } });
    window.open(x.whatsapp_url, "_blank", "noopener");
  });

  return (
    <>
      <PageHeader title="Dues" subtitle="Balances still to collect, with the date each one is due. Members get reminders automatically." />
      <div className="mb-6 grid gap-4 sm:grid-cols-3">
        <Tile tone="red" icon={AlarmClock} label="Overdue" value={all.data?.overdue_amount} hint={`${all.data?.overdue_count ?? 0} members`} />
        <Tile tone="amber" icon={CalendarClock} label="Due in the next 7 days" value={week.reduce((t, r) => t + Number(r.amount_due), 0)} hint={`${week.length} members`} />
        <Tile tone="ink" icon={CircleDollarSign} label="Total to collect" value={all.data?.total_due} hint={`${all.data?.count ?? 0} memberships`} />
      </div>
      <Tabs id="dues" value={kind} onChange={setKind} tabs={[
        { key: "overdue", label: "Overdue", count: all.data?.overdue_count },
        { key: "upcoming", label: "Coming up", count: all.data ? all.data.count - all.data.overdue_count : undefined },
        { key: "all", label: "All", count: all.data?.count },
      ]} />
      <div className="mb-3"><ErrorBox error={act.error} /></div>
      {list.loading && !list.data ? <Spinner /> : list.data?.items.length ? (
        <ul className="space-y-2.5">
          <AnimatePresence initial={false}>
            {list.data.items.map((r, i) => (
              <motion.li key={r.subscription.id} layout initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0, transition: { delay: Math.min(i, 10) * 0.03 } }} exit={{ opacity: 0, x: -20 }}
                className={cx("group flex flex-wrap items-center gap-4 rounded-2xl bg-white p-4 shadow-soft ring-1 transition hover:shadow-lift",
                  r.days_overdue > 0 ? "ring-red-200" : "ring-slate-200/70")}>
                <span className={cx("grid h-11 w-11 shrink-0 place-items-center rounded-full font-display text-base font-bold",
                  r.days_overdue > 0 ? "bg-red-50 text-red-600" : "bg-amber-50 text-amber-700")}>{r.member.name[0]}</span>
                <Link href={`/app/members/${r.member.id}`} className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2 font-semibold text-slate-900 group-hover:text-brand-700">{r.member.name}<DueChip s={r.subscription} /></div>
                  <div className="text-xs text-slate-500"><span className="font-mono">{fullId(r.member.code)}</span> · {r.subscription.plan_name} · due {fmtDate(r.due_date)}</div>
                </Link>
                <div className="text-right">
                  <div className={cx("font-display text-xl font-bold tabular-nums", r.days_overdue > 0 ? "text-red-600" : "text-slate-900")}>{inr(r.amount_due)}</div>
                  {r.days_overdue > 0 && <div className="text-xs font-medium text-red-500">{r.days_overdue} {r.days_overdue === 1 ? "day" : "days"} late</div>}
                </div>
                <div className="flex w-full gap-2 sm:w-auto">
                  <Button size="sm" onClick={() => setCollect(r)}><Wallet className="h-4 w-4" />Collect</Button>
                  {has("whatsapp_click_to_chat") && <Button size="sm" variant="secondary" onClick={() => remind(r)}><MessageCircle className="h-4 w-4 text-emerald-600" />Remind</Button>}
                  <Button size="sm" variant="ghost" onClick={() => setDue(r)} aria-label="Change due date"><CalendarClock className="h-4 w-4" /></Button>
                </div>
              </motion.li>
            ))}
          </AnimatePresence>
        </ul>
      ) : (
        <Empty icon={CheckCircle2} title={kind === "overdue" ? "Nothing overdue" : "No dues"}>
          {kind === "overdue" ? "Every balance is within its due date. Nice work." : "Every membership is fully paid."}
        </Empty>
      )}
      <CollectModal row={collect} onClose={() => setCollect(null)} onDone={() => { setCollect(null); reload(); }} />
      <DueDateModal sub={due ? { id: due.subscription.id, amount_due: due.amount_due, due_date: due.due_date } : null} onClose={() => setDue(null)} onDone={() => { setDue(null); reload(); }} />
    </>
  );
}

function Tile({ tone, icon: I, label, value, hint }: { tone: "red" | "amber" | "ink"; icon: typeof Wallet; label: string; value?: number; hint: string }) {
  const style = { red: "bg-gradient-to-br from-red-500 to-red-600 text-white shadow-[0_12px_30px_-12px_rgba(220,38,38,0.6)]",
    amber: "bg-white text-slate-900 ring-1 ring-amber-200", ink: "bg-ink text-white" }[tone];
  return (
    <motion.div initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} className={cx("relative overflow-hidden rounded-3xl p-5", style)}>
      <I className={cx("h-5 w-5", tone === "amber" ? "text-amber-500" : "opacity-80")} />
      <div className="mt-3 text-sm opacity-80">{label}</div>
      <div className="font-display text-3xl font-bold tabular-nums">₹<CountUp value={Number(value ?? 0)} /></div>
      <div className="mt-1 text-xs opacity-70">{hint}</div>
    </motion.div>
  );
}

function CollectModal({ row, onClose, onDone }: { row: Row | null; onClose: () => void; onDone: () => void }) {
  const [paid, setPaid] = useState("");
  const [method, setMethod] = useState("cash");
  const [ref, setRef] = useState("");
  const [due, setDue] = useState("");
  const { busy, error, run } = useSubmit();
  useEffect(() => { if (row) { setPaid(String(row.amount_due)); setDue(""); setRef(""); } }, [row]);
  return (
    <Modal open={!!row} onClose={onClose} title={row ? `Collect from ${row.member.name}` : ""} subtitle={row ? `${inr(row.amount_due)} due · ${row.subscription.plan_name}` : undefined}>
      {row && (
        <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); run(async () => {
          await api(`/subscriptions/${row.subscription.id}/payments`, { body: { amount: Number(paid), method, reference: ref || undefined, next_due_on: due || undefined } });
          toast.success(`${inr(paid)} collected`, row.member.name); onDone();
        }); }}>
          <PaymentFields total={Number(row.amount_due)} paid={paid} setPaid={setPaid} method={method} setMethod={setMethod} due={due} setDue={setDue} reference={ref} setReference={setRef} />
          <ErrorBox error={error} />
          <Button className="w-full" size="lg" loading={busy} disabled={!(Number(paid) > 0)}>Record payment</Button>
        </form>
      )}
    </Modal>
  );
}
