"use client";
import { Palette, Save } from "lucide-react";
import { useState } from "react";
import { Btn, Callout, Panel, Pill, Toggle, errText, useFeedback } from "@/components/admin/kit";
import { ColorTriple, MotionPicker, ThemeCards, ThemePreview } from "@/components/theme-picker";
import { cx } from "@/components/ui";
import { api } from "@/lib/api";
import { PRESETS, resolve, type Colors, type GymTheme, type Motion } from "@/lib/theme";

export type ThemeAdmin = {
  available: boolean; plan_ok: boolean; feature_on: boolean; preset: string; motion: Motion | null; custom: Colors | null;
  allowed: string[]; owner_can_change: boolean; effective: GymTheme;
};

const START_CUSTOM: Colors = { menu: "#14213d", accent: "#fca311", tint: "#f7f7f2" };

/** Manima picks the gym's look: a ready-made theme or three custom colors, and what the owner may change. */
export function AppearanceTab({ id, theme, onSaved, goFeatures, goBilling }: {
  id: number; theme: ThemeAdmin; onSaved: () => void; goFeatures: () => void; goBilling: () => void;
}) {
  const { toast } = useFeedback();
  const [preset, setPreset] = useState(theme.preset);
  const [custom, setCustom] = useState<Colors>(theme.custom ?? START_CUSTOM);
  const [motion, setMotion] = useState<Motion>(theme.motion ?? PRESETS.find((p) => p.id === theme.preset)?.motion ?? "glide");
  const [allowed, setAllowed] = useState<string[]>(theme.allowed);
  const [ownerCan, setOwnerCan] = useState(theme.owner_can_change);
  const [busy, setBusy] = useState(false);
  const isCustom = preset === "custom";
  const draft: GymTheme = { preset, motion, custom: isCustom ? custom : null };
  const notes = resolve(draft).notes;
  const pick = (p: string) => { setPreset(p); if (p !== "custom") setMotion(PRESETS.find((x) => x.id === p)!.motion); };
  const allowList = [...PRESETS.map((p) => ({ id: p.id, name: p.name })), { id: "custom", name: "Custom colors" }];

  const save = async () => {
    setBusy(true);
    try {
      await api(`/platform/tenants/${id}/theme`, { org: false, method: "PUT", body: {
        preset, motion, custom: isCustom || theme.custom ? custom : null, allowed: allowed.filter((a) => a !== "custom" || isCustom || theme.custom), owner_can_change: ownerCan } });
      toast("Theme saved"); onSaved();
    } catch (e) { toast(errText(e), "error"); } finally { setBusy(false); }
  };

  return (
    <div className="space-y-6">
      {!theme.plan_ok ? (
        <Callout tone="warn" title="Custom themes are only for Plus and Premium gyms" action={<Btn size="sm" variant="secondary" onClick={goBilling}>Change plan</Btn>}>
          This gym is on a plan without themes, so it uses the default look.
        </Callout>
      ) : !theme.feature_on ? (
        <Callout tone="info" title="The Custom themes add-on is off for this gym" action={<Btn size="sm" variant="secondary" onClick={goFeatures}>Turn it on in Features</Btn>}>
          You can set the theme now. The gym sees it once you turn the add-on on, which is when you start charging for it.
        </Callout>
      ) : (
        <Callout tone="success" title="Custom themes are on for this gym">Everyone at this gym, staff and members, sees the theme below.</Callout>
      )}

      <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <div className="space-y-6">
          <Panel title="Theme" subtitle="Pick a ready-made theme or set three colors for this gym.">
            <ThemeCards value={preset} onChange={pick} custom={null} />
            <button type="button" onClick={() => pick("custom")}
              className={cx("mt-3 flex w-full items-center gap-3 rounded-2xl p-3 text-left ring-1 transition", isCustom ? "bg-brand-50 ring-2 ring-brand-500" : "bg-white ring-slate-200 hover:ring-brand-300")}>
              <span className="grid h-9 w-9 place-items-center rounded-xl bg-gradient-to-br from-slate-800 via-amber-500 to-slate-100 text-white"><Palette className="h-4 w-4" /></span>
              <span><span className="block text-sm font-semibold">Custom colors</span><span className="block text-xs text-slate-500">Match the gym&apos;s own brand with three colors</span></span>
            </button>
            {isCustom && (
              <div className="mt-4 space-y-3">
                <ColorTriple value={custom} onChange={setCustom} />
                {notes.length > 0 && <Callout tone="warn" title="We adjusted a color so text stays readable">{notes.join(" ")}</Callout>}
              </div>
            )}
          </Panel>
          <Panel title="Animation style" subtitle="How the menu highlight and page changes move.">
            <MotionPicker value={motion} onChange={setMotion} />
          </Panel>
          <Panel title="What the gym owner can do">
            <div className="flex items-start justify-between gap-4">
              <div><div className="text-sm font-semibold">Owner can switch themes</div><div className="text-sm text-slate-500">In Settings → Appearance, between the themes you tick below.</div></div>
              <Toggle on={ownerCan} onChange={setOwnerCan} label="Owner can switch themes" />
            </div>
            {ownerCan && (
              <div className="mt-4 flex flex-wrap gap-2">
                {allowList.map((a) => {
                  const on = allowed.includes(a.id) || a.id === preset;
                  const unavailable = a.id === "custom" && !isCustom && !theme.custom;
                  return (
                    <button key={a.id} type="button" disabled={a.id === preset || unavailable}
                      onClick={() => setAllowed(on ? allowed.filter((x) => x !== a.id) : [...allowed, a.id])}
                      className={cx("rounded-full px-3 py-1.5 text-sm font-semibold ring-1 transition disabled:cursor-not-allowed disabled:opacity-60",
                        on && !unavailable ? "bg-brand-50 text-brand-700 ring-brand-300" : "bg-white text-slate-500 ring-slate-200 hover:ring-brand-300")}>
                      {on && !unavailable ? "✓ " : ""}{a.name}
                    </button>
                  );
                })}
              </div>
            )}
          </Panel>
        </div>
        <div className="space-y-3 xl:sticky xl:top-6 xl:self-start">
          <div className="flex items-center justify-between gap-2">
            <div className="text-sm font-semibold text-slate-700">Live preview <span className="font-normal text-slate-500">· click the menu</span></div>
            {theme.available && <Pill tone="green">Live for this gym: {resolve(theme.effective).name}</Pill>}
          </div>
          <ThemePreview theme={draft} />
          <Btn className="w-full" loading={busy} onClick={save} disabled={!theme.plan_ok}><Save className="h-4 w-4" />Save theme</Btn>
        </div>
      </div>
    </div>
  );
}
