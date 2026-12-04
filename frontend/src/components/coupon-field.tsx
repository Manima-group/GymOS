"use client";
import { AnimatePresence, motion } from "framer-motion";
import { Check, TicketPercent, X } from "lucide-react";
import { useState } from "react";
import { Button, Input, cx } from "./ui";
import { api } from "@/lib/api";

export type AppliedCoupon = { code: string; kind: "percent" | "flat"; value: number; label: string };

/** Same rounding as the server: percent of the total before the coupon, rounded to the rupee; flat capped at the total. */
export function couponAmount(c: AppliedCoupon, before: number): number {
  const d = c.kind === "percent" ? Math.round((before * Number(c.value)) / 100) : Number(c.value);
  return Math.max(0, Math.min(d, before));
}

export function CouponField({ planId, memberId, value, onChange }: {
  planId: number | null; memberId: number; value: AppliedCoupon | null; onChange: (c: AppliedCoupon | null) => void;
}) {
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const apply = async () => {
    if (!planId || !code.trim()) return;
    setBusy(true); setErr(null);
    try {
      const r = await api<{ coupon: AppliedCoupon; discount: number }>("/coupons/check", { body: { code, plan_id: planId, member_id: memberId } });
      onChange(r.coupon); setCode("");
    } catch (e) { setErr(e instanceof Error ? e.message : "Couldn't check the coupon"); } finally { setBusy(false); }
  };
  return (
    <div>
      <div className="mb-1.5 flex items-center gap-1.5 text-sm font-medium text-slate-700"><TicketPercent className="h-4 w-4 text-brand-600" />Coupon <span className="font-normal text-slate-400">(optional)</span></div>
      <AnimatePresence mode="wait" initial={false}>
        {value ? (
          <motion.div key="on" initial={{ opacity: 0, y: -4 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }}
            className="flex items-center gap-2 rounded-xl bg-emerald-50 px-3 py-2.5 text-sm ring-1 ring-emerald-200">
            <Check className="h-4 w-4 text-emerald-600" /><b className="font-mono tracking-wide text-emerald-800">{value.code}</b>
            <span className="text-emerald-700">{value.label}</span>
            <button type="button" aria-label="Remove coupon" onClick={() => onChange(null)} className="ml-auto rounded-lg p-1 text-emerald-700 hover:bg-emerald-100"><X className="h-4 w-4" /></button>
          </motion.div>
        ) : (
          <motion.div key="off" initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="flex gap-2">
            <Input value={code} aria-label="Coupon code" placeholder={planId ? "e.g. NEWYEAR20" : "Pick a plan first"} disabled={!planId}
              className={cx("font-mono uppercase", err && "ring-red-300")} onChange={(e) => { setCode(e.target.value.toUpperCase()); setErr(null); }}
              onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); apply(); } }} />
            <Button type="button" variant="secondary" loading={busy} disabled={!planId || !code.trim()} onClick={apply}>Apply</Button>
          </motion.div>
        )}
      </AnimatePresence>
      {err && <p className="mt-1.5 text-xs font-medium text-red-600">{err}</p>}
    </div>
  );
}

