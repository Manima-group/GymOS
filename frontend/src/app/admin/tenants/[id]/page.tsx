"use client";
import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import {
  ArrowLeft, CreditCard, GitBranch, History, LayoutGrid, LifeBuoy, Mail, MessageSquare, Palette, Phone, SlidersHorizontal, Smartphone, ToggleRight,
} from "lucide-react";
import { AppearanceTab } from "./appearance";
import { WhiteLabelTab } from "./white-label";
import { Avatar, Btn, Callout, PageSkeleton, Pill, StatusPill, Tabs, type TabDef } from "@/components/admin/kit";
import { ErrorBox, useLoad } from "@/components/ui";
import { api, fmtDate } from "@/lib/api";
import {
  ActivityTab, BillingTab, BranchesTab, FeaturesTab, LimitsTab, MessagesTab, PaymentDialog, SummaryTab, SupportTab,
  type Detail, type Feature, type Plan,
} from "./tabs";

const TABS: TabDef[] = [
  { id: "summary", label: "Summary", icon: LayoutGrid },
  { id: "billing", label: "Plan & billing", icon: CreditCard },
  { id: "features", label: "Features", icon: ToggleRight },
  { id: "limits", label: "Limits", icon: SlidersHorizontal },
  { id: "appearance", label: "Theme", icon: Palette },
  { id: "white-label", label: "White-label", icon: Smartphone },
  { id: "messages", label: "Message credits", icon: MessageSquare },
  { id: "branches", label: "Branches & staff", icon: GitBranch },
  { id: "activity", label: "Activity", icon: History },
  { id: "support", label: "Support access", icon: LifeBuoy },
];

export default function GymPage() {
  return <Suspense fallback={<PageSkeleton />}><Gym /></Suspense>;
}

function Gym() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const sp = useSearchParams();
  const tab = TABS.some((t) => t.id === sp.get("tab")) ? sp.get("tab")! : "summary";
  const setTab = (t: string) => router.replace(`/admin/tenants/${id}${t === "summary" ? "" : `?tab=${t}`}`, { scroll: false });
  const [paying, setPaying] = useState(false);

  const t = useLoad<Detail>(() => api(`/platform/tenants/${id}`, { org: false }), [id]);
  const features = useLoad<Feature[]>(() => api("/platform/features", { org: false }));
  const plans = useLoad<Plan[]>(() => api("/platform/plans", { org: false }));

  if (t.loading && !t.data) return <PageSkeleton />;
  if (t.error) return <ErrorBox error={t.error} />;
  const x = t.data!;
  const ctx = { x, reload: t.reload, features: features.data ?? [], plans: plans.data ?? [], setTab, openPayment: () => setPaying(true) };
  const overrides = x.overrides.length;
  const tabs = TABS.map((d) => d.id === "features" && overrides ? { ...d, badge: <Pill tone="orange">{overrides}</Pill> } : d);

  return (
    <>
      <Link href="/admin/tenants" className="adm-fade mb-4 inline-flex items-center gap-1.5 text-sm font-semibold text-slate-500 transition hover:text-slate-900">
        <ArrowLeft className="h-4 w-4" />All gyms
      </Link>

      <div className="adm-fade-up mb-6 flex flex-wrap items-start justify-between gap-4">
        <div className="flex min-w-0 items-center gap-4">
          <Avatar name={x.name} size="lg" />
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="text-2xl font-extrabold tracking-tight text-slate-900 sm:text-[28px]">{x.name}</h1>
              <StatusPill status={x.status} help />
              <Pill tone="orange">{x.plan_name} plan</Pill>
            </div>
            <div className="mt-1 flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-slate-500">
              {x.owner && <span>Owner: <b className="font-semibold text-slate-700">{x.owner.name}</b></span>}
              {(x.owner?.phone ?? x.phone) && <a href={`tel:${x.owner?.phone ?? x.phone}`} className="inline-flex items-center gap-1 hover:text-brand-600"><Phone className="h-3.5 w-3.5" />{x.owner?.phone ?? x.phone}</a>}
              {(x.owner?.email ?? x.email) && <a href={`mailto:${x.owner?.email ?? x.email}`} className="inline-flex items-center gap-1 hover:text-brand-600"><Mail className="h-3.5 w-3.5" />{x.owner?.email ?? x.email}</a>}
              <span>On Gym-OS since {fmtDate(x.created_at)}</span>
            </div>
          </div>
        </div>
        <div className="flex gap-2">
          <Btn variant="secondary" onClick={() => setTab("support")}><LifeBuoy className="h-4 w-4" />Open as support</Btn>
          <Btn onClick={() => setPaying(true)}><CreditCard className="h-4 w-4" />Record payment</Btn>
        </div>
      </div>

      {x.attention.length > 0 && (
        <div className="adm-stagger mb-6 space-y-2">
          {x.attention.map((a) => (
            <Callout key={a.code} tone={a.level === "danger" ? "danger" : a.level === "warn" ? "warn" : "info"} title={a.text}
              action={a.code.startsWith("limit") ? <Btn size="sm" variant="secondary" onClick={() => setTab("billing")}>Change plan</Btn>
                : a.code === "low_credits" ? <Btn size="sm" variant="secondary" onClick={() => setTab("messages")}>Add credits</Btn>
                : <Btn size="sm" variant="secondary" onClick={() => setPaying(true)}>Record payment</Btn>} />
          ))}
        </div>
      )}

      <Tabs tabs={tabs} value={tab} onChange={setTab} />
      <div key={tab} className="adm-fade-up mt-6">
        {tab === "summary" && <SummaryTab {...ctx} />}
        {tab === "billing" && <BillingTab {...ctx} />}
        {tab === "features" && <FeaturesTab {...ctx} />}
        {tab === "limits" && <LimitsTab {...ctx} />}
        {tab === "appearance" && x.theme && <AppearanceTab key={JSON.stringify(x.theme)} id={x.id} theme={x.theme} onSaved={t.reload} goFeatures={() => setTab("features")} goBilling={() => setTab("billing")} />}
        {tab === "white-label" && x.white_label && <WhiteLabelTab id={x.id} wl={x.white_label} onSaved={t.reload} />}
        {tab === "messages" && <MessagesTab {...ctx} />}
        {tab === "branches" && <BranchesTab {...ctx} />}
        {tab === "activity" && <ActivityTab {...ctx} />}
        {tab === "support" && <SupportTab {...ctx} />}
      </div>

      <PaymentDialog open={paying} onClose={() => setPaying(false)} {...ctx} />
    </>
  );
}
