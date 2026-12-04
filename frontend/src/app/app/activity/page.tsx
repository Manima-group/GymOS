"use client";
import { AnimatePresence, motion } from "framer-motion";
import {
  Banknote, Building2, Download, FileSpreadsheet, History, IdCard, LifeBuoy, Settings, ShoppingBag, UserPlus, Users, UsersRound,
} from "lucide-react";
import { useEffect, useState, type ComponentType } from "react";
import { Locked, PageHeader } from "@/components/shell";
import { Button, Card, Empty, ErrorBox, Select, Skeleton, cx } from "@/components/ui";
import { api, inr } from "@/lib/api";
import { useSession } from "@/lib/session";

type Item = { id: number; at: string; user_id: number | null; who: string; action: string; entity: string; entity_id: string; data: Record<string, unknown> };
type Page = { items: Item[]; next_before_id: number | null };

const AREAS: { key: string; label: string; icon: ComponentType<{ className?: string }>; tone: string }[] = [
  { key: "member", label: "Members", icon: Users, tone: "bg-blue-50 text-blue-600" },
  { key: "subscription", label: "Memberships", icon: IdCard, tone: "bg-violet-50 text-violet-600" },
  { key: "payment", label: "Payments", icon: Banknote, tone: "bg-emerald-50 text-emerald-600" },
  { key: "lead", label: "Enquiries", icon: UserPlus, tone: "bg-brand-50 text-brand-600" },
  { key: "staff", label: "Staff", icon: UsersRound, tone: "bg-slate-100 text-slate-700" },
  { key: "pos", label: "Shop", icon: ShoppingBag, tone: "bg-pink-50 text-pink-600" },
  { key: "expense", label: "Expenses", icon: Banknote, tone: "bg-amber-50 text-amber-700" },
  { key: "export", label: "Downloads", icon: Download, tone: "bg-red-50 text-red-600" },
  { key: "branch", label: "Branches", icon: Building2, tone: "bg-slate-100 text-slate-700" },
  { key: "org", label: "Settings", icon: Settings, tone: "bg-slate-100 text-slate-700" },
];
const OTHER = { icon: History, tone: "bg-slate-100 text-slate-600" };

const VERB: Record<string, string> = {
  "member.create": "added member", "member.update": "updated member", "members.import": "imported members from Excel",
  "subscription.create": "sold a membership to", "subscription.cancel": "cancelled the membership of",
  "subscription.change_plan": "changed the plan of", "subscription.transfer": "transferred a membership",
  "subscription.extend": "added days for", "subscription.extend_all": "added days for all members",
  "subscription.due_date": "changed the due date for",
  "payment.create": "took a payment", "payment.void": "cancelled a payment", "payment.refund": "refunded a payment",
  "lead.create": "added enquiry", "lead.status": "moved enquiry", "lead.contact": "contacted enquiry", "lead.assign": "assigned enquiry",
  "leads.import": "imported enquiries", "staff.create": "added staff member", "staff.update": "changed staff member",
  "staff.permissions": "changed permissions of", "staff.sign_out": "signed out everywhere:",
  "export.members": "downloaded the member list", "export.payments": "downloaded payments", "export.leads": "downloaded enquiries",
  "export.checkin_review": "downloaded the check-in review", "pos.sale": "made a shop sale", "pos.void": "cancelled a shop sale",
  "pos.stock": "changed shop stock", "expense.create": "added an expense", "expense.update": "edited an expense",
  "expense.delete": "deleted an expense", "branch.create": "added branch", "branch.checkin_settings": "changed check-in rules for",
  "branch.rotate_secret": "replaced the poster QR of", "org.go_live": "started the gym", "org.theme": "changed the app look",
  "org.billing_settings": "changed billing settings", "settings.upi": "changed the UPI ID", "support.open": "Manima support opened the gym",
};

function describe(i: Item): { text: string; detail?: string } {
  const d = i.data ?? {};
  const name = (d.name ?? d.member ?? d.full_name) as string | undefined;
  const verb = VERB[i.action] ?? i.action.replaceAll(".", " ").replaceAll("_", " ");
  const bits: string[] = [];
  if (d.amount != null) bits.push(inr(d.amount as number));
  if (d.method) bits.push(String(d.method));
  if (d.plan) bits.push(String(d.plan));
  if (d.before && d.after) bits.push(`${d.before} → ${d.after}`);
  if (d.reason) bits.push(String(d.reason));
  if (d.kind) bits.push(String(d.kind));
  if (d.rows != null) bits.push(`${d.rows} rows`);
  if (d.created != null) bits.push(`${d.created} added`);
  if (Array.isArray(d.grants) && d.grants.length) bits.push(`+ ${(d.grants as string[]).join(", ")}`);
  if (Array.isArray(d.revokes) && d.revokes.length) bits.push(`− ${(d.revokes as string[]).join(", ")}`);
  return { text: `${verb}${name ? ` ${name}` : ""}`, detail: bits.join(" · ") || undefined };
}

const dayKey = (s: string) => new Date(s).toDateString();
const dayLabel = (s: string) => {
  const d = new Date(s), t = new Date();
  const y = new Date(); y.setDate(t.getDate() - 1);
  if (d.toDateString() === t.toDateString()) return "Today";
  if (d.toDateString() === y.toDateString()) return "Yesterday";
  return d.toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "short" });
};

