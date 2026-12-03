"use client";
import { motion } from "framer-motion";
import { CheckCircle2 } from "lucide-react";
import Link from "next/link";
import { toast } from "./toast";
import { Badge, Button, Card, useSubmit } from "./ui";
import { api, inr } from "@/lib/api";

export type PtPackage = { id: number; name: string; sessions: number; validity_days: number; price: number; description: string; is_active: boolean };
export type PtSub = { id: number; member_id: number; member_name?: string; member_phone?: string; trainer_name: string | null; package_name: string;
  sessions_total: number; sessions_used: number; sessions_left: number; end_date: string; days_left: number; amount_due: number; status: string };

/** One PT client card with a progress bar and a big "Session done" button. Reused on the member page. */
export function PtCard({ s, onChange, showMember = true }: { s: PtSub; onChange: () => void; showMember?: boolean }) {
  const { busy, run } = useSubmit();
  const pct = s.sessions_used / Math.max(1, s.sessions_total);
  return (
    <Card className="flex flex-col">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          {showMember ? <Link href={`/app/members/${s.member_id}`} className="block truncate font-bold hover:text-brand-700">{s.member_name}</Link> : <div className="font-bold">{s.package_name}</div>}
          <div className="truncate text-xs text-slate-500">{showMember ? s.package_name : ""}{s.trainer_name ? `${showMember ? " • " : ""}with ${s.trainer_name}` : ""}</div>
        </div>
        <Badge tone={s.status === "active" ? (s.days_left <= 7 ? "amber" : "green") : "slate"}>{s.status === "active" ? `${s.days_left}d left` : s.status}</Badge>
      </div>
      <div className="mt-5 flex items-end justify-between">
        <div><span className="font-display text-3xl font-bold">{s.sessions_left}</span><span className="text-sm text-slate-500"> of {s.sessions_total} sessions left</span></div>
      </div>
      <div className="mt-2 h-2 overflow-hidden rounded-full bg-slate-100">
        <motion.div className="h-full rounded-full bg-gradient-to-r from-brand-400 to-brand-600" initial={{ width: 0 }} animate={{ width: `${pct * 100}%` }} transition={{ duration: 0.8 }} />
      </div>
      {Number(s.amount_due) > 0 && <div className="mt-2 text-xs font-semibold text-red-600">Due {inr(s.amount_due)}</div>}
      {s.status === "active" && s.sessions_left > 0 && (
        <Button className="mt-5" variant="soft" loading={busy} onClick={() => run(async () => {
          await api(`/pt/subscriptions/${s.id}/sessions`, { body: {} });
          toast.success("Session recorded", `${s.sessions_left - 1} left`); onChange();
        })}><CheckCircle2 className="h-4 w-4" />Session done</Button>
      )}
    </Card>
  );
}

