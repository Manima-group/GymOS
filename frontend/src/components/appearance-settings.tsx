"use client";
import { Lock, Palette } from "lucide-react";
import { useState } from "react";
import { ThemeCards, ThemePreview } from "./theme-picker";
import { toast } from "./toast";
import { Button, Card, ErrorBox, Spinner, useLoad, useSubmit } from "./ui";
import { api } from "@/lib/api";
import { PRESETS, applyTheme, resolve, type Colors, type GymTheme } from "@/lib/theme";

type View = { available: boolean; plan_ok: boolean; allowed: string[]; owner_can_change: boolean; custom: Colors | null; theme: GymTheme };

/** Settings → Appearance for the gym owner. */
export function AppearanceSettings() {
  const v = useLoad<View>(() => api("/settings/appearance"));
  const [pick, setPick] = useState<string | null>(null);
  const { busy, error, run } = useSubmit();
  if (v.loading && !v.data) return <Spinner />;
  if (!v.data) return <ErrorBox error={v.error} />;
  const d = v.data;
  const preset = pick ?? d.theme.preset;
  const draft: GymTheme = { preset, motion: preset === d.theme.preset ? d.theme.motion : PRESETS.find((p) => p.id === preset)?.motion, custom: preset === "custom" ? d.custom : null };

  if (!d.available) return (
    <Card>
      <div className="flex flex-col items-center gap-3 py-6 text-center">
        <span className="grid h-14 w-14 place-items-center rounded-2xl bg-gradient-to-br from-brand-400 to-brand-600 text-[var(--brand-contrast)] shadow-glow"><Palette className="h-7 w-7" /></span>
        <h3 className="text-lg font-bold">Premium themes</h3>
        <p className="max-w-md text-sm text-slate-500">
          {d.plan_ok ? "Give your gym its own look: five premium themes with their own animations, or your brand colors. Ask Manima to unlock them."
            : "Premium themes are available on the Plus and Premium plans. Ask Manima to upgrade your plan and unlock them."}
        </p>
        <div className="mt-2 grid w-full max-w-2xl gap-3 sm:grid-cols-5">
          {PRESETS.map((p) => (
            <div key={p.id} className="overflow-hidden rounded-xl ring-1 ring-slate-200">
              <div className="flex h-10"><span className="flex-[1.6]" style={{ background: p.colors.menu }} /><span className="flex-1" style={{ background: p.colors.accent }} /><span className="flex-1" style={{ background: p.colors.tint }} /></div>
              <div className="flex items-center justify-center gap-1 py-1.5 text-xs font-semibold text-slate-600"><Lock className="h-3 w-3" />{p.name}</div>
            </div>
          ))}
        </div>
      </div>
    </Card>
  );

  return (
    <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
      <Card title="Theme" subtitle={d.owner_can_change ? "Pick the look for your staff screens and the member app." : "Manima has set the theme for your gym."}>
        <ThemeCards value={preset} onChange={setPick} allowed={d.allowed} custom={d.custom} disabled={!d.owner_can_change} />
        <ErrorBox error={error} />
        {d.owner_can_change && (
          <Button className="mt-5 w-full" loading={busy} disabled={preset === d.theme.preset} onClick={() => run(async () => {
            const r = await api<View>("/settings/appearance", { method: "PUT", body: { preset, motion: draft.motion } });
            applyTheme(r.theme); setPick(null); v.reload();
            toast.success("Theme applied", `${resolve(r.theme).name} is now live for everyone at your gym`);
          })}>Apply theme</Button>
        )}
      </Card>
      <div className="space-y-2">
        <div className="text-sm font-semibold text-slate-700">Preview <span className="font-normal text-slate-500">· click the menu</span></div>
        <ThemePreview theme={draft} />
      </div>
    </div>
  );
}
