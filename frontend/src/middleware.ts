import { NextResponse, type NextRequest } from "next/server";

/**
 * White-label custom domains (e.g. app.powerfitgym.in): when the app is opened on an address that isn't ours, ask the
 * API which gym owns it and show that gym's own pages: "/" is its member app (/m/CODE) and "/login" its staff login
 * (/g/CODE). Off unless APP_HOSTS lists our own addresses (comma-separated, e.g. "gymos.manima.co.in,localhost").
 */
const OWN = (process.env.APP_HOSTS ?? "").split(",").map((h) => h.trim().toLowerCase()).filter(Boolean);
const API = process.env.INTERNAL_API_URL ?? process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/api/v1";
const cache = new Map<string, { code: string | null; at: number }>();
const TTL = 5 * 60 * 1000;

async function gymFor(host: string): Promise<string | null> {
  const hit = cache.get(host);
  if (hit && Date.now() - hit.at < TTL) return hit.code;
  let code: string | null = null;
  try {
    const r = await fetch(`${API}/public/domain/${encodeURIComponent(host)}`, { cache: "no-store" });
    if (r.ok) code = ((await r.json()) as { gym_code?: string }).gym_code ?? null;
  } catch {
    return null;  // API unreachable: don't cache, try again next time
  }
  if (cache.size > 1000) cache.clear();
  cache.set(host, { code, at: Date.now() });
  return code;
}

export async function middleware(req: NextRequest) {
  if (!OWN.length) return NextResponse.next();
  const host = (req.headers.get("host") ?? "").split(":")[0].toLowerCase();
  if (!host || OWN.includes(host)) return NextResponse.next();
  const path = req.nextUrl.pathname;
  const target = path === "/" ? "m" : path === "/login" ? "g" : path === "/manifest.webmanifest" ? "manifest" : null;
  if (!target) return NextResponse.next();
  const code = await gymFor(host);
  if (!code) return NextResponse.next();
  const url = req.nextUrl.clone();
  url.pathname = target === "manifest" ? `/m/${code}/manifest.webmanifest` : `/${target}/${code}`;
  return NextResponse.rewrite(url);
}

export const config = { matcher: ["/", "/login", "/manifest.webmanifest"] };
