"use client";
/**
 * Gym themes (paid add-on for Plus and Premium gyms; see backend app/core/themes.py).
 * A theme is three colors (menu, accent, tint) plus a motion style. Everything else (hover, text,
 * the brand color scale used by buttons and badges) is worked out here, with contrast checks, and
 * written as CSS variables on <html>.
 */
import { useSyncExternalStore } from "react";

export type Motion = "glide" | "shimmer" | "breathe" | "rise" | "aurora";
export type Colors = { menu: string; accent: string; tint: string };
export type GymTheme = { preset: string; motion?: Motion | null; custom?: Colors | null };

export const PRESETS: { id: string; name: string; motion: Motion; colors: Colors; names: [string, string, string]; solid?: boolean; motionLabel: string }[] = [
  { id: "ember", name: "Midnight Ember", motion: "glide", colors: { menu: "#0f1b33", accent: "#f97316", tint: "#f8fafc" }, names: ["Midnight navy", "Ember orange", "Soft white"], motionLabel: "The highlight springs to the page you pick, and the page slides in." },
  { id: "sapphire", name: "Royal Sapphire", motion: "shimmer", colors: { menu: "#13235b", accent: "#d4a537", tint: "#f8f5ec" }, names: ["Deep sapphire", "Antique gold", "Ivory"], solid: true, motionLabel: "A gold sheen sweeps over the selected page." },
  { id: "emerald", name: "Emerald Luxe", motion: "breathe", colors: { menu: "#0b3b2e", accent: "#10b981", tint: "#f6f1e6" }, names: ["Forest emerald", "Fresh mint", "Champagne"], motionLabel: "The selected page glows softly, and content grows into place." },
  { id: "graphite", name: "Graphite Rose", motion: "rise", colors: { menu: "#1f1f24", accent: "#d98b7b", tint: "#fdf6f4" }, names: ["Graphite", "Rose gold", "Blush"], motionLabel: "A slim marker grows on the selected page, and cards rise into place." },
  { id: "plum", name: "Plum Aurora", motion: "aurora", colors: { menu: "#2a1340", accent: "#8b5cf6", tint: "#f7f4fc" }, names: ["Royal plum", "Soft violet", "Aurora teal"], motionLabel: "Light drifts slowly across the menu, and content comes into focus." },
];
export const MOTIONS: { id: Motion; name: string }[] = [
  { id: "glide", name: "Glide" }, { id: "shimmer", name: "Shimmer" }, { id: "breathe", name: "Breathe" }, { id: "rise", name: "Rise" }, { id: "aurora", name: "Aurora" },
];
export const DEFAULT_THEME: GymTheme = { preset: "ember", motion: "glide", custom: null };

/* ---------------- color math ---------------- */
type RGB = [number, number, number];
const hex2rgb = (h: string): RGB => { const n = parseInt(h.replace("#", ""), 16); return [(n >> 16) & 255, (n >> 8) & 255, n & 255]; };
const rgb2hex = (c: RGB) => "#" + c.map((x) => Math.round(Math.max(0, Math.min(255, x))).toString(16).padStart(2, "0")).join("");
export const mix = (a: string, b: string, t: number) => { const x = hex2rgb(a), y = hex2rgb(b); return rgb2hex([0, 1, 2].map((i) => x[i] + (y[i] - x[i]) * t) as RGB); };
export function luminance(h: string) {
  const c = hex2rgb(h).map((v) => { const s = v / 255; return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4; });
  return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
}
export const contrast = (a: string, b: string) => { const [l1, l2] = [luminance(a), luminance(b)].sort((x, y) => y - x); return (l1 + 0.05) / (l2 + 0.05); };
const rgba = (h: string, a: number) => { const [r, g, b] = hex2rgb(h); return `rgb(${r} ${g} ${b} / ${a})`; };

export type Resolved = { colors: Colors; motion: Motion; solid: boolean; notes: string[]; name: string };

/** Turn a stored theme into the colors actually used, fixing anything that would be hard to read. */
export function resolve(t: GymTheme | null | undefined): Resolved {
  const theme = t ?? DEFAULT_THEME;
  const preset = PRESETS.find((p) => p.id === theme.preset);
  const fallback = (preset ?? PRESETS[0]).colors;
  const ok = (h?: string) => !!h && /^#[0-9a-fA-F]{6}$/.test(h);
  const c = theme.preset === "custom" && theme.custom ? theme.custom : fallback;
  const base: Colors = { menu: ok(c.menu) ? c.menu : fallback.menu, accent: ok(c.accent) ? c.accent : fallback.accent, tint: ok(c.tint) ? c.tint : fallback.tint };
  const notes: string[] = [];
  let { menu, accent, tint } = base;
  // White menu text needs a dark menu.
  let guard = 0;
  while (contrast(menu, "#ffffff") < 7 && guard++ < 12) menu = mix(menu, "#000000", 0.12);
  if (menu !== base.menu) notes.push("Menu color darkened so the white menu text stays readable.");
  // The page background must stay light so dark text reads well.
  guard = 0;
  while (luminance(tint) < 0.82 && guard++ < 12) tint = mix(tint, "#ffffff", 0.25);
  if (tint !== base.tint) notes.push("Background tint lightened so page text stays readable.");
  // The accent must stand out on white cards (buttons, links, icons).
  guard = 0;
  while (contrast(accent, "#ffffff") < 2.2 && guard++ < 12) accent = mix(accent, "#000000", 0.1);
  if (accent !== base.accent) notes.push("Highlight color deepened so it shows up on white cards.");
  return { colors: { menu, accent, tint }, motion: (theme.motion as Motion) || preset?.motion || "glide",
    solid: theme.preset === "custom" ? false : !!preset?.solid, notes, name: preset?.name ?? "Custom colors" };
}

