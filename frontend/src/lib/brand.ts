"use client";
/**
 * White-label (feature white_label): the gym's own brand replaces Gym-OS for its members and staff.
 * The backend decides what is shown (app/core/brand.py); this file holds the types and small browser helpers.
 */
import { useEffect, useState } from "react";
import { api } from "./api";
import { mix, type GymTheme } from "./theme";

/** Public face of a gym (GET /public/gym/{code}): safe to show before login. */
export type GymBrand = {
  gym_code: string; name: string; white_label: boolean; app_name: string; short_name: string | null;
  tagline: string | null; welcome: string | null; logo_url: string | null; cover_url: string | null;
  icon_url: string | null; icon192_url: string | null; accent: string | null; menu: string | null; custom_domain: string | null;
  primary_color?: string | null;
};
export type Banner = {
  id: number; kind: "offer" | "event" | "announcement"; title: string; body: string; image_url: string | null; asset_id: number | null;
  link_url: string | null; starts_on: string | null; ends_on: string | null; sort_order: number; is_active: boolean;
};
export type HoursRow = { label: string; time: string };
export type BrandContact = { phone?: string; whatsapp?: string; email?: string; address?: string; map_url?: string; instagram?: string; website?: string };
/** What the member home gets for a white-label gym (GET /me/gyms → brand). */
export type MemberBrand = GymBrand & { photos: string[]; hours: HoursRow[]; contact: BrandContact; banners: Banner[] };

export const BANNER_KIND: Record<Banner["kind"], string> = { offer: "Offer", event: "Event", announcement: "News" };

/** Load a gym's public brand by gym code (null while loading or when the code is unknown). */
export function useGymBrand(code: string | null | undefined) {
  const [brand, setBrand] = useState<GymBrand | null>(null);
  const [missing, setMissing] = useState(false);
  useEffect(() => {
    setBrand(null); setMissing(false);
    if (!code || code.length < 4) return;
    let live = true;
    api<GymBrand>(`/public/gym/${encodeURIComponent(code)}`, { org: false })
      .then((b) => { if (live) setBrand(b); })
      .catch(() => { if (live) setMissing(true); });
    return () => { live = false; };
  }, [code]);
  return { brand, missing };
}

/** Browser tab title and icon for a white-label gym; restores ours when the page is left. */
export function useBrandedDocument(brand: Pick<GymBrand, "white_label" | "app_name" | "icon192_url" | "logo_url"> | null | undefined, page?: string) {
  useEffect(() => {
    if (!brand?.white_label) return;
    const prevTitle = document.title;
    document.title = page ? `${page} · ${brand.app_name}` : brand.app_name;
    const icon = brand.icon192_url ?? brand.logo_url;
    const links = Array.from(document.querySelectorAll<HTMLLinkElement>("link[rel~='icon']"));
    const prev = links.map((l) => l.href);
    let added: HTMLLinkElement | null = null;
    if (icon) {
      if (links.length) links.forEach((l) => { l.href = icon; });
      else { added = document.createElement("link"); added.rel = "icon"; added.href = icon; document.head.appendChild(added); }
    }
    return () => {
      document.title = prevTitle;
      links.forEach((l, i) => { l.href = prev[i]; });
      added?.remove();
    };
  }, [brand?.white_label, brand?.app_name, brand?.icon192_url, brand?.logo_url, page]);
}

/** wa.me link for a phone number (adds India's 91 when a 10-digit number is given). */
export function waLink(phone: string, text?: string) {
  const digits = phone.replace(/\D/g, "");
  const full = digits.length === 10 ? `91${digits}` : digits;
  return `https://wa.me/${full}${text ? `?text=${encodeURIComponent(text)}` : ""}`;
}

export function greeting(d = new Date()) {
  const h = d.getHours();
  return h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
}

/** The gym's colours as a theme for pages shown before login (staff and member login). */
export function brandTheme(b: Pick<GymBrand, "white_label" | "accent" | "menu"> | null | undefined): GymTheme | null {
  if (!b?.white_label || !b.accent) return null;
  return { preset: "custom", motion: "glide", custom: { accent: b.accent, menu: b.menu ?? mix(b.accent, "#000000", 0.78), tint: mix(b.accent, "#ffffff", 0.95) } };
}
