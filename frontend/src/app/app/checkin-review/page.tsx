"use client";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { AlertTriangle, CheckCircle2, Download, Repeat2, ShieldAlert, XCircle } from "lucide-react";
import { PageHeader } from "@/components/shell";
import { Badge, Button, Card, Empty, ErrorBox, Field, Input, Select, Spinner, Stat, Table, Td, useLoad } from "@/components/ui";
import { api, openAuthed } from "@/lib/api";
import { useSession } from "@/lib/session";

type Member = { member_id: number; name: string; phone: string; member_id_display: string | null; count: number };
type Item = { id: number; at: string; at_local: string; member_id: number | null; member_name: string; member_id_display: string | null;
  phone: string | null; branch_id: number; branch_name: string; source: string; status: "accepted" | "refused"; reason: string | null;
  flags: string[]; distance_m: number | null; accuracy_m: number | null; staff_name: string | null };
type Review = { date_from: string; date_to: string; phones_masked: boolean; total: number; items: Item[];
  summary: { accepted: number; refused: number; repeat_scans: number; suspicious: number;
    refused_by_reason: { reason: string; count: number }[]; suspicious_by_flag: { flag: string; count: number }[];
    top_refused_members: Member[]; top_suspicious_members: Member[] } };

const REASON_LABEL: Record<string, string> = {
  too_far: "Too far", location_denied: "Location denied", location_inaccurate: "Location inaccurate",
  outside_hours: "Outside hours", membership_inactive: "Membership inactive", wrong_branch: "Wrong branch",
  not_a_member: "Not a member", qr_expired: "QR expired", duplicate: "Already checked in",
  no_visits_left: "No visits left", dues_overdue: "Dues overdue",
};
const FLAG_LABEL: Record<string, string> = {
  near_edge: "Near the edge", low_accuracy: "Low GPS accuracy", no_branch_location: "Branch location not set",
  many_refusals: "3+ refusals before",
};

const iso = (d: Date) => d.toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" });
const metres = (m: number | null) => (m === null ? "—" : m >= 1000 ? `${(m / 1000).toFixed(1)} km` : `${m} m`);

