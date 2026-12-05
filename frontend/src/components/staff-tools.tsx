"use client";
import { motion } from "framer-motion";
import { Award, Banknote, CalendarCheck, Check, Minus, Plus, RotateCcw, ShieldCheck, UserPlus, Users } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { CountUp, Stagger, StaggerItem } from "./motion";
import { toast } from "./toast";
import { Badge, Button, Card, Empty, ErrorBox, Modal, Skeleton, cx, useLoad, useSubmit } from "./ui";
import { api, inr } from "@/lib/api";
import { ROLE_LABEL } from "@/lib/session";

export type StaffRow = {
  id: number; user_id: number; staff_id?: string | null; full_name: string; phone: string; email: string | null;
  role: string; branch_id: number | null; is_active: boolean; grants?: string[]; revokes?: string[];
};
type Catalog = { permissions: { group: string; key: string; label: string }[]; roles: Record<string, string[]> };

/* ---------------- custom permissions ---------------- */
export function PermissionsModal({ staff, onClose, onSaved }: { staff: StaffRow | null; onClose: () => void; onSaved: () => void }) {
  const cat = useLoad<Catalog>(() => api("/staff/permissions"));
  const [on, setOn] = useState<Set<string>>(new Set());
  const { busy, error, run } = useSubmit();
  const base = useMemo(() => new Set(staff && cat.data ? cat.data.roles[staff.role] ?? [] : []), [staff, cat.data]);

  useEffect(() => {
    if (!staff || !cat.data) return;
    const s = new Set(base);
    staff.revokes?.forEach((p) => s.delete(p));
    staff.grants?.forEach((p) => s.add(p));
    setOn(s);
  }, [staff, cat.data, base]);

  const groups = useMemo(() => (cat.data?.permissions ?? []).reduce<Record<string, Catalog["permissions"]>>(
    (acc, p) => ((acc[p.group] ??= []).push(p), acc), {}), [cat.data]);
  const added = [...on].filter((p) => !base.has(p));
  const removed = [...base].filter((p) => !on.has(p));
  const flip = (k: string) => setOn((s) => { const n = new Set(s); if (n.has(k)) n.delete(k); else n.add(k); return n; });

  const save = () => run(async () => {
    await api(`/staff/${staff!.id}/permissions`, { method: "PUT", body: { grants: added, revokes: removed } });
    toast.success(`Permissions saved for ${staff!.full_name}`, "They apply on their next action. No need to log out.");
    onSaved(); onClose();
  });

  return (
    <Modal open={!!staff} onClose={onClose} wide title={staff ? `What ${staff.full_name.split(" ")[0]} can do` : ""}
      subtitle={staff ? `Starts from the ${ROLE_LABEL[staff.role] ?? staff.role} role. Switch anything on or off for this person only.` : undefined}>
      {!cat.data ? <div className="space-y-3"><Skeleton className="h-10" /><Skeleton className="h-40" /></div> : (
        <div className="space-y-5">
          <div className="flex flex-wrap items-center gap-2 rounded-2xl bg-slate-50 p-3 text-sm">
            <ShieldCheck className="h-5 w-5 text-brand-600" />
            <span className="font-semibold text-slate-700">{on.size} of {cat.data.permissions.length} switched on</span>
            {added.length > 0 && <Badge tone="green"><Plus className="h-3 w-3" />{added.length} extra</Badge>}
            {removed.length > 0 && <Badge tone="amber"><Minus className="h-3 w-3" />{removed.length} removed</Badge>}
            {(added.length > 0 || removed.length > 0) && (
              <button type="button" onClick={() => setOn(new Set(base))} className="ml-auto inline-flex items-center gap-1 text-xs font-semibold text-slate-500 hover:text-brand-700">
                <RotateCcw className="h-3.5 w-3.5" />Back to role default
              </button>
            )}
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            {Object.entries(groups).map(([g, items]) => (
              <div key={g} className="rounded-2xl ring-1 ring-slate-200/80">
                <div className="border-b border-slate-100 px-4 py-2.5 text-xs font-bold uppercase tracking-[0.12em] text-slate-500">{g}</div>
                <ul className="divide-y divide-slate-100">
                  {items.map((p) => {
                    const checked = on.has(p.key);
                    const changed = checked !== base.has(p.key);
                    return (
                      <li key={p.key}>
                        <button type="button" role="switch" aria-checked={checked} onClick={() => flip(p.key)}
                          className="flex w-full items-center gap-3 px-4 py-2.5 text-left text-sm transition hover:bg-slate-50">
                          <span className={cx("relative h-5 w-9 shrink-0 rounded-full transition-colors", checked ? "bg-brand-600" : "bg-slate-200")}>
                            <motion.span layout transition={{ type: "spring", stiffness: 600, damping: 35 }}
                              className={cx("absolute top-0.5 h-4 w-4 rounded-full bg-white shadow", checked ? "right-0.5" : "left-0.5")} />
                          </span>
                          <span className={cx("flex-1", checked ? "text-slate-800" : "text-slate-500")}>{p.label}</span>
                          {changed && <span className={cx("rounded-full px-2 py-0.5 text-[11px] font-semibold", checked ? "bg-emerald-50 text-emerald-700" : "bg-amber-50 text-amber-800")}>
                            {checked ? "Extra" : "Removed"}</span>}
                        </button>
                      </li>
                    );
                  })}
                </ul>
              </div>
            ))}
          </div>
          <p className="text-xs text-slate-500">Adding staff, gym settings and the activity log always stay with the owner.</p>
          <ErrorBox error={error} />
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={onClose}>Cancel</Button>
            <Button loading={busy} onClick={save}><Check className="h-4 w-4" />Save permissions</Button>
          </div>
        </div>
      )}
    </Modal>
  );
}

