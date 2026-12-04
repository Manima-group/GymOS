"use client";
/** Staff: members who asked in the app to renew (gyms without online payments). */
import { HandCoins } from "lucide-react";
import Link from "next/link";
import { Button, useLoad, useSubmit } from "./ui";
import { toast } from "./toast";
import { api, fmtDate, inr } from "@/lib/api";

type Req = { id: number; member_id: number; name: string; phone: string; plan_name: string; price: number; created_at: string };

export function RenewalRequests() {
  const r = useLoad<Req[]>(() => api("/renewal-requests"));
  const { busy, run } = useSubmit();
  if (!r.data?.length) return null;
  const close = (id: number) => run(async () => {
    await api(`/renewal-requests/${id}/close`, { method: "POST", body: { status: "done" } });
    toast.success("Marked as done");
    r.reload();
  });
  return (
    <section className="rounded-3xl bg-emerald-50 p-5 ring-1 ring-emerald-200">
      <div className="flex items-center gap-2 font-semibold text-emerald-900"><HandCoins className="h-4 w-4" />
        {r.data.length} {r.data.length === 1 ? "member wants" : "members want"} to renew</div>
      <ul className="mt-3 space-y-2">
        {r.data.map((x) => (
          <li key={x.id} className="flex flex-wrap items-center gap-3 rounded-2xl bg-white p-3 text-sm ring-1 ring-emerald-100">
            <div className="min-w-0 flex-1">
              <Link href={`/app/members/${x.member_id}`} className="font-semibold hover:text-brand-700">{x.name}</Link>
              <div className="text-xs text-slate-500">{x.plan_name} · {inr(x.price)} · asked {fmtDate(x.created_at)}</div>
            </div>
            <Link href={`/app/members/${x.member_id}`} className="text-xs font-semibold text-brand-700">Renew now</Link>
            <Button size="sm" variant="secondary" loading={busy} onClick={() => close(x.id)}>Done</Button>
          </li>
        ))}
      </ul>
    </section>
  );
}
