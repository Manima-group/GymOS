/** Plain-language words for the Manima admin console. Keep every label understandable to a non-technical person. */

export type Tone = "green" | "blue" | "amber" | "red" | "slate" | "orange" | "violet";

export const STATUS: Record<string, { label: string; tone: Tone; short: string; long: string }> = {
  trial: {
    label: "Free trial", tone: "blue", short: "Trying Gymozo for free",
    long: "The gym is using Gymozo for free. When the trial ends without payment, the gym is paused automatically.",
  },
  active: {
    label: "Active", tone: "green", short: "Paid and running",
    long: "The gym has paid and everything works normally until the paid-until date.",
  },
  past_due: {
    label: "Payment overdue", tone: "amber", short: "Grace period, collect payment",
    long: "The paid period has ended. The gym can still work for a few grace days. Record a payment to keep them running.",
  },
  suspended: {
    label: "Paused", tone: "red", short: "Gym cannot use the app",
    long: "Staff are blocked from Gymozo until a payment is recorded. Their data is kept safe.",
  },
  cancelled: {
    label: "Cancelled", tone: "slate", short: "Left Gymozo",
    long: "The gym has stopped using Gymozo. Data is kept, and you can reactivate them any time.",
  },
};
export const STATUS_ORDER = ["trial", "active", "past_due", "suspended", "cancelled"] as const;
export const statusMeta = (s: string) => STATUS[s] ?? { label: s, tone: "slate" as Tone, short: "", long: "" };

export const LIMITS: Record<string, { label: string; unit: string; help: string }> = {
  max_members: { label: "Members", unit: "members", help: "How many gym members (customers) they can add." },
  max_branches: { label: "Branches", unit: "branches", help: "How many gym locations they can run under one account." },
  max_staff: { label: "Staff logins", unit: "staff", help: "How many people (owner, managers, front desk, trainers) can log in." },
  monthly_message_credits: {
    label: "Free message credits / month", unit: "credits",
    help: "SMS and WhatsApp credits added every month they pay. Email reminders are free.",
  },
};

export const CATEGORY: Record<string, { label: string; help: string }> = {
  core: { label: "Everyday essentials", help: "What every gym needs to run day to day." },
  engagement: { label: "Reminders & member app", help: "Keeping members coming back and paying on time." },
  payments: { label: "Payments", help: "Collecting money online." },
  growth: { label: "Growing the business", help: "Leads, staff, more branches and reports." },
  premium: { label: "Premium extras", help: "Advanced tools for bigger gyms." },
  integrations: { label: "Integrations", help: "Connections to outside services. Off by default; switch on per gym." },
  ai: { label: "AI", help: "Smart assistance features." },
};
export const categoryMeta = (c: string) => CATEGORY[c] ?? { label: c.charAt(0).toUpperCase() + c.slice(1), help: "" };

/** Fallback explanations, used when the server does not send a description. */
export const FEATURE_HELP: Record<string, string> = {
  members: "Add members, store their details, photos and contact numbers.",
  memberships: "Create membership plans (monthly, quarterly…) and track renewals.",
  attendance_qr: "Members check in by scanning a QR code at the gym entrance.",
  payments: "Record cash, UPI or card payments against a membership.",
  invoices: "Print or share GST-ready invoices and receipts.",
  reminders_email: "Automatic email reminders before a membership expires. Free.",
  reminders_sms: "Automatic SMS reminders. Uses message credits.",
  reminders_whatsapp: "Automatic WhatsApp reminders. Uses message credits.",
  membership_freeze: "Pause a member's membership (travel, injury) and extend the end date.",
  member_app: "Members get their own app to see their plan, check in and pay.",
  online_payments: "Members pay online with Razorpay or UPI links.",
  member_import: "Bring in existing members from an Excel or CSV file.",
  upi_qr: "Show a UPI QR so members can pay at the desk.",
  whatsapp_click_to_chat: "Open a ready-made WhatsApp message to a member in one tap. No credits used.",
  cash_summary: "End-of-day cash and UPI summary for the front desk.",
  crm: "Track walk-ins and enquiries until they join.",
  trainers: "Assign personal trainers and sell PT packages.",
  classes: "Schedule group classes like Zumba or yoga and take bookings.",
  staff_attendance: "Staff check in and out so the owner sees who came to work.",
  multi_branch_dashboard: "One dashboard that adds up all branches together.",
  reports_advanced: "Deeper reports on revenue, retention and attendance.",
  data_export: "Download members, payments and attendance as Excel/CSV.",
  workouts: "Give members workout and diet plans in the app.",
  expenses: "Record rent, salaries and other costs to see profit and loss.",
  pos: "Sell supplements and merchandise with stock tracking.",
  qr_rotating: "The check-in QR changes every few seconds so it cannot be shared by photo.",
  geofence: "Check-in only works when the phone is physically at the gym.",
  white_label: "The gym's own app: its logo, colours, cover photo, banners and login pages, an installable phone app with its icon, and no Gymozo branding for its members and staff. Set its own web address in the White-label tab.",
  ai: "AI helpers for insights and member engagement.",
};

