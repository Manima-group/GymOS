"use client";
import Link from "next/link";
import { useState } from "react";
import { Cake, Clock, MessageCircle, UserX, Wallet } from "lucide-react";
import { cx } from "@/components/ui";
import { useSession } from "@/lib/session";
import { PageHeader } from "@/components/shell";
import { Card, Empty, Select, Spinner, Table, Td, useLoad } from "@/components/ui";
import { api, fmtDate, inr } from "@/lib/api";

type R = { member_id: number; name: string; phone: string; plan: string; end_date: string; amount_due: number };

export default function RenewalsPage() {
  const { has } = useSession();
  return has("whatsapp_click_to_chat") ? <WhatsAppLists /> : <Expiring />;
}

const KINDS = [
  { key: "expiring", label: "Ending soon", icon: Clock, days: 7 },
  { key: "expired", label: "Recently expired", icon: UserX, days: 30 },
  { key: "dues", label: "Money due", icon: Wallet, days: 7 },
  { key: "birthday", label: "Birthdays today", icon: Cake, days: 7 },
  { key: "inactive", label: "Not coming", icon: Clock, days: 10 },
];
type W = { member_id: number; member_code: string; name: string; phone: string; message: string; whatsapp_url: string;
  end_date?: string; days_left?: number; amount_due?: number; days_away?: number };

function WhatsAppLists() {
  const [kind, setKind] = useState("expiring");
  const k = KINDS.find((x) => x.key === kind)!;
  const list = useLoad<{ count: number; items: W[] }>(() => api("/reminders/whatsapp", { params: { kind, days: k.days } }), [kind]);
  return (
    <>
      <PageHeader title="Reminders" subtitle="Tap WhatsApp next to a name. The message opens ready to send from your gym phone. No credits needed." />
      <div className="mb-5 flex gap-2 overflow-x-auto pb-1">
        {KINDS.map((x) => (
          <button key={x.key} onClick={() => setKind(x.key)}
            className={cx("inline-flex shrink-0 items-center gap-2 rounded-full px-4 py-2 text-sm font-semibold transition",
              kind === x.key ? "bg-ink text-white shadow-soft" : "bg-white text-slate-600 ring-1 ring-slate-200 hover:bg-slate-50")}>
            <x.icon className="h-4 w-4" />{x.label}
          </button>
        ))}
      </div>
      <Card>
        {list.loading && !list.data ? <Spinner /> : list.data?.items.length ? (
          <ul className="divide-y divide-slate-100">
            {list.data.items.map((r) => (
              <li key={r.member_id} className="flex flex-wrap items-center gap-3 py-3.5">
                <div className="min-w-0 flex-1">
                  <Link href={`/app/members/${r.member_id}`} className="font-semibold text-slate-900 hover:text-brand-700">{r.name}</Link>
                  <div className="text-xs text-slate-500">
                    {r.phone}
                    {r.days_left !== undefined && ` • ends ${fmtDate(r.end_date)} (${r.days_left === 0 ? "today" : `${r.days_left} days`})`}
                    {r.amount_due !== undefined && ` • due ${inr(r.amount_due)}`}
                    {r.days_away !== undefined && ` • last came ${r.days_away} days ago`}
                    {kind === "expired" && r.end_date && ` • ended ${fmtDate(r.end_date)}`}
                  </div>
                  <div className="mt-1 line-clamp-1 text-xs text-slate-400">{r.message}</div>
                </div>
                <a href={r.whatsapp_url} target="_blank" rel="noreferrer"
                  className="inline-flex h-9 items-center gap-1.5 rounded-xl bg-emerald-500 px-3.5 text-sm font-semibold text-white shadow-sm transition hover:bg-emerald-600 active:scale-[0.97]">
                  <MessageCircle className="h-4 w-4" />WhatsApp
                </a>
              </li>
            ))}
          </ul>
        ) : <Empty title="Nobody to remind here">Check the other lists, or come back tomorrow.</Empty>}
      </Card>
    </>
  );
}

function Expiring() {
  const [days, setDays] = useState(7);
  const list = useLoad(() => api("/reports/expiring", { params: { days } }), [days]);
  return (
    <>
      <PageHeader title="Renewals due" subtitle="These memberships end soon. One WhatsApp message usually brings them back."
        action={<Select aria-label="Window" value={days} onChange={(e) => setDays(Number(e.target.value))} className="w-40">
          {[3, 7, 15, 30].map((d) => <option key={d} value={d}>Next {d} days</option>)}
        </Select>} />
      <Card>
        {list.loading && !list.data ? <Spinner /> : list.data?.length ? (
          <Table head={["Member", "Plan", "Ends", "Due", ""]}>
            {list.data.map((r: R) => (
              <tr key={r.member_id}>
                <Td><Link href={`/app/members/${r.member_id}`} className="font-medium text-brand-600">{r.name}</Link><div className="text-xs text-slate-500">{r.phone}</div></Td>
                <Td>{r.plan}</Td><Td>{fmtDate(r.end_date)}</Td><Td>{r.amount_due > 0 ? inr(r.amount_due) : "—"}</Td>
                <Td>
                  <a className="inline-flex items-center gap-1 text-sm text-emerald-700" target="_blank" rel="noreferrer"
                    href={`https://wa.me/91${r.phone}?text=${encodeURIComponent(`Hi ${r.name.split(" ")[0]}, your ${r.plan} membership ends on ${fmtDate(r.end_date)}. Renew today to keep your streak going!`)}`}>
                    <MessageCircle className="h-4 w-4" />WhatsApp
                  </a>
                </Td>
              </tr>
            ))}
          </Table>
        ) : <Empty title="All caught up">Nobody&apos;s membership ends in this window.</Empty>}
      </Card>
    </>
  );
}
