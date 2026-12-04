"use client";
import { CheckCircle2, ExternalLink, Globe, ImageIcon, Images, Megaphone, Smartphone } from "lucide-react";
import { useState } from "react";
import { Btn, Callout, FormField, Panel, Pill, TextInput, Toggle, errText, useFeedback } from "@/components/admin/kit";
import { GymMark } from "@/components/id-card";
import { api } from "@/lib/api";
import type { GymBrand } from "@/lib/brand";

export type WhiteLabelAdmin = {
  feature_on: boolean; in_plan: boolean; custom_domain: string | null; profile: GymBrand;
  has_logo: boolean; has_cover: boolean; photos: number; banners: number;
};

/** Manima's switch for a gym's own app (white-label) and its own web address. The owner does the branding. */
export function WhiteLabelTab({ id, wl, onSaved }: { id: number; wl: WhiteLabelAdmin; onSaved: () => void }) {
  const { toast } = useFeedback();
  const [busy, setBusy] = useState<string | null>(null);
  const [domain, setDomain] = useState(wl.custom_domain ?? "");
  const p = wl.profile;
  const app = typeof window === "undefined" ? "" : window.location.origin;

  const toggle = async (on: boolean) => {
    setBusy("toggle");
    try {
      await api(`/platform/tenants/${id}/features/white_label`, { org: false, method: "PUT", body: { enabled: on, note: on ? "white-label add-on" : "" } });
      toast(on ? "White-label is on for this gym" : "White-label is off"); onSaved();
    } catch (e) { toast(errText(e), "error"); } finally { setBusy(null); }
  };
  const saveDomain = async (value: string) => {
    setBusy("domain");
    try {
      await api(`/platform/tenants/${id}/white-label`, { org: false, method: "PUT", body: { custom_domain: value } });
      toast(value ? "Web address saved" : "Web address removed"); onSaved();
    } catch (e) { toast(errText(e), "error"); } finally { setBusy(null); }
  };
  const checks = [
    { ok: wl.has_logo, label: "Logo", icon: ImageIcon }, { ok: wl.has_cover, label: "Cover photo", icon: ImageIcon },
    { ok: wl.banners > 0, label: `${wl.banners} banner${wl.banners === 1 ? "" : "s"}`, icon: Megaphone }, { ok: wl.photos > 0, label: `${wl.photos} photo${wl.photos === 1 ? "" : "s"}`, icon: Images },
  ];

  return (
    <div className="space-y-6">
      {wl.feature_on
        ? <Callout tone="success" title="This gym has its own app">Members and staff see the gym&apos;s brand. Gym-OS and Manima don&apos;t appear on its login pages, member app, receipts, QR posters or messages.</Callout>
        : <Callout tone="info" title="White-label is off for this gym">Turn it on to let the owner add a logo, cover photo, colours and banners. It&apos;s an add-on: no plan includes it by default.</Callout>}

      <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <div className="space-y-6">
          <Panel title="Gym's own app" subtitle="Switch the add-on on or off for this gym." action={<Toggle on={wl.feature_on} disabled={busy === "toggle"} onChange={toggle} label="White-label" />}>
            <ul className="grid gap-2 sm:grid-cols-2">
              {checks.map((c) => (
                <li key={c.label} className="flex items-center gap-2 rounded-xl bg-slate-50 px-3 py-2 text-sm ring-1 ring-slate-200/70">
                  <c.icon className="h-4 w-4 text-slate-400" /><span className="flex-1 text-slate-700">{c.label}</span>
                  {c.ok ? <CheckCircle2 className="h-4 w-4 text-emerald-500" /> : <Pill>Not yet</Pill>}
                </li>
              ))}
            </ul>
            <p className="mt-3 text-xs text-slate-500">The owner sets these in their app under Your gym → Your gym&apos;s app.</p>
          </Panel>

          <Panel title="Own web address (optional)" subtitle="For example app.powerfitgym.in in place of our address.">
            <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); saveDomain(domain); }}>
              <FormField label="Web address" help="Without https://. Leave empty to remove.">
                <TextInput value={domain} onChange={(e) => setDomain(e.target.value)} placeholder="app.powerfitgym.in" spellCheck={false} />
              </FormField>
              <div className="flex gap-2">
                <Btn type="submit" loading={busy === "domain"} disabled={domain.trim() === (wl.custom_domain ?? "")}>Save address</Btn>
                {wl.custom_domain && <Btn type="button" variant="secondary" onClick={() => { setDomain(""); saveDomain(""); }}>Remove</Btn>}
              </div>
            </form>
            <div className="mt-5 rounded-xl bg-slate-50 p-4 text-sm text-slate-600 ring-1 ring-slate-200/70">
              <div className="mb-1.5 flex items-center gap-1.5 font-semibold text-slate-800"><Globe className="h-4 w-4" />What the gym does</div>
              <p>In their domain&apos;s DNS, add a <b>CNAME</b> record for <code className="rounded bg-white px-1">{wl.custom_domain?.split(".")[0] ?? "app"}</code> pointing to our app address{app ? <> (<code className="rounded bg-white px-1">{app.replace(/^https?:\/\//, "")}</code>)</> : null}. Our server gets the HTTPS certificate on the first visit. Steps for our server are in docs/WHITE_LABEL.md.</p>
            </div>
          </Panel>
        </div>

        <Panel title="What members see" subtitle="Live from the gym's settings.">
          <div className="overflow-hidden rounded-2xl ring-1 ring-slate-200">
            <div className="relative h-36" style={{ background: p.menu ?? "#0f172a" }}>
              {p.cover_url && <img src={p.cover_url} alt="" className="absolute inset-0 h-full w-full object-cover" />}
              <div className="absolute inset-0 bg-gradient-to-t from-black/60 to-transparent" />
              <div className="absolute bottom-3 left-4 flex items-center gap-3 text-white">
                <GymMark name={p.app_name} logoUrl={p.logo_url} color={p.accent} className="h-12 w-12 rounded-xl text-lg ring-2 ring-white" />
                <div><div className="font-bold">{p.app_name}</div>{p.tagline && <div className="text-xs opacity-80">{p.tagline}</div>}</div>
              </div>
            </div>
            <div className="space-y-2 p-4 text-sm">
              <a className="flex items-center gap-2 font-semibold text-brand-600 hover:underline" href={`/m/${p.gym_code}`} target="_blank" rel="noopener noreferrer"><Smartphone className="h-4 w-4" />Member app: /m/{p.gym_code}<ExternalLink className="h-3.5 w-3.5" /></a>
              <a className="flex items-center gap-2 font-semibold text-brand-600 hover:underline" href={`/g/${p.gym_code}`} target="_blank" rel="noopener noreferrer"><Smartphone className="h-4 w-4" />Staff login: /g/{p.gym_code}<ExternalLink className="h-3.5 w-3.5" /></a>
              {wl.custom_domain && wl.feature_on && <a className="flex items-center gap-2 font-semibold text-brand-600 hover:underline" href={`https://${wl.custom_domain}`} target="_blank" rel="noopener noreferrer"><Globe className="h-4 w-4" />{wl.custom_domain}<ExternalLink className="h-3.5 w-3.5" /></a>}
            </div>
          </div>
        </Panel>
      </div>
    </div>
  );
}
