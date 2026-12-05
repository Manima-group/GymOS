"use client";
import { motion } from "framer-motion";
import type { ReactNode } from "react";
import { GymMark } from "./id-card";
import type { GymBrand } from "@/lib/brand";

/**
 * Login layout for a white-label gym: the gym's cover photo, a big logo and its name, and nothing from Gym-OS.
 * Desktop: photo panel on the left, form on the right. Phone: photo on top with the logo overlapping it.
 */
export function BrandedAuthLayout({ brand, eyebrow, children, footer }: { brand: GymBrand; eyebrow: string; children: ReactNode; footer?: ReactNode }) {
  const bg = brand.menu ?? "#0f172a";
  return (
    <div className="grid min-h-screen bg-[var(--app-canvas,#f8fafc)] lg:grid-cols-[1.1fr_1fr]">
      <div className="relative hidden overflow-hidden text-white lg:flex lg:flex-col" style={{ background: bg }}>
        {brand.cover_url && <img src={brand.cover_url} alt="" className="absolute inset-0 h-full w-full object-cover" />}
        <div className="absolute inset-0 bg-gradient-to-t from-black/80 via-black/35 to-black/10" />
        <div className="relative mt-auto p-12">
          <motion.div initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.55, ease: [0.22, 1, 0.36, 1] }}>
            <GymMark name={brand.app_name} logoUrl={brand.logo_url} color={brand.accent} className="h-28 w-28 rounded-[28px] text-5xl shadow-2xl" />
            <h1 className="mt-7 font-display text-5xl font-bold leading-[1.05] tracking-tight xl:text-6xl">{brand.app_name}</h1>
            {brand.tagline && <p className="mt-3 max-w-lg text-xl text-white/85">{brand.tagline}</p>}
          </motion.div>
        </div>
      </div>

      <div className="flex flex-col">
        <div className="relative h-56 overflow-hidden lg:hidden" style={{ background: bg }}>
          {brand.cover_url && <img src={brand.cover_url} alt="" className="absolute inset-0 h-full w-full object-cover" />}
          <div className="absolute inset-0 bg-gradient-to-t from-black/60 to-black/5" />
        </div>
        <div className="flex flex-1 flex-col items-center px-5 pb-10 sm:px-10 lg:justify-center lg:py-10">
          <motion.div initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.5, ease: [0.22, 1, 0.36, 1] }} className="w-full max-w-md">
            <div className="relative -mt-14 mb-6 text-center lg:hidden">
              <GymMark name={brand.app_name} logoUrl={brand.logo_url} color={brand.accent} className="mx-auto h-24 w-24 rounded-[26px] text-4xl shadow-lift ring-4 ring-white" />
              <h1 className="mt-4 font-display text-3xl font-bold tracking-tight text-slate-900">{brand.app_name}</h1>
              {brand.tagline && <p className="mt-1 text-[15px] text-slate-500">{brand.tagline}</p>}
            </div>
            <div className="rounded-[28px] bg-white p-7 shadow-lift ring-1 ring-slate-200/70 sm:p-9">
              <div className="text-xs font-semibold uppercase tracking-[0.14em] text-brand-600">{eyebrow}</div>
              <h2 className="mt-1 text-2xl font-bold text-slate-900">{brand.welcome ?? `Welcome to ${brand.app_name}`}</h2>
              <div className="mt-6">{children}</div>
            </div>
            {footer && <div className="mt-6">{footer}</div>}
          </motion.div>
        </div>
      </div>
    </div>
  );
}
