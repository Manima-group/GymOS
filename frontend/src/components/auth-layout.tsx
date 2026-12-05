"use client";
import { motion } from "framer-motion";
import { CheckCircle2 } from "lucide-react";
import type { ReactNode } from "react";
import { Logo } from "./brand";

const POINTS = [
  "Guided setup: ready in about 10 minutes",
  "QR check-in poster for your reception",
  "Payments, receipts and dues in one tap",
  "Automatic renewal reminders",
];

/** Two-panel layout for login and signup: brand story on the left, the form on the right. */
export function AuthLayout({ children, aside }: { children: ReactNode; aside?: ReactNode }) {
  return (
    <div className="grid min-h-screen lg:grid-cols-[1.05fr_1fr]">
      <div className="relative hidden overflow-hidden bg-ink p-12 text-white lg:flex lg:flex-col">
        <div className="pointer-events-none absolute -left-24 top-1/3 h-96 w-96 rounded-full bg-brand-500/25 blur-3xl" />
        <div className="pointer-events-none absolute -right-20 -top-20 h-80 w-80 rounded-full bg-fuchsia-500/10 blur-3xl" />
        <Logo tone="light" className="relative" />
        <div className="relative my-auto max-w-md">
          {aside ?? (
            <>
              <motion.h2 initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.6 }} className="text-4xl font-bold leading-tight">
                Run your whole gym from <span className="bg-gradient-to-r from-brand-300 to-brand-500 bg-clip-text text-transparent">one simple screen.</span>
              </motion.h2>
              <ul className="mt-8 space-y-4">
                {POINTS.map((p, i) => (
                  <motion.li key={p} initial={{ opacity: 0, x: -12 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: 0.2 + i * 0.08 }} className="flex items-center gap-3 text-slate-300">
                    <CheckCircle2 className="h-5 w-5 shrink-0 text-brand-400" />{p}
                  </motion.li>
                ))}
              </ul>
            </>
          )}
        </div>
        <div className="relative text-xs text-slate-500">Fresh air for your gym business • Powered by Manima AI Tech Solutions</div>
      </div>
      <div className="bg-grid flex flex-col items-center justify-center p-5 sm:p-10">
        <Logo className="mb-8 lg:hidden" />
        <motion.div initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.5, ease: [0.22, 1, 0.36, 1] }} className="w-full max-w-md">
          {children}
        </motion.div>
      </div>
    </div>
  );
}