export const CREDIT_PACKS = [
  { credits: 500, price: 299 },
  { credits: 2000, price: 999 },
  { credits: 5000, price: 2199 },
];

export const ROLE: Record<string, string> = {
  owner: "Owner", manager: "Branch manager", front_desk: "Front desk", trainer: "Trainer", accountant: "Accountant",
};

type AuditRow = { action: string; entity: string; entity_id: string; data: Record<string, unknown>; org_name?: string | null };
const onOff = (v: unknown) => (v ? "on" : "off");
const FIELD: Record<string, string> = {
  plan_code: "plan", status: "status", billing_cycle: "billing cycle", subscription_ends_at: "paid-until date",
  trial_ends_at: "trial end date", limit_overrides: "limits", name: "gym name",
};

/** Turn a raw audit row into a sentence a person can read. */
export function auditSentence(a: AuditRow, featureName: (k: string) => string = (k) => k): string {
  const d = a.data ?? {};
  switch (a.action) {
    case "tenant.create": return "Added the gym to Gymozo";
    case "tenant.update": {
      const ch = (d.changes ?? {}) as Record<string, string>;
      const parts = Object.entries(ch).map(([k, v]) =>
        k === "status" ? `status to "${statusMeta(String(v).replace("OrgStatus.", "")).label}"`
          : k === "limit_overrides" ? "custom limits"
          : `${FIELD[k] ?? k} to ${v}`);
      return parts.length ? `Changed ${parts.join(", ")}` : "Updated gym settings";
    }
    case "tenant.feature_override": return `Turned ${onOff(d.enabled)} "${featureName(a.entity_id)}" for this gym`;
    case "tenant.feature_reset": return `Reset "${featureName(a.entity_id)}" back to what the plan includes`;
    case "saas.payment": return `Recorded a subscription payment of ₹${Number(d.amount ?? 0).toLocaleString("en-IN")}`;
    case "saas.credits": return `Added ${Number(d.credits ?? 0).toLocaleString("en-IN")} message credits`;
    case "feature.global_toggle": return `Turned ${onOff(d.enabled)} "${featureName(a.entity_id)}" for every gym`;
    case "support.open": return `Opened the gym's app as Manima support${d.reason ? `: "${d.reason}"` : ""}`;
    case "support.access": return "Manima support viewed the gym's reports";
    case "org.go_live": return "Gym finished setup and started the gym";
    case "member.create": return "Gym added a new member";
    case "payment.create": return `Gym recorded a member payment${d.amount ? ` of ₹${Number(d.amount).toLocaleString("en-IN")}` : ""}`;
    case "subscription.cancel": return "Gym cancelled a member's membership";
    case "branch.create": return "Gym added a new branch";
    case "branch.rotate_secret": return "Gym reset a branch's check-in QR code";
    case "staff.create": return "Gym added a staff login";
    case "staff.update": return "Gym changed a staff login";
    default: return a.action.replaceAll(".", " ").replaceAll("_", " ");
  }
}

export function relDays(d?: string | null): { days: number; text: string } | null {
  if (!d) return null;
  const ms = new Date(d).setHours(0, 0, 0, 0) - new Date().setHours(0, 0, 0, 0);
  const days = Math.round(ms / 86_400_000);
  const text = days === 0 ? "today" : days === 1 ? "tomorrow" : days === -1 ? "yesterday"
    : days > 0 ? `in ${days} days` : `${-days} days ago`;
  return { days, text };
}

export function timeAgo(d?: string | null): string {
  if (!d) return "never";
  const s = (Date.now() - new Date(d).getTime()) / 1000;
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  if (s < 86400 * 30) return `${Math.floor(s / 86400)} d ago`;
  return new Date(d).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
}

/** Sort [category, items][] pairs in the order of CATEGORY (unknown categories go last). */
export function sortCategories<T>(groups: [string, T][]): [string, T][] {
  const order = Object.keys(CATEGORY);
  const rank = (c: string) => (order.indexOf(c) < 0 ? order.length : order.indexOf(c));
  return groups.sort((a, b) => rank(a[0]) - rank(b[0]));
}
