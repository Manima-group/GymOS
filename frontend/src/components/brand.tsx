import Link from "next/link";
const cx = (...c: (string | false | undefined)[]) => c.filter(Boolean).join(" ");

/** Gymozo's one-line promise. */
export const TAGLINE = "Fresh air for your gym business.";

/**
 * Gymozo mark ("Orbit G"): the G is a weight plate whose crossbar is a dumbbell, and a teal orbit circles it,
 * the ozone layer that quietly protects. Gymozo = Gym + Ozone. tone="light" for dark backgrounds.
 */
export function GymozoMark({ className = "h-9 w-9", tone = "dark" }: { className?: string; tone?: "dark" | "light" }) {
  return (
    <svg viewBox="0 0 100 100" className={className} aria-hidden="true" focusable="false">
      <path d="M81.05 57.74A32 32 0 1 1 75.22 30.3" fill="none" stroke={tone === "light" ? "#fff" : "#101828"} strokeWidth="13" strokeLinecap="round" />
      <path d="M50 50h32" stroke="#F2611D" strokeWidth="6" strokeLinecap="round" />
      <rect x="52" y="38" width="9" height="24" rx="4.5" fill="#F2611D" />
      <rect x="70" y="38" width="9" height="24" rx="4.5" fill="#F2611D" />
      <path d="M11.03 27.5A45 45 0 0 1 71.13 10.27" fill="none" stroke="#12B5A5" strokeWidth="3.5" strokeLinecap="round" />
      <circle cx="71.13" cy="10.27" r="5.5" fill="#12B5A5" />
    </svg>
  );
}

/** Gymozo wordmark: lowercase "gymozo" with both o's in brand orange. */
export function Wordmark({ tone = "dark" }: { tone?: "dark" | "light" }) {
  return (
    <span className={tone === "light" ? "lowercase tracking-tight text-white" : "lowercase tracking-tight text-slate-900"}>
      gym<span className="text-brand-500">o</span>z<span className="text-brand-500">o</span>
    </span>
  );
}

/** Gymozo logo mark + word. tone="light" for dark backgrounds. */
export function Logo({ href = "/", tone = "dark", className }: { href?: string; tone?: "dark" | "light"; className?: string }) {
  return (
    <Link href={href} aria-label="Gymozo" className={cx("group inline-flex items-center gap-2.5 font-display text-lg font-bold tracking-tight", className)}>
      <GymozoMark tone={tone} className="h-9 w-9 transition-transform duration-300 group-hover:-rotate-6 group-hover:scale-105" />
      <Wordmark tone={tone} />
    </Link>
  );
}