/** CSS variables for a resolved theme. */
export function themeVars(r: Resolved): Record<string, string> {
  const { menu, accent, tint } = r.colors;
  const onAccent = contrast(accent, "#ffffff") >= 3 ? "#ffffff" : mix(accent, "#000000", 0.82);
  const scale: Record<string, string> = {
    50: mix(accent, "#ffffff", 0.93), 100: mix(accent, "#ffffff", 0.85), 200: mix(accent, "#ffffff", 0.7), 300: mix(accent, "#ffffff", 0.48),
    400: mix(accent, "#ffffff", 0.22), 500: accent, 600: mix(accent, "#000000", 0.12), 700: mix(accent, "#000000", 0.3), 800: mix(accent, "#000000", 0.45),
  };
  const v: Record<string, string> = {
    "--side-bg": `radial-gradient(110% 45% at 0% 0%, ${rgba(mix(menu, "#ffffff", 0.35), 0.18)}, transparent 65%), linear-gradient(180deg, ${mix(menu, "#ffffff", 0.05)} 0%, ${menu} 55%, ${mix(menu, "#000000", 0.25)} 100%)`,
    "--side-text": mix("#ffffff", menu, 0.14),
    "--side-muted": mix("#ffffff", menu, 0.45),
    "--side-hover": "rgb(255 255 255 / 0.07)",
    "--side-card": "rgb(255 255 255 / 0.06)",
    "--side-active-bg": r.solid ? `linear-gradient(90deg, ${mix(accent, "#ffffff", 0.12)}, ${mix(accent, "#000000", 0.08)})` : "linear-gradient(90deg, rgb(255 255 255 / 0.15), rgb(255 255 255 / 0.05))",
    "--side-active-text": r.solid ? onAccent : "#ffffff",
    "--side-active-icon": r.solid ? onAccent : mix(accent, "#ffffff", 0.2),
    "--side-active-ring": r.solid ? `0 8px 20px -8px ${rgba(accent, 0.8)}` : "inset 0 0 0 1px rgb(255 255 255 / 0.1)",
    "--side-marker": r.solid ? "transparent" : mix(accent, "#ffffff", 0.2),
    "--side-glow": rgba(accent, 0.5),
    "--app-canvas": tint,
    "--brand-contrast": onAccent,
    "--shadow-glow": `0 8px 24px -8px ${rgba(accent, 0.55)}`,
    "--color-ink": menu,
    "--color-ink-2": mix(menu, "#ffffff", 0.06),
    "--color-ink-3": mix(menu, "#ffffff", 0.14),
  };
  for (const [k, c] of Object.entries(scale)) v[`--color-brand-${k}`] = c;
  const m = r.motion;
  v["--fx-sheen"] = m === "shimmer" ? "gym-sheen 1.1s ease 0.2s" : "none";
  v["--fx-sheen-bg"] = m === "shimmer" ? "linear-gradient(105deg, transparent 30%, rgb(255 255 255 / 0.5) 50%, transparent 70%)" : "none";
  v["--fx-active"] = m === "breathe" ? "gym-breathe 2.8s ease-in-out infinite" : "none";
  v["--fx-marker"] = m === "rise" ? "gym-grow 0.45s cubic-bezier(0.22, 1, 0.36, 1)" : "none";
  v["--fx-side"] = m === "aurora" ? "gym-drift 14s ease-in-out infinite alternate" : "none";
  return v;
}

/* ---------------- apply + subscribe ---------------- */
let current: Resolved = resolve(DEFAULT_THEME);
const listeners = new Set<() => void>();
let applied: string[] = [];

/** Apply a gym's theme to the whole page (pass null for the default look). */
export function applyTheme(t: GymTheme | null | undefined) {
  if (typeof document === "undefined") return;
  const root = document.documentElement;
  applied.forEach((k) => root.style.removeProperty(k));
  applied = [];
  const isDefault = !t || (t.preset === "ember" && !t.custom && (!t.motion || t.motion === "glide"));  // keep the built-in CSS
  current = resolve(t);
  if (!isDefault) {
    const vars = themeVars(current);
    Object.entries(vars).forEach(([k, v]) => root.style.setProperty(k, v));
    applied = Object.keys(vars);
  }
  root.dataset.motion = current.motion;
  listeners.forEach((l) => l());
}

export function useThemeMotion(): Motion {
  return useSyncExternalStore((l) => { listeners.add(l); return () => listeners.delete(l); }, () => current.motion, () => "glide");
}

/** framer-motion "initial" state for a page coming in, by motion style. */
export const PAGE_ENTER: Record<Motion, Record<string, number | string>> = {
  glide: { opacity: 0, x: 16 },
  shimmer: { opacity: 0 },
  breathe: { opacity: 0, scale: 0.985 },
  rise: { opacity: 0, y: 14 },
  aurora: { opacity: 0, filter: "blur(6px)" },
};
export const PAGE_SHOW = { opacity: 1, x: 0, y: 0, scale: 1, filter: "blur(0px)" };
