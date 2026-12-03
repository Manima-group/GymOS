"use client";
import { AnimatePresence, motion } from "framer-motion";
import { AlertCircle, CheckCircle2, Info, X } from "lucide-react";
import { useEffect, useState } from "react";

type Tone = "success" | "error" | "info";
type T = { id: number; tone: Tone; title: string; body?: string };

let push: ((t: Omit<T, "id">) => void) | null = null;
let seq = 0;

/** Show a small confirmation in the corner: toast.success("Member added"). */
export const toast = {
  success: (title: string, body?: string) => push?.({ tone: "success", title, body }),
  error: (title: string, body?: string) => push?.({ tone: "error", title, body }),
  info: (title: string, body?: string) => push?.({ tone: "info", title, body }),
};

const ICON = { success: CheckCircle2, error: AlertCircle, info: Info };
const TONE = { success: "text-emerald-500", error: "text-red-500", info: "text-brand-500" };

export function Toaster() {
  const [items, setItems] = useState<T[]>([]);
  useEffect(() => {
    push = (t) => {
      const id = ++seq;
      setItems((s) => [...s, { ...t, id }]);
      setTimeout(() => setItems((s) => s.filter((x) => x.id !== id)), 4200);
    };
    return () => { push = null; };
  }, []);
  return (
    <div aria-live="polite" className="pointer-events-none fixed inset-x-0 bottom-4 z-[60] flex flex-col items-center gap-2 px-4 sm:bottom-6 sm:right-6 sm:left-auto sm:items-end">
      <AnimatePresence>
        {items.map((t) => {
          const I = ICON[t.tone];
          return (
            <motion.div key={t.id} layout initial={{ opacity: 0, y: 16, scale: 0.96 }} animate={{ opacity: 1, y: 0, scale: 1 }}
              exit={{ opacity: 0, y: 8, scale: 0.96 }} transition={{ type: "spring", stiffness: 420, damping: 30 }}
              className="pointer-events-auto flex w-full max-w-sm items-start gap-3 rounded-2xl bg-ink px-4 py-3 text-white shadow-lift ring-1 ring-white/10">
              <I className={`mt-0.5 h-5 w-5 shrink-0 ${TONE[t.tone]}`} />
              <div className="min-w-0 flex-1">
                <div className="text-sm font-semibold">{t.title}</div>
                {t.body && <div className="mt-0.5 text-xs text-slate-300">{t.body}</div>}
              </div>
              <button aria-label="Dismiss" onClick={() => setItems((s) => s.filter((x) => x.id !== t.id))} className="text-slate-400 hover:text-white">
                <X className="h-4 w-4" />
              </button>
            </motion.div>
          );
        })}
      </AnimatePresence>
    </div>
  );
}