function ReviewPage() {
  const { org, has } = useSession();
  const qs = useSearchParams();
  const today = new Date();
  const [f, setF] = useState({
    date_from: qs.get("from") ?? iso(new Date(today.getTime() - 6 * 864e5)), date_to: qs.get("to") ?? iso(today),
    branch_id: "", status: qs.get("status") ?? "all", reason: "",
  });
  const branches = useLoad<{ id: number; name: string }[]>(() => api("/branches"));
  const data = useLoad<Review>(() => api("/checkins/review", { params: f }), [JSON.stringify(f)]);
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  const s = data.data?.summary;

  const exportXlsx = () => {
    const p = new URLSearchParams(Object.entries(f).filter(([, v]) => v));
    openAuthed(`/exports/checkin-review.xlsx?${p}`, `checkin-review-${f.date_from}-to-${f.date_to}.xlsx`);
  };

  return (
    <>
      <PageHeader title="Check-in review" eyebrow={<span className="inline-flex items-center gap-1.5"><ShieldAlert className="h-4 w-4" />QR check-in security</span>}
        subtitle="Check-ins the system refused, and accepted ones worth a second look. Times are Indian Standard Time."
        action={has("data_export") && <Button variant="secondary" onClick={exportXlsx}><Download className="h-4 w-4" />Export to Excel</Button>} />

      <Card className="mb-6">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
          <Field label="From"><Input type="date" value={f.date_from} max={f.date_to} onChange={set("date_from")} /></Field>
          <Field label="To"><Input type="date" value={f.date_to} min={f.date_from} onChange={set("date_to")} /></Field>
          <Field label="Branch">
            <Select value={f.branch_id} onChange={set("branch_id")}>
              {(branches.data?.length ?? 0) > 1 && <option value="">All branches</option>}
              {branches.data?.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
            </Select>
          </Field>
          <Field label="Show">
            <Select value={f.status} onChange={set("status")}>
              <option value="all">Everything</option><option value="refused">Refused</option><option value="suspicious">Suspicious</option>
            </Select>
          </Field>
          <Field label="Reason">
            <Select value={f.reason} onChange={set("reason")}>
              <option value="">Any reason</option>
              <optgroup label="Refused">{Object.entries(REASON_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</optgroup>
              <optgroup label="Suspicious">{Object.entries(FLAG_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</optgroup>
            </Select>
          </Field>
        </div>
      </Card>

      <ErrorBox error={data.error} />
      {data.loading && !data.data ? <Spinner /> : s && data.data && (
        <>
          <div className="mb-6 grid grid-cols-2 gap-4 lg:grid-cols-4">
            <Stat label="Accepted" value={s.accepted} tone="green" icon={<CheckCircle2 className="h-5 w-5" />} />
            <Stat label="Refused" value={s.refused} tone="red" icon={<XCircle className="h-5 w-5" />} />
            <Stat label="Suspicious" value={s.suspicious} tone="amber" icon={<AlertTriangle className="h-5 w-5" />} hint="Accepted, but flagged" />
            <Stat label="Repeat scans" value={s.repeat_scans} icon={<Repeat2 className="h-5 w-5" />} hint="Already checked in, no new entry" />
          </div>
          <div className="mb-6 grid gap-4 lg:grid-cols-3">
            <Card title="Refused by reason">
              {s.refused_by_reason.length ? (
                <ul className="space-y-2 text-sm">{s.refused_by_reason.map((r) => (
                  <li key={r.reason} className="flex justify-between"><span>{REASON_LABEL[r.reason] ?? r.reason}</span><b>{r.count}</b></li>
                ))}</ul>
              ) : <p className="text-sm text-slate-500">Nothing refused in this period.</p>}
              {s.suspicious_by_flag.length > 0 && (
                <ul className="mt-4 space-y-2 border-t border-slate-100 pt-4 text-sm">{s.suspicious_by_flag.map((r) => (
                  <li key={r.flag} className="flex justify-between text-amber-800"><span>{FLAG_LABEL[r.flag] ?? r.flag}</span><b>{r.count}</b></li>
                ))}</ul>
              )}
            </Card>
            <TopMembers title="Most refusals" rows={s.top_refused_members} />
            <TopMembers title="Most suspicious check-ins" rows={s.top_suspicious_members} />
          </div>
          <Card title={`${data.data.total} ${data.data.total === 1 ? "attempt" : "attempts"}`}
            subtitle={data.data.phones_masked ? "Phone numbers show the last 4 digits only. The owner sees full numbers." : undefined}>
            {data.data.items.length ? (
              <Table head={["Time (IST)", "Member", "Branch", "Result", "Reason / flags", "Distance", "Accuracy"]}>
                {data.data.items.map((i) => (
                  <tr key={i.id}>
                    <Td className="whitespace-nowrap text-slate-600">{i.at_local}</Td>
                    <Td>
                      {i.member_id ? <Link href={`/app/members/${i.member_id}`} className="font-medium text-slate-900 hover:text-brand-700">{i.member_name}</Link>
                        : <span className="text-slate-500">{i.member_name}</span>}
                      {i.phone && <div className="font-mono text-xs text-slate-500">{i.phone}</div>}
                    </Td>
                    <Td>{i.branch_name}</Td>
                    <Td>
                      {i.status === "accepted"
                        ? <Badge tone={i.flags.length ? "amber" : "green"}>{i.flags.length ? "Suspicious" : "Accepted"}</Badge>
                        : <Badge tone={i.reason === "duplicate" ? "slate" : "red"}>{i.reason === "duplicate" ? "Repeat scan" : "Refused"}</Badge>}
                      {i.source === "manual" && <div className="mt-1 text-xs text-slate-500">Desk{i.staff_name ? `: ${i.staff_name}` : ""}</div>}
                    </Td>
                    <Td className="text-sm">
                      {i.reason && <div>{REASON_LABEL[i.reason] ?? i.reason}</div>}
                      {i.flags.map((fl) => <div key={fl} className="text-amber-800">{FLAG_LABEL[fl] ?? fl}</div>)}
                      {!i.reason && !i.flags.length && <span className="text-slate-400">—</span>}
                    </Td>
                    <Td className="whitespace-nowrap">{metres(i.distance_m)}</Td>
                    <Td className="whitespace-nowrap">{i.accuracy_m === null ? "—" : `±${i.accuracy_m} m`}</Td>
                  </tr>
                ))}
              </Table>
            ) : <Empty title="Nothing to review">No check-in attempts match these filters.</Empty>}
            {data.data.total > data.data.items.length && (
              <p className="mt-4 text-xs text-slate-500">Showing the latest {data.data.items.length}. Narrow the dates{has("data_export") ? " or export to Excel" : ""} to see the rest.</p>
            )}
          </Card>
          {org?.role === "owner" && <p className="mt-4 text-xs text-slate-500">Every Monday at 9 AM you get a short email of last week&apos;s refused and suspicious check-ins (only when there are some).</p>}
        </>
      )}
    </>
  );
}

function TopMembers({ title, rows }: { title: string; rows: Member[] }) {
  return (
    <Card title={title}>
      {rows.length ? (
        <ul className="space-y-2.5 text-sm">{rows.map((m) => (
          <li key={m.member_id} className="flex items-center justify-between gap-3">
            <span className="min-w-0">
              <Link href={`/app/members/${m.member_id}`} className="block truncate font-medium text-slate-900 hover:text-brand-700">{m.name}</Link>
              <span className="font-mono text-xs text-slate-500">{m.phone}</span>
            </span>
            <Badge>{m.count}</Badge>
          </li>
        ))}</ul>
      ) : <p className="text-sm text-slate-500">Nobody stands out.</p>}
    </Card>
  );
}

export default function Page() {
  return <Suspense fallback={<Spinner />}><ReviewPage /></Suspense>;
}