/* ---------------- scorecard ---------------- */
type Score = {
  staff_id: number; name: string; role: string; is_active: boolean; payments: number; collected: number; members_added: number;
  memberships_sold: number; renewals: number; desk_checkins: number; leads_added: number; leads_contacted: number;
  leads_converted: number; voids: number; refunds: number; todo_done: number; days_present: number;
};
type Card_ = { days: number; staff: Score[]; totals: Record<string, number> };

const PERIODS = [7, 30, 90] as const;

export function Scorecard() {
  const [days, setDays] = useState<number>(30);
  const sc = useLoad<Card_>(() => api(`/staff/scorecard?days=${days}`), [days]);
  const rows = sc.data?.staff ?? [];
  const top = Math.max(1, ...rows.map((r) => r.collected));
  const best = (k: keyof Score) => {
    const m = Math.max(0, ...rows.map((r) => Number(r[k])));
    return m > 0 ? rows.find((r) => Number(r[k]) === m)?.staff_id : undefined;
  };
  const stars = { collected: best("collected"), memberships_sold: best("memberships_sold"), leads_converted: best("leads_converted") };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-slate-500">Counted from what each person did in Gymozo. Use it to thank people and to coach, not to punish.</p>
        <div className="inline-flex rounded-xl bg-white p-1 shadow-soft ring-1 ring-slate-200/70">
          {PERIODS.map((d) => (
            <button key={d} onClick={() => setDays(d)} className={cx("rounded-lg px-3 py-1.5 text-sm font-semibold transition",
              days === d ? "bg-ink text-white" : "text-slate-600 hover:bg-slate-50")}>{d} days</button>
          ))}
        </div>
      </div>
      {sc.error ? <ErrorBox error={sc.error} /> : !sc.data ? (
        <div className="grid gap-4 sm:grid-cols-4">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-28" />)}</div>
      ) : (
        <>
          <Stagger className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {[
              { label: "Collected by staff", v: sc.data.totals.collected, money: true, icon: Banknote, tone: "bg-emerald-50 text-emerald-600" },
              { label: "Memberships sold", v: sc.data.totals.memberships_sold, icon: Award, tone: "bg-brand-50 text-brand-600" },
              { label: "New members added", v: sc.data.totals.members_added, icon: Users, tone: "bg-blue-50 text-blue-600" },
              { label: "Enquiries converted", v: sc.data.totals.leads_converted, icon: UserPlus, tone: "bg-violet-50 text-violet-600" },
            ].map((t) => (
              <StaggerItem key={t.label}>
                <div className="rounded-3xl bg-white p-5 shadow-soft ring-1 ring-slate-200/70">
                  <div className="flex items-center justify-between text-sm font-medium text-slate-500">{t.label}
                    <span className={cx("grid h-9 w-9 place-items-center rounded-xl", t.tone)}><t.icon className="h-4 w-4" /></span></div>
                  <div className="mt-3 font-display text-3xl font-bold tracking-tight text-slate-900">
                    <CountUp value={t.v ?? 0} format={t.money ? (n) => inr(Math.round(n)) : undefined} />
                  </div>
                </div>
              </StaggerItem>
            ))}
          </Stagger>
          {rows.length === 0 ? <Empty title="No staff yet">Add staff to see what each person does.</Empty> : (
            <Stagger className="grid gap-4 lg:grid-cols-2">
              {rows.map((r, i) => (
                <StaggerItem key={r.staff_id}>
                  <div className={cx("h-full rounded-3xl bg-white p-5 shadow-soft ring-1 transition-shadow hover:shadow-lift", i === 0 && r.collected > 0 ? "ring-brand-200" : "ring-slate-200/70")}>
                    <div className="flex items-center gap-3">
                      <span className={cx("grid h-11 w-11 shrink-0 place-items-center rounded-2xl text-base font-bold",
                        i === 0 && r.collected > 0 ? "bg-gradient-to-br from-brand-400 to-brand-600 text-white shadow-glow" : "bg-slate-100 text-slate-600")}>
                        {r.name.slice(0, 1).toUpperCase()}
                      </span>
                      <div className="min-w-0 flex-1">
                        <div className="truncate font-semibold text-slate-900">{r.name}{!r.is_active && <span className="ml-2 text-xs font-normal text-slate-400">(disabled)</span>}</div>
                        <div className="text-xs text-slate-500">{ROLE_LABEL[r.role] ?? r.role}{r.days_present ? ` · checked in ${r.days_present} day${r.days_present === 1 ? "" : "s"}` : ""}</div>
                      </div>
                      <div className="text-right">
                        <div className="font-display text-xl font-bold text-slate-900">{inr(r.collected)}</div>
                        <div className="text-xs text-slate-500">{r.payments} payment{r.payments === 1 ? "" : "s"}</div>
                      </div>
                    </div>
                    <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-slate-100">
                      <motion.div className="h-full rounded-full bg-gradient-to-r from-brand-400 to-brand-600" initial={{ width: 0 }}
                        animate={{ width: `${(100 * r.collected) / top}%` }} transition={{ duration: 0.8, ease: [0.22, 1, 0.36, 1], delay: 0.1 + i * 0.05 }} />
                    </div>
                    <div className="mt-4 flex flex-wrap gap-1.5">
                      {stars.collected === r.staff_id && <Badge tone="orange">Top collector</Badge>}
                      {stars.memberships_sold === r.staff_id && <Badge tone="green">Most memberships</Badge>}
                      {stars.leads_converted === r.staff_id && <Badge tone="blue">Best at enquiries</Badge>}
                    </div>
                    <dl className="mt-3 grid grid-cols-3 gap-2 text-center">
                      {[
                        ["Sold", r.memberships_sold], ["Renewals", r.renewals], ["Added", r.members_added],
                        ["Desk check-ins", r.desk_checkins], ["Enquiries called", r.leads_contacted], ["Converted", r.leads_converted],
                        ["To-dos done", r.todo_done], ["Cancelled", r.voids], ["Refunds", r.refunds],
                      ].map(([k, v]) => (
                        <div key={k as string} className="rounded-xl bg-slate-50 px-2 py-2">
                          <dt className="text-[11px] font-medium text-slate-500">{k}</dt>
                          <dd className={cx("font-display text-lg font-bold", (k === "Cancelled" || k === "Refunds") && Number(v) > 0 ? "text-amber-700" : "text-slate-900")}>{v}</dd>
                        </div>
                      ))}
                    </dl>
                  </div>
                </StaggerItem>
              ))}
            </Stagger>
          )}
          <Card className="!p-4"><p className="flex items-center gap-2 text-xs text-slate-500"><CalendarCheck className="h-4 w-4" />
            Days present counts days the person checked themselves in with their staff QR. Cancelled and refunds are shown so the owner can ask about them, not as mistakes.</p></Card>
        </>
      )}
    </div>
  );
}