export default function Activity() {
  const { has, org } = useSession();
  const [area, setArea] = useState("");
  const [who, setWho] = useState("");
  const [items, setItems] = useState<Item[]>([]);
  const [next, setNext] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const [staff, setStaff] = useState<{ user_id: number; full_name: string }[]>([]);
  const ok = has("activity_log") && org?.role === "owner";

  const load = async (before?: number) => {
    setLoading(true); setError(null);
    try {
      const q = new URLSearchParams({ limit: "50" });
      if (area) q.set("area", area);
      if (who) q.set("user_id", who);
      if (before) q.set("before_id", String(before));
      const p = await api<Page>(`/activity?${q}`);
      setItems((cur) => (before ? [...cur, ...p.items] : p.items));
      setNext(p.next_before_id);
    } catch (e) { setError(e); } finally { setLoading(false); }
  };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { if (ok) load(); }, [area, who, ok]);
  useEffect(() => { if (ok) api("/staff").then(setStaff).catch(() => setStaff([])); }, [ok]);
  if (!has("activity_log")) return <Locked feature="activity_log" />;
  if (!ok) return <Empty title="Only the owner can see the activity log" />;

  const days = items.reduce<{ key: string; label: string; items: Item[] }[]>((acc, i) => {
    const k = dayKey(i.at);
    if (acc.at(-1)?.key !== k) acc.push({ key: k, label: dayLabel(i.at), items: [] });
    acc.at(-1)!.items.push(i);
    return acc;
  }, []);

  return (
    <>
      <PageHeader title="Activity log" subtitle="Who did what in your gym, newest first. Nobody can edit or delete this list."
        eyebrow={<span className="inline-flex items-center gap-1.5"><History className="h-4 w-4" />Owner only</span>} />
      <div className="mb-6 flex flex-wrap items-center gap-2">
        <button onClick={() => setArea("")} className={cx("rounded-full px-3.5 py-1.5 text-sm font-semibold ring-1 transition",
          !area ? "bg-ink text-white ring-ink" : "bg-white text-slate-600 ring-slate-200 hover:ring-brand-300")}>Everything</button>
        {AREAS.map((a) => (
          <button key={a.key} onClick={() => setArea(a.key === area ? "" : a.key)} className={cx("inline-flex items-center gap-1.5 rounded-full px-3.5 py-1.5 text-sm font-semibold ring-1 transition",
            area === a.key ? "bg-ink text-white ring-ink" : "bg-white text-slate-600 ring-slate-200 hover:ring-brand-300")}>
            <a.icon className="h-3.5 w-3.5" />{a.label}
          </button>
        ))}
        <Select aria-label="Staff member" className="ml-auto !w-auto" value={who} onChange={(e) => setWho(e.target.value)}>
          <option value="">Everyone</option>
          {staff.map((s) => <option key={s.user_id} value={s.user_id}>{s.full_name}</option>)}
        </Select>
      </div>
      <ErrorBox error={error} />
      {loading && !items.length ? <Card><div className="space-y-4">{[0, 1, 2, 3, 4].map((i) => <Skeleton key={i} className="h-12" />)}</div></Card>
        : !items.length ? <Empty title="Nothing here yet" icon={FileSpreadsheet}>Actions by you and your staff will show up here as they happen.</Empty> : (
          <div className="space-y-6">
            {days.map((d) => (
              <Card key={d.key} className="!p-0">
                <div className="sticky top-14 z-10 rounded-t-3xl border-b border-slate-100 bg-white/90 px-5 py-3 text-sm font-bold text-slate-700 backdrop-blur lg:top-0">{d.label}
                  <span className="ml-2 font-medium text-slate-400">{d.items.length}</span></div>
                <ol className="relative px-5 py-2">
                  <span aria-hidden className="absolute bottom-4 left-[38px] top-4 w-px bg-slate-100" />
                  <AnimatePresence initial={false}>
                    {d.items.map((i) => {
                      const a = AREAS.find((x) => i.action.startsWith(x.key + ".") || i.action.startsWith(x.key + "s.")) ?? OTHER;
                      const t = describe(i);
                      const support = i.action.startsWith("support.");
                      return (
                        <motion.li key={i.id} layout initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} className="relative flex gap-4 py-2.5">
                          <span className={cx("relative z-[1] grid h-9 w-9 shrink-0 place-items-center rounded-xl ring-4 ring-white", support ? "bg-red-50 text-red-600" : a.tone)}>
                            {support ? <LifeBuoy className="h-4 w-4" /> : <a.icon className="h-4 w-4" />}
                          </span>
                          <div className="min-w-0 flex-1 pt-0.5">
                            <div className="text-sm text-slate-800"><b className="font-semibold">{i.who}</b> {t.text}</div>
                            {t.detail && <div className="mt-0.5 truncate text-xs text-slate-500">{t.detail}</div>}
                          </div>
                          <time className="shrink-0 pt-1 text-xs tabular-nums text-slate-400">{new Date(i.at).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" })}</time>
                        </motion.li>
                      );
                    })}
                  </AnimatePresence>
                </ol>
              </Card>
            ))}
            {next && <div className="text-center"><Button variant="secondary" loading={loading} onClick={() => load(next)}>Show older</Button></div>}
          </div>
        )}
    </>
  );
}
