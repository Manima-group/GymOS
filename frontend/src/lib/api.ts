export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/api/v1";

const KEY = { token: "gymos.token", refresh: "gymos.refresh", org: "gymos.org" };

function store(): Storage | null {
  try {
    return typeof window === "undefined" ? null : window.localStorage;
  } catch {
    return null;
  }
}

/** A stored value, ignoring junk such as the text "undefined" left by an old build. */
function read(key: string): string | null {
  const v = store()?.getItem(key) ?? null;
  return v && v !== "undefined" && v !== "null" ? v : null;
}

export const auth = {
  get token() { return read(KEY.token); },
  get orgId() { return read(KEY.org); },
  set(tokens: { access_token?: string; refresh_token?: string }) {
    // never store a response that has no tokens (e.g. a two-step login challenge): it would be sent as
    // "Bearer undefined" and every request would fail with "Invalid or expired token"
    if (!tokens?.access_token || !tokens.refresh_token) {
      throw new Error("Login didn't finish. Reload the page and try again.");
    }
    store()?.setItem(KEY.token, tokens.access_token);
    store()?.setItem(KEY.refresh, tokens.refresh_token);
  },
  setOrg(id: number | string) { store()?.setItem(KEY.org, String(id)); },
  clear() { Object.values(KEY).forEach((k) => store()?.removeItem(k)); },
  /** Last gym code used on this device, so staff don't retype it. Kept on log out (it isn't a secret). */
  get gymCode() { return store()?.getItem("gymos.gym") ?? ""; },
  setGymCode(code: string) { if (code) store()?.setItem("gymos.gym", code); else store()?.removeItem("gymos.gym"); },
};

/** Gym codes are letters and digits only, upper case: "power-fit" -> "POWERFIT". */
export const normalizeGymCode = (s: string) => s.replace(/[^A-Za-z0-9]/g, "").toUpperCase().slice(0, 12);

export class ApiError extends Error {
  constructor(public status: number, public detail: unknown) {
    super(ApiError.message(detail));
  }
  get code(): string | undefined {
    return typeof this.detail === "object" && this.detail ? (this.detail as { code?: string }).code : undefined;
  }
  static message(detail: unknown): string {
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail)) return detail.map((d) => `${d.loc?.slice(-1)[0]}: ${d.msg}`).join(", ");
    if (detail && typeof detail === "object" && "message" in detail) return String((detail as { message: string }).message);
    return "Something went wrong";
  }
}

async function refreshToken(): Promise<boolean> {
  const rt = read(KEY.refresh);
  if (!rt) return false;
  const r = await fetch(`${API_URL}/auth/refresh`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ refresh_token: rt }),
  });
  if (!r.ok) return false;
  try { auth.set(await r.json()); } catch { return false; }
  return true;
}

/** Fired when the saved login stops working (expired, signed out elsewhere, or cleared in another tab). */
export const SESSION_ENDED = "gymos:session-ended";

function sessionEnded() {
  auth.clear();
  if (typeof window !== "undefined") window.dispatchEvent(new Event(SESSION_ENDED));
}

type Opts = { method?: string; body?: unknown; org?: boolean; raw?: boolean; params?: Record<string, unknown> };

export async function api<T = any>(path: string, opts: Opts = {}, retried = false): Promise<T> {
  const headers: Record<string, string> = {};
  if (opts.body !== undefined) headers["Content-Type"] = "application/json";
  if (auth.token) headers.Authorization = `Bearer ${auth.token}`;
  if (opts.org !== false && auth.orgId) headers["X-Org-Id"] = auth.orgId;
  const qs = opts.params
    ? "?" + new URLSearchParams(Object.entries(opts.params).filter(([, v]) => v !== undefined && v !== "" && v !== null)
        .map(([k, v]) => [k, String(v)])).toString()
    : "";
  const r = await fetch(`${API_URL}${path}${qs}`, {
    method: opts.method ?? (opts.body !== undefined ? "POST" : "GET"),
    headers, body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
  });
  if (r.status === 401 && !retried && (await refreshToken())) return api<T>(path, opts, true);
  // Sign-in steps (wrong password, wrong OTP or code) also answer 401: those are not a lost session.
  if (r.status === 401 && headers.Authorization && (!path.startsWith("/auth/") || path === "/auth/me")) sessionEnded();
  if (!r.ok) {
    let detail: unknown = r.statusText;
    try { detail = (await r.json()).detail; } catch { /* non-json */ }
    throw new ApiError(r.status, detail);
  }
  if (opts.raw) return (await r.blob()) as T;
  return r.status === 204 ? (undefined as T) : r.json();
}

