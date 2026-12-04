"use client";
/** Member app: renew from the phone. Pays online when the gym has Razorpay, otherwise asks the desk. */
import { CalendarClock, RefreshCw } from "lucide-react";
import { useState } from "react";
import { toast } from "./toast";
import { Button, Modal, cx, useSubmit } from "./ui";
import type { Boost } from "./me-boost";
import { api, fmtDate, inr } from "@/lib/api";

export function RenewCard({ b, onChange }: { b: Boost; onChange: () => void }) {
  const r = b.renew;
  const [open, setOpen] = useState(false);
  const [pick, setPick] = useState<number | null>(r.current_plan_id);
  const { busy, run } = useSubmit();
  if (!r.plans.length) return null;
  const requestedPlan = r.requested && r.plans.find((p) => p.id === r.requested?.plan_id);

  const submit = () => run(async () => {
    if (!pick) return;
    try {
      const res = await api("/me/renew", { method: "POST", org: false, body: { member_id: b.member_id, plan_id: pick } });
      if (res.mode === "pay") { window.location.href = res.link.short_url; return; }
      toast.success("Request sent", "The front desk will confirm your renewal.");
      setOpen(false);
      onChange();
    } catch (e) { toast.error("Couldn't renew", (e as Error).message); }
  });

  const cancel = () => run(async () => {
    if (!r.requested) return;
    await api(`/me/renew/${r.requested.id}`, { method: "DELETE", org: false });
    onChange();
  });

  return (
    <section className="rounded-3xl bg-white p-5 shadow-soft ring-1 ring-slate-200/70">
      <div className="flex items-center gap-2 font-semibold"><RefreshCw className="h-4 w-4 text-slate-500" />Renew</div>
      {r.upcoming ? (
        <p className="mt-2 flex items-start gap-2 text-sm text-slate-600"><CalendarClock className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" />
          <span>Your next plan, <b>{r.upcoming.plan_name}</b>, starts on {fmtDate(r.upcoming.start_date)}.
            {r.upcoming.amount_due > 0 && <> {inr(r.upcoming.amount_due)} still to pay.</>}</span></p>
      ) : r.requested ? (
        <div className="mt-2 text-sm text-slate-600">
          You asked to renew{requestedPlan ? <> with <b>{requestedPlan.name}</b></> : null}. The front desk will confirm it.
          <button onClick={cancel} disabled={busy} className="ml-2 font-semibold text-slate-500 underline underline-offset-2">Cancel request</button>
        </div>
      ) : (
        <p className="mt-1 text-sm text-slate-500">{r.pay_online ? "Pick a plan and pay online. Your new plan starts when the current one ends." : "Pick a plan and the front desk will set it up for you."}</p>
      )}
      {!r.upcoming && <Button className="mt-3 w-full" onClick={() => setOpen(true)}>{r.requested ? "Change plan" : "Renew my membership"}</Button>}
      <Modal open={open} onClose={() => setOpen(false)} title="Choose your plan" subtitle={b.gym}>
        <div className="space-y-2">
          {r.plans.map((p) => (
            <button key={p.id} onClick={() => setPick(p.id)}
              className={cx("flex w-full items-center justify-between gap-3 rounded-2xl p-4 text-left ring-1 transition",
                pick === p.id ? "bg-brand-50 ring-2 ring-brand-500" : "bg-white ring-slate-200 hover:ring-slate-300")}>
              <div>
                <div className="font-semibold">{p.name}{p.id === r.current_plan_id && <span className="ml-2 text-xs font-medium text-slate-500">current</span>}</div>
                <div className="text-xs text-slate-500">{p.visit_limit ? `${p.visit_limit} visits in ${p.duration_days} days` : `${p.duration_days} days`}
                  {p.duration_days >= 60 && ` · ${inr(p.per_month)}/month`}</div>
              </div>
              <div className="text-right font-display text-lg font-bold">{inr(p.price)}
                {Number(p.admission_fee) > 0 && <div className="text-[11px] font-normal text-slate-500">incl. {inr(p.admission_fee)} admission</div>}</div>
            </button>
          ))}
        </div>
        <Button className="mt-4 w-full" loading={busy} disabled={!pick} onClick={submit}>{r.pay_online ? "Pay online" : "Send renewal request"}</Button>
      </Modal>
    </section>
  );
}
