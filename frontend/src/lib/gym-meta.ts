/**
 * Server-side helpers for a gym's own pages (/g/CODE staff, /m/CODE members): page title, home-screen icon and the
 * web app manifest, so a white-label gym installs on a phone with its own name and logo.
 * Runs on the Next server: INTERNAL_API_URL (e.g. http://api:8000/api/v1 inside Docker) is used when set.
 */
import type { Metadata } from "next";

const API = process.env.INTERNAL_API_URL ?? process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/api/v1";

export type PublicGym = {
  gym_code: string; name: string; white_label: boolean; app_name: string; short_name: string | null; tagline: string | null;
  logo_url: string | null; icon_url: string | null; icon192_url: string | null; accent: string | null; menu: string | null;
};

export async function fetchGym(code: string): Promise<PublicGym | null> {
  const clean = code.replace(/[^A-Za-z0-9]/g, "").toUpperCase().slice(0, 12);
  if (clean.length < 4) return null;
  try {
    const r = await fetch(`${API}/public/gym/${clean}`, { next: { revalidate: 300 } });
    return r.ok ? ((await r.json()) as PublicGym) : null;
  } catch {
    return null;
  }
}

export async function gymMetadata(code: string, kind: "staff" | "member"): Promise<Metadata> {
  const g = await fetchGym(code);
  if (!g?.white_label) return {};
  const base = kind === "staff" ? "g" : "m";
  return {
    title: kind === "staff" ? `Staff login · ${g.app_name}` : g.app_name,
    description: g.tagline ?? `${g.app_name}: your membership, check-in and payments.`,
    manifest: `/${base}/${g.gym_code}/manifest.webmanifest`,
    applicationName: g.app_name,
    appleWebApp: { capable: true, title: g.short_name ?? g.app_name, statusBarStyle: "default" },
    icons: g.icon192_url ? { icon: [{ url: g.icon192_url, sizes: "192x192" }], apple: [{ url: g.icon_url ?? g.icon192_url }] } : undefined,
  };
}

/** Web app manifest for a gym: its name, icon and colours; opens its own login/home page. */
export async function gymManifest(code: string, kind: "staff" | "member"): Promise<Response> {
  const g = await fetchGym(code);
  if (!g) return new Response("Not found", { status: 404 });
  const wl = g.white_label;
  const start = `/${kind === "staff" ? "g" : "m"}/${g.gym_code}`;
  const name = wl ? (kind === "staff" ? `${g.app_name} Staff` : g.app_name) : `${g.name} · Gymozo`;
  const icons = wl && g.icon_url && g.icon192_url
    ? [{ src: g.icon192_url, sizes: "192x192", type: "image/png", purpose: "any" }, { src: g.icon_url, sizes: "512x512", type: "image/png", purpose: "any" },
      { src: g.icon_url, sizes: "512x512", type: "image/png", purpose: "maskable" }]
    : [{ src: "/icon-192.png", sizes: "192x192", type: "image/png", purpose: "any" }, { src: "/icon-512.png", sizes: "512x512", type: "image/png", purpose: "any" },
      { src: "/icon-512.png", sizes: "512x512", type: "image/png", purpose: "maskable" }];
  const manifest = {
    id: start, name, short_name: wl ? (g.short_name ?? g.app_name).slice(0, 14) : "Gymozo",
    description: wl ? (g.tagline ?? `${g.app_name} app`) : "Check in, track your membership and payments.",
    // scope "/" so check-in (/c/...) and the staff app (/app) stay inside the installed app
    start_url: start, scope: "/", display: "standalone",
    background_color: "#ffffff", theme_color: wl ? (g.menu ?? g.accent ?? "#0f172a") : "#0f172a", icons,
  };
  return new Response(JSON.stringify(manifest), {
    headers: { "Content-Type": "application/manifest+json", "Cache-Control": "public, max-age=300" },
  });
}