export const inr = (n: number | string | null | undefined) =>
  "₹" + Number(n ?? 0).toLocaleString("en-IN", { maximumFractionDigits: 2 });

export const fmtDate = (d?: string | null) =>
  d ? new Date(d).toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" }) : "—";

export const fmtTime = (d?: string | null) =>
  d ? new Date(d).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" }) : "—";

/** Open an authenticated HTML/PNG endpoint (receipt, QR poster) in a new tab. */
export async function openAuthed(path: string, download?: string) {
  const blob = await api<Blob>(path, { raw: true });
  const url = URL.createObjectURL(blob);
  if (download) {
    const a = document.createElement("a");
    a.href = url; a.download = download; a.click();
  } else {
    window.open(url, "_blank", "noopener");
  }
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}

/** Upload a file (multipart) to an authenticated endpoint, e.g. Excel member import. */
export async function upload<T = any>(path: string, file: File, params?: Record<string, unknown>): Promise<T> {
  const fd = new FormData();
  fd.append("file", file);
  const headers: Record<string, string> = {};
  if (auth.token) headers.Authorization = `Bearer ${auth.token}`;
  if (auth.orgId) headers["X-Org-Id"] = auth.orgId;
  const qs = params ? "?" + new URLSearchParams(Object.entries(params).map(([k, v]) => [k, String(v)])).toString() : "";
  const r = await fetch(`${API_URL}${path}${qs}`, { method: "POST", headers, body: fd });
  if (!r.ok) {
    let detail: unknown = r.statusText;
    try { detail = (await r.json()).detail; } catch { /* non-json */ }
    throw new ApiError(r.status, detail);
  }
  return r.json();
}

/** Optional features Manima can switch on per gym. Shown in Settings so owners know what exists. */
export const EXTRA_FEATURES: { key: string; name: string; what: string }[] = [
  { key: "online_payments", name: "Online payments", what: "Send members a payment link (UPI, cards, net banking) through your own Razorpay account." },
  { key: "member_import", name: "Import members from Excel", what: "Bring your existing members in from an Excel or CSV file, with their current plan." },
  { key: "upi_qr", name: "UPI QR for dues", what: "Receipts and the desk show a scan-to-pay QR for the exact amount due." },
  { key: "whatsapp_click_to_chat", name: "WhatsApp reminder lists", what: "Daily lists of who to remind, with one tap to open WhatsApp with the message ready." },
  { key: "cash_summary", name: "Daily cash summary", what: "End-of-day money collected by each staff member and payment method." },
  { key: "expenses", name: "Expenses & profit", what: "Record rent, salaries and bills, and see monthly profit." },
  { key: "reports_advanced", name: "Advanced reports", what: "Revenue trends, renewal rate, sales by plan and attendance reports." },
  { key: "trainers", name: "Personal training", what: "Sell PT packages, assign a trainer and tick off each session. Trainers get their own client list." },
  { key: "classes", name: "Group classes", what: "Weekly class schedule (Zumba, Yoga, HIIT). Members book a seat from their phone, with a waitlist." },
  { key: "workouts", name: "Workout & diet plans", what: "Ready-made and custom plans you give to members, plus body measurements and progress." },
  { key: "pos", name: "Shop", what: "Sell supplements, drinks and merchandise at the desk, with stock counts and daily sales." },
  { key: "custom_themes", name: "Premium themes", what: "Five premium looks with their own animations, or your brand colors. Plus and Premium plans." },
  { key: "membership_tools", name: "Membership tools", what: "Change a member's plan with what they paid counted, transfer a membership, gift extra days, admission fee and add-ons like a locker." },
  { key: "visit_plans", name: "Visit-based plans", what: "Sell plans by visits, e.g. 20 visits in 60 days. Each QR check-in uses one visit." },
  { key: "dues_tracking", name: "Dues & due dates", what: "Part payments with a due date, an overdue list, automatic reminders, and a check-in rule for overdue members." },
  { key: "owner_insights", name: "Owner insights", what: "A daily list of who to contact, members going quiet, the money coming in over the next weeks, and a Monday report on WhatsApp or email." },
  { key: "member_engage", name: "Member motivation", what: "Weekly workout streaks, milestone badges, how busy the gym is right now, personal reminders, today's workout and a Renew button in the member app." },
  { key: "white_label", name: "Your gym's own app", what: "Your logo, colours and cover photo on your own login pages, offer banners and your photos, hours and WhatsApp button on the member home, an app icon with your name on members' phones, and no Gym-OS branding." },
  { key: "data_export", name: "Excel export", what: "Download members and payments as Excel files." },
];
