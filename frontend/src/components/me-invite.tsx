"use client";
import { Copy, Gift, HeartHandshake, MessageCircle, TicketPercent } from "lucide-react";
import { toast } from "./toast";
import { fmtDate } from "@/lib/api";

export type InviteInfo = {
  member_id: number; gym: string;
  invite: { url: string; reward_days: number; friend_offer: string; invited: number; joined: number; days_earned: number; share_text: string } | null;
  offers: { code: string; label: string; description: string; valid_to: string | null }[];
};

/** Invite a friend (feature referrals): share link, what both get, progress. */
export function InviteCard({ i }: { i: InviteInfo }) {
  const inv = i.invite;
  if (!inv) return null;
  const share = () => {
    if (typeof navigator.share === "function") {
      navigator.share({ title: i.gym, text: inv.share_text }).catch(() => undefined);
    } else {
      navigator.clipboard.writeText(inv.share_text).then(() => toast.success("Copied. Paste it to a friend."));
    }
  };
  return (
    <div className="relative overflow-hidden rounded-[28px] bg-gradient-to-br from-brand-500 to-brand-700 p-5 text-white shadow-glow">
      <div aria-hidden className="pointer-events-none absolute -right-10 -top-10 h-40 w-40 rounded-full bg-white/15 blur-2xl" />
      <div className="relative">
        <div className="flex items-center gap-2 text-sm font-semibold text-white/90"><HeartHandshake className="h-4 w-4" />Invite a friend</div>
        <div className="mt-2 font-display text-2xl font-bold leading-tight">
          {inv.reward_days ? <>Get {inv.reward_days} free days for every friend who joins</> : <>Bring a friend to {i.gym}</>}
        </div>
        {inv.friend_offer && <div className="mt-1 text-sm text-white/85">Your friend gets: <b className="text-white">{inv.friend_offer}</b></div>}
        <div className="mt-4 grid grid-cols-3 gap-2 text-center">
          {[["Invited", inv.invited], ["Joined", inv.joined], ["Days earned", inv.days_earned]].map(([k, v]) => (
            <div key={k as string} className="rounded-2xl bg-white/15 py-2"><div className="font-display text-xl font-bold">{v}</div><div className="text-[11px] text-white/80">{k}</div></div>
          ))}
        </div>
        <div className="mt-4 flex gap-2">
          <a href={`https://wa.me/?text=${encodeURIComponent(inv.share_text)}`} target="_blank" rel="noreferrer"
            className="inline-flex h-11 flex-1 items-center justify-center gap-2 rounded-xl bg-white text-sm font-bold text-brand-700 transition active:scale-[0.97]">
            <MessageCircle className="h-4 w-4" />Share on WhatsApp</a>
          <button type="button" onClick={share} aria-label="Share or copy invite link"
            className="grid h-11 w-11 place-items-center rounded-xl bg-white/15 transition hover:bg-white/25 active:scale-[0.97]"><Copy className="h-4 w-4" /></button>
        </div>
      </div>
    </div>
  );
}

export function OffersCard({ i }: { i: InviteInfo }) {
  if (!i.offers.length) return null;
  const copy = (code: string) => navigator.clipboard.writeText(code).then(() => toast.success(`${code} copied`, "Show it at the desk when you renew."));
  return (
    <div className="rounded-3xl bg-white p-5 shadow-soft ring-1 ring-slate-200/70">
      <div className="mb-3 flex items-center gap-2 text-sm font-bold text-slate-900"><Gift className="h-4 w-4 text-brand-600" />Offers for you</div>
      <ul className="space-y-2.5">
        {i.offers.map((o) => (
          <li key={o.code}>
            <button type="button" onClick={() => copy(o.code)} className="flex w-full items-center gap-3 rounded-2xl border-2 border-dashed border-brand-200 bg-brand-50/50 p-3 text-left transition hover:border-brand-400">
              <span className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-brand-600 text-white"><TicketPercent className="h-5 w-5" /></span>
              <div className="min-w-0 flex-1">
                <div className="font-bold text-slate-900">{o.label}</div>
                <div className="truncate text-xs text-slate-500">{o.description || "On your next membership"}{o.valid_to ? ` · till ${fmtDate(o.valid_to)}` : ""}</div>
              </div>
              <span className="font-mono text-sm font-bold tracking-wider text-brand-700">{o.code}</span>
            </button>
          </li>
        ))}
      </ul>
      <p className="mt-2 text-xs text-slate-400">Tap to copy, then show the code at the desk.</p>
    </div>
  );
}
