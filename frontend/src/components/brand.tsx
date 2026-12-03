import { Dumbbell } from "lucide-react";
import Link from "next/link";
const cx = (...c: (string | false | undefined)[]) => c.filter(Boolean).join(" ");

/** Gym-OS logo mark + word. tone="light" for dark backgrounds. */
export function Logo({ href = "/", tone = "dark", className }: { href?: string; tone?: "dark" | "light"; className?: string }) {
  return (
    <Link href={href} className={cx("group inline-flex items-center gap-2.5 font-display text-lg font-bold", tone === "light" ? "text-white" : "text-slate-900", className)}>
      <span className="grid h-9 w-9 place-items-center rounded-xl bg-gradient-to-br from-brand-400 to-brand-600 text-white shadow-glow transition-transform duration-300 group-hover:-rotate-6 group-hover:scale-105">
        <Dumbbell className="h-5 w-5" />
      </span>
      Gym-OS
    </Link>
  );
}
