"use client";
import { AnimatePresence, motion } from "framer-motion";
import {
  Check, Clock, Copy, ExternalLink, Globe, ImagePlus, Link2, Megaphone, Palette, Pencil, Phone, Plus, Smartphone, Sparkles, Trash2, Upload, X,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { PageHeader } from "@/components/shell";
import { GymMark } from "@/components/id-card";
import { toast } from "@/components/toast";
import { Badge, Button, Card, ErrorBox, Field, Input, Modal, Select, Spinner, Textarea, Toggle, cx, useLoad, useSubmit } from "@/components/ui";
import { ApiError, api, fmtDate, upload } from "@/lib/api";
import { BANNER_KIND, greeting, type Banner, type BrandContact, type GymBrand, type HoursRow } from "@/lib/brand";
import { useSession } from "@/lib/session";

type View = {
  available: boolean; profile: GymBrand; app_name: string; short_name: string; tagline: string; welcome: string; accent: string; menu: string;
  hours: HoursRow[]; contact: Required<BrandContact>; photos: { id: number; url: string }[]; banners: Banner[];
  custom_domain: string | null; public_base_url: string;
};
type Draft = Pick<View, "app_name" | "short_name" | "tagline" | "welcome" | "accent" | "menu" | "hours" | "contact">;

const SWATCHES = ["#e11d48", "#f97316", "#d4a537", "#16a34a", "#0d9488", "#2563eb", "#7c3aed", "#111827"];
const MENUS = ["#0f172a", "#111827", "#1e1b4b", "#14213d", "#0b3b2e", "#2a1340", "#3f1d1d"];

export default function BrandingPage() {
  const { has, org, reload } = useSession();
  const v = useLoad<View>(() => api("/branding"));
  const [d, setD] = useState<Draft | null>(null);
  const { busy, error, run } = useSubmit();
  useEffect(() => {
    if (v.data) setD({ app_name: v.data.app_name, short_name: v.data.short_name, tagline: v.data.tagline, welcome: v.data.welcome,
      accent: v.data.accent, menu: v.data.menu, hours: v.data.hours, contact: v.data.contact });
  }, [v.data]);

  if (!has("white_label")) return (
    <>
      <PageHeader title="Your gym's own app" subtitle="Members and staff see your brand, not ours." />
      <div className="rounded-3xl bg-gradient-to-br from-brand-50 to-white p-10 text-center ring-1 ring-brand-100">
        <span className="mx-auto grid h-14 w-14 place-items-center rounded-2xl bg-white text-brand-600 shadow-soft"><Sparkles className="h-7 w-7" /></span>
        <h2 className="mt-4 text-lg font-bold text-slate-900">Make the app your own</h2>
        <p className="mx-auto mt-1 max-w-lg text-sm text-slate-600">Your logo and colours on your own login pages, offer banners on the member home, an app icon with your gym&apos;s name on members&apos; phones, and no Gym-OS branding anywhere. Ask Manima at business@manima.co.in to switch it on.</p>
      </div>
    </>
  );
  if (!v.data || !d) return v.error ? <ErrorBox error={v.error} /> : <Spinner />;
  const x = v.data;
  const set = (p: Partial<Draft>) => setD({ ...d, ...p });
  const owner = org?.role === "owner";
  const dirty = JSON.stringify(d) !== JSON.stringify({ app_name: x.app_name, short_name: x.short_name, tagline: x.tagline, welcome: x.welcome, accent: x.accent, menu: x.menu, hours: x.hours, contact: x.contact });
  const save = () => run(async () => {
    await api("/branding", { method: "PUT", body: d });
    toast.success("Saved", "Members and staff see the change the next time they open the app.");
    v.reload(); reload();
  });
  const after = () => { v.reload(); reload(); };
  const preview: GymBrand = { ...x.profile, app_name: d.app_name || x.profile.name, tagline: d.tagline || null, welcome: d.welcome || null,
    accent: d.accent || x.profile.accent, menu: d.menu || null };

  return (
    <>
      <PageHeader eyebrow="Your gym" title="Your gym's own app" subtitle="Your name, logo and colours on every screen your members and staff see. No Gym-OS branding."
        action={owner && <Button onClick={save} loading={busy} disabled={!dirty}>{dirty ? "Save changes" : <><Check className="h-4 w-4" />Saved</>}</Button>} />
      {!owner && <p className="mb-6 rounded-2xl bg-amber-50 p-3.5 text-sm text-amber-900 ring-1 ring-amber-200">Only the gym owner can change these.</p>}
      <ErrorBox error={error} />

      <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_340px]">
        <fieldset disabled={!owner} className="min-w-0 space-y-6">
          <Card title="Logo and cover photo" subtitle="The logo goes on login pages, the staff menu, receipts, QR posters and the phone app icon. The cover photo fills the login pages.">
            <div className="grid gap-4 sm:grid-cols-[180px_minmax(0,1fr)]">
              <ImageSlot label="Logo" hint="Square PNG with a clear background works best" url={x.profile.logo_url} kind="logo" square onDone={after} />
              <ImageSlot label="Cover photo" hint="A wide photo of your gym, at least 1600 px across" url={x.profile.cover_url} kind="cover" onDone={after} />
            </div>
          </Card>

          <Card title="Name and welcome" subtitle="How your app introduces itself.">
            <div className="grid gap-5 sm:grid-cols-2">
              <Field label="App name" hint={`Leave empty to use "${x.profile.name}"`}><Input value={d.app_name} maxLength={40} onChange={(e) => set({ app_name: e.target.value })} placeholder={x.profile.name} /></Field>
              <Field label="Name under the phone icon" hint="Up to 14 letters" optional><Input value={d.short_name} maxLength={14} onChange={(e) => set({ short_name: e.target.value })} placeholder={(d.app_name || x.profile.name).slice(0, 14)} /></Field>
              <Field label="Tagline" optional><Input value={d.tagline} maxLength={80} onChange={(e) => set({ tagline: e.target.value })} placeholder="Train hard. Live strong." /></Field>
              <Field label="Welcome line on login pages" optional><Input value={d.welcome} maxLength={160} onChange={(e) => set({ welcome: e.target.value })} placeholder={`Welcome to ${d.app_name || x.profile.name}`} /></Field>
            </div>
          </Card>

          <Card title="Brand colours" subtitle="Buttons, highlights and the staff menu use these. We adjust them slightly if text would be hard to read.">
            <div className="grid gap-6 sm:grid-cols-2">
              <ColorPick label="Main colour" value={d.accent} onChange={(c) => set({ accent: c })} swatches={SWATCHES} />
              <ColorPick label="Menu colour" value={d.menu} onChange={(c) => set({ menu: c })} swatches={MENUS} hint="A dark colour; we pick one from your main colour if empty" />
            </div>
          </Card>

          <Banners banners={x.banners} onChange={after} />
          <Photos photos={x.photos} onChange={after} />

          <Card title="Opening hours" subtitle="Shown on the member home." action={d.hours.length < 7 && <Button size="sm" variant="secondary" type="button" onClick={() => set({ hours: [...d.hours, { label: "", time: "" }] })}><Plus className="h-4 w-4" />Add row</Button>}>
            {d.hours.length === 0 ? <p className="text-sm text-slate-500">No hours yet. Add a row like &quot;Mon to Sat&quot; and &quot;5:30 AM to 10:00 PM&quot;.</p> : (
              <div className="space-y-2.5">{d.hours.map((h, i) => (
                <div key={i} className="flex items-center gap-2">
                  <Input aria-label="Days" value={h.label} maxLength={40} placeholder="Mon to Sat" onChange={(e) => set({ hours: d.hours.map((r, k) => k === i ? { ...r, label: e.target.value } : r) })} className="flex-1" />
                  <Input aria-label="Time" value={h.time} maxLength={40} placeholder="5:30 AM to 10:00 PM" onChange={(e) => set({ hours: d.hours.map((r, k) => k === i ? { ...r, time: e.target.value } : r) })} className="flex-1" />
                  <button type="button" aria-label="Remove row" onClick={() => set({ hours: d.hours.filter((_, k) => k !== i) })} className="rounded-lg p-2 text-slate-400 hover:bg-slate-100 hover:text-red-600"><X className="h-4 w-4" /></button>
                </div>
              ))}</div>
            )}
          </Card>

          <Card title="Contact" subtitle="Members get one-tap buttons for these on their home screen.">
            <div className="grid gap-5 sm:grid-cols-2">
              <Field label="WhatsApp number" optional><Input inputMode="tel" value={d.contact.whatsapp} onChange={(e) => set({ contact: { ...d.contact, whatsapp: e.target.value } })} placeholder="98xxxxxxxx" /></Field>
              <Field label="Phone to call" optional><Input inputMode="tel" value={d.contact.phone} onChange={(e) => set({ contact: { ...d.contact, phone: e.target.value } })} placeholder="98xxxxxxxx" /></Field>
              <Field label="Instagram" optional><Input value={d.contact.instagram} onChange={(e) => set({ contact: { ...d.contact, instagram: e.target.value } })} placeholder="powerfit.hyd" /></Field>
              <Field label="Website" optional><Input value={d.contact.website} onChange={(e) => set({ contact: { ...d.contact, website: e.target.value } })} placeholder="https://powerfitgym.in" /></Field>
              <Field label="Google Maps link" optional><Input value={d.contact.map_url} onChange={(e) => set({ contact: { ...d.contact, map_url: e.target.value } })} placeholder="https://maps.app.goo.gl/..." /></Field>
              <Field label="Email" optional><Input type="email" value={d.contact.email} onChange={(e) => set({ contact: { ...d.contact, email: e.target.value } })} /></Field>
            </div>
            <div className="mt-5"><Field label="Address" optional><Textarea rows={2} maxLength={240} value={d.contact.address} onChange={(e) => set({ contact: { ...d.contact, address: e.target.value } })} /></Field></div>
          </Card>
          {owner && dirty && (
            <div className="sticky bottom-4 z-10 flex items-center justify-between gap-3 rounded-2xl bg-ink p-3 pl-5 text-white shadow-lift">
              <span className="text-sm">You have unsaved changes.</span>
              <Button onClick={save} loading={busy}>Save changes</Button>
            </div>
          )}
        </fieldset>

        <div className="space-y-6 xl:sticky xl:top-6 xl:self-start">
          <PhonePreview b={preview} banner={x.banners.find((b) => b.is_active) ?? null} />
          <ShareLinks code={x.profile.gym_code} domain={x.custom_domain} base={typeof window === "undefined" ? x.public_base_url : window.location.origin} />
        </div>
      </div>
    </>
  );
}

function ColorPick({ label, value, onChange, swatches, hint }: { label: string; value: string; onChange: (c: string) => void; swatches: string[]; hint?: string }) {
  return (
    <Field label={label} hint={hint}>
      <div className="flex flex-wrap items-center gap-2">
        {swatches.map((c) => (
          <button key={c} type="button" aria-label={`Use ${c}`} onClick={() => onChange(c)} style={{ background: c }}
            className={cx("h-8 w-8 rounded-full ring-2 ring-offset-2 transition", value === c ? "ring-slate-900" : "ring-transparent hover:ring-slate-300")} />
        ))}
        <label className="relative grid h-8 w-8 cursor-pointer place-items-center rounded-full bg-white ring-1 ring-slate-300" title="Pick any colour">
          <Palette className="h-4 w-4 text-slate-500" />
          <input type="color" value={value || "#000000"} onChange={(e) => onChange(e.target.value)} className="absolute inset-0 cursor-pointer opacity-0" aria-label={`${label}: pick any colour`} />
        </label>
        <Input value={value} onChange={(e) => onChange(e.target.value.trim())} placeholder="#e11d48" maxLength={7} className="w-28 font-mono text-sm" aria-label={`${label} code`} />
        {value && <button type="button" className="text-xs font-semibold text-slate-500 hover:text-slate-800" onClick={() => onChange("")}>Clear</button>}
      </div>
    </Field>
  );
}

function useUpload(kind: string, onDone: (r: { asset_id: number; url: string }) => void) {
  const ref = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const input = (
    <input ref={ref} type="file" accept="image/png,image/jpeg,image/webp" className="hidden" onChange={async (e) => {
      const f = e.target.files?.[0];
      e.target.value = "";
      if (!f) return;
      if (f.size > 5 * 1024 * 1024) { toast.error("That image is too big", "Images can be up to 5 MB."); return; }
      setBusy(true);
      try { onDone(await upload(`/branding/upload`, f, { kind })); }
      catch (err) { toast.error("Couldn't upload", err instanceof ApiError ? err.message : "Try another image."); }
      finally { setBusy(false); }
    }} />
  );
  return { input, busy, pick: () => ref.current?.click() };
}

function ImageSlot({ label, hint, url, kind, square, onDone }: { label: string; hint: string; url: string | null; kind: "logo" | "cover"; square?: boolean; onDone: () => void }) {
  const up = useUpload(kind, () => { toast.success(`${label} updated`); onDone(); });
  const remove = async () => { await api(`/branding/${kind}`, { method: "DELETE" }); onDone(); };
  return (
    <div>
      <div className="mb-1.5 text-sm font-semibold text-slate-700">{label}</div>
      <button type="button" onClick={up.pick} disabled={up.busy}
        className={cx("group relative grid w-full place-items-center overflow-hidden rounded-2xl bg-slate-50 ring-1 ring-dashed ring-slate-300 transition hover:ring-brand-400",
          square ? "aspect-square" : "aspect-[16/9]")}>
        {url ? <img src={url} alt="" className={cx("h-full w-full", square ? "object-contain p-3" : "object-cover")} />
          : <span className="flex flex-col items-center gap-1.5 text-sm text-slate-500"><ImagePlus className="h-6 w-6 text-slate-400" />Upload</span>}
        {up.busy && <span className="absolute inset-0 grid place-items-center bg-white/70"><Spinner /></span>}
        {url && !up.busy && <span className="absolute inset-x-2 bottom-2 flex items-center justify-center gap-1.5 rounded-xl bg-white/90 py-1.5 text-xs font-semibold text-slate-700 opacity-0 shadow-soft transition group-hover:opacity-100"><Upload className="h-3.5 w-3.5" />Replace</span>}
      </button>
      {up.input}
      <div className="mt-1.5 flex items-start justify-between gap-2 text-xs text-slate-500"><span>{hint}</span>{url && <button type="button" onClick={remove} className="shrink-0 font-semibold text-slate-500 hover:text-red-600">Remove</button>}</div>
    </div>
  );
}

function Photos({ photos, onChange }: { photos: { id: number; url: string }[]; onChange: () => void }) {
  const up = useUpload("photo", () => onChange());
  return (
    <Card title="Gym photos" subtitle="Up to 8 photos members can swipe through on their home screen."
      action={photos.length < 8 && <Button size="sm" variant="secondary" type="button" loading={up.busy} onClick={up.pick}><ImagePlus className="h-4 w-4" />Add photo</Button>}>
      {up.input}
      {photos.length === 0 ? <p className="text-sm text-slate-500">No photos yet. Your floor, equipment and studio make a great first impression.</p> : (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          <AnimatePresence>{photos.map((p) => (
            <motion.div key={p.id} layout initial={{ opacity: 0, scale: 0.95 }} animate={{ opacity: 1, scale: 1 }} exit={{ opacity: 0, scale: 0.95 }} className="group relative aspect-[4/3] overflow-hidden rounded-2xl ring-1 ring-slate-200">
              <img src={p.url} alt="" className="h-full w-full object-cover" />
              <button type="button" aria-label="Remove photo" onClick={async () => { await api(`/branding/photo`, { method: "DELETE", params: { asset_id: p.id } }); onChange(); }}
                className="absolute right-2 top-2 rounded-lg bg-white/90 p-1.5 text-slate-600 opacity-0 shadow-soft transition hover:text-red-600 group-hover:opacity-100 focus:opacity-100"><Trash2 className="h-4 w-4" /></button>
            </motion.div>
          ))}</AnimatePresence>
        </div>
      )}
    </Card>
  );
}

const EMPTY_BANNER = { kind: "offer" as Banner["kind"], title: "", body: "", asset_id: null as number | null, image_url: null as string | null, link_url: "", starts_on: "", ends_on: "", sort_order: 0, is_active: true };

function Banners({ banners, onChange }: { banners: Banner[]; onChange: () => void }) {
  const [edit, setEdit] = useState<(typeof EMPTY_BANNER & { id?: number }) | null>(null);
  const today = new Date().toISOString().slice(0, 10);
  const state = (b: Banner) => !b.is_active ? ["Paused", "slate"] : b.ends_on && b.ends_on < today ? ["Ended", "slate"] : b.starts_on && b.starts_on > today ? ["Scheduled", "blue"] : ["Showing", "green"];
  return (
    <Card title="Banners" subtitle="Offers, events and news that rotate at the top of the member home."
      action={banners.length < 12 && <Button size="sm" type="button" onClick={() => setEdit({ ...EMPTY_BANNER, sort_order: banners.length })}><Megaphone className="h-4 w-4" />New banner</Button>}>
      {banners.length === 0 ? <p className="text-sm text-slate-500">No banners yet. Try a festival offer, a new batch timing or a transformation challenge.</p> : (
        <ul className="divide-y divide-slate-100">{banners.map((b) => {
          const [label, tone] = state(b);
          return (
            <li key={b.id} className="flex items-center gap-4 py-3">
              <div className="h-14 w-24 shrink-0 overflow-hidden rounded-xl bg-gradient-to-br from-brand-400 to-brand-600 ring-1 ring-slate-200">{b.image_url && <img src={b.image_url} alt="" className="h-full w-full object-cover" />}</div>
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2"><span className="truncate font-semibold text-slate-900">{b.title}</span><Badge tone={tone as "green"}>{label}</Badge></div>
                <div className="text-xs text-slate-500">{BANNER_KIND[b.kind]}{b.starts_on || b.ends_on ? ` · ${b.starts_on ? fmtDate(b.starts_on) : "Now"} to ${b.ends_on ? fmtDate(b.ends_on) : "no end"}` : ""}</div>
              </div>
              <button type="button" aria-label={`Edit ${b.title}`} onClick={() => setEdit({ ...b, body: b.body ?? "", link_url: b.link_url ?? "", starts_on: b.starts_on ?? "", ends_on: b.ends_on ?? "" })} className="rounded-lg p-2 text-slate-500 hover:bg-slate-100 hover:text-slate-900"><Pencil className="h-4 w-4" /></button>
            </li>
          );
        })}</ul>
      )}
      {edit && <BannerDialog value={edit} onClose={() => setEdit(null)} onSaved={() => { setEdit(null); onChange(); }} />}
    </Card>
  );
}

function BannerDialog({ value, onClose, onSaved }: { value: typeof EMPTY_BANNER & { id?: number }; onClose: () => void; onSaved: () => void }) {
  const [f, setF] = useState(value);
  const { busy, error, run } = useSubmit();
  const up = useUpload("banner", (r) => setF((x) => ({ ...x, asset_id: r.asset_id, image_url: r.url })));
  const body = { kind: f.kind, title: f.title, body: f.body, asset_id: f.asset_id, link_url: f.link_url, starts_on: f.starts_on || null, ends_on: f.ends_on || null, sort_order: f.sort_order, is_active: f.is_active };
  return (
    <Modal open onClose={onClose} title={f.id ? "Edit banner" : "New banner"} subtitle="Shown at the top of every member's home screen." wide>
      <form className="space-y-5" onSubmit={(e) => { e.preventDefault(); run(async () => {
        await api(f.id ? `/branding/banners/${f.id}` : "/branding/banners", { method: f.id ? "PUT" : "POST", body });
        toast.success(f.id ? "Banner saved" : "Banner added"); onSaved();
      }); }}>
        <button type="button" onClick={up.pick} className="group relative grid aspect-[16/8] w-full place-items-center overflow-hidden rounded-2xl bg-gradient-to-br from-brand-400 to-brand-600 text-white ring-1 ring-slate-200">
          {f.image_url && <img src={f.image_url} alt="" className="absolute inset-0 h-full w-full object-cover" />}
          <div className="absolute inset-0 bg-gradient-to-t from-black/70 to-transparent" />
          <div className="absolute inset-x-0 bottom-0 p-4 text-left">
            <span className="rounded-full bg-white/20 px-2.5 py-0.5 text-xs font-semibold uppercase tracking-[0.12em]">{BANNER_KIND[f.kind]}</span>
            <div className="mt-1.5 font-display text-xl font-bold">{f.title || "Your headline"}</div>
            {f.body && <div className="text-sm text-white/85">{f.body}</div>}
          </div>
          <span className="relative flex items-center gap-1.5 rounded-xl bg-white/90 px-3 py-1.5 text-sm font-semibold text-slate-800 opacity-90 shadow-soft transition group-hover:opacity-100">
            {up.busy ? <Spinner /> : <><ImagePlus className="h-4 w-4" />{f.image_url ? "Change picture" : "Add a picture (optional)"}</>}
          </span>
        </button>
        {up.input}
        <div className="grid gap-5 sm:grid-cols-[160px_minmax(0,1fr)]">
          <Field label="Type"><Select value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value as Banner["kind"] })}><option value="offer">Offer</option><option value="event">Event</option><option value="announcement">News</option></Select></Field>
          <Field label="Headline"><Input value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} required minLength={2} maxLength={80} placeholder="Diwali offer: 20% off yearly plans" /></Field>
        </div>
        <Field label="Details" optional><Input value={f.body} onChange={(e) => setF({ ...f, body: e.target.value })} maxLength={200} placeholder="Valid till 5 November. Ask at the desk." /></Field>
        <div className="grid gap-5 sm:grid-cols-3">
          <Field label="Show from" optional><Input type="date" value={f.starts_on} onChange={(e) => setF({ ...f, starts_on: e.target.value })} /></Field>
          <Field label="Show until" optional><Input type="date" value={f.ends_on} onChange={(e) => setF({ ...f, ends_on: e.target.value })} /></Field>
          <Field label="Order" hint="Lower shows first"><Input type="number" min={0} max={1000} value={f.sort_order} onChange={(e) => setF({ ...f, sort_order: Number(e.target.value) })} /></Field>
        </div>
        <Field label="Link when tapped" hint="Must start with https://, e.g. a WhatsApp or Instagram link" optional><Input value={f.link_url} onChange={(e) => setF({ ...f, link_url: e.target.value })} placeholder="https://wa.me/91..." /></Field>
        <Toggle checked={f.is_active} onChange={(on) => setF({ ...f, is_active: on })} label="Show this banner" description="Turn off to pause it without deleting." />
        <ErrorBox error={error} />
        <div className="flex flex-wrap items-center justify-between gap-2">
          {f.id ? <Button type="button" variant="ghost" onClick={() => run(async () => { await api(`/branding/banners/${f.id}`, { method: "DELETE" }); toast.success("Banner deleted"); onSaved(); })}><Trash2 className="h-4 w-4" />Delete</Button> : <span />}
          <div className="flex gap-2"><Button type="button" variant="ghost" onClick={onClose}>Cancel</Button><Button loading={busy}>{f.id ? "Save banner" : "Add banner"}</Button></div>
        </div>
      </form>
    </Modal>
  );
}

/** Live preview of the member login and home on a phone. */
function PhonePreview({ b, banner }: { b: GymBrand; banner: Banner | null }) {
  const [screen, setScreen] = useState<"login" | "home">("login");
  const accent = b.accent || "#f97316";
  return (
    <div>
      <div className="mb-3 flex items-center justify-between">
        <div className="text-sm font-semibold text-slate-700">Preview</div>
        <div className="flex rounded-xl bg-slate-100 p-1 text-xs font-semibold">
          {(["login", "home"] as const).map((s) => (
            <button key={s} type="button" onClick={() => setScreen(s)} className={cx("rounded-lg px-3 py-1 transition", screen === s ? "bg-white text-slate-900 shadow-sm" : "text-slate-500")}>{s === "login" ? "Login" : "Member home"}</button>
          ))}
        </div>
      </div>
      <div className="mx-auto w-[300px] rounded-[44px] bg-slate-900 p-3 shadow-lift">
        <div className="relative h-[560px] overflow-hidden rounded-[34px] bg-slate-50">
          <AnimatePresence mode="wait" initial={false}>
            {screen === "login" ? (
              <motion.div key="login" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} className="h-full">
                <div className="relative h-44" style={{ background: b.menu ?? "#0f172a" }}>
                  {b.cover_url && <img src={b.cover_url} alt="" className="absolute inset-0 h-full w-full object-cover" />}
                  <div className="absolute inset-0 bg-gradient-to-t from-black/50 to-transparent" />
                </div>
                <div className="relative -mt-10 px-5 text-center">
                  <GymMark name={b.app_name} logoUrl={b.logo_url} color={accent} className="mx-auto h-20 w-20 rounded-[22px] text-3xl shadow-lift ring-4 ring-white" />
                  <div className="mt-3 font-display text-xl font-bold text-slate-900">{b.app_name}</div>
                  {b.tagline && <div className="text-xs text-slate-500">{b.tagline}</div>}
                  <div className="mt-4 rounded-2xl bg-white p-4 text-left shadow-soft ring-1 ring-slate-200/70">
                    <div className="text-[10px] font-semibold uppercase tracking-[0.14em]" style={{ color: accent }}>Member login</div>
                    <div className="mt-0.5 text-sm font-bold text-slate-900">{b.welcome ?? `Welcome to ${b.app_name}`}</div>
                    <div className="mt-3 h-9 rounded-xl bg-slate-50 ring-1 ring-slate-200" />
                    <div className="mt-2.5 grid h-9 place-items-center rounded-xl text-xs font-semibold text-white" style={{ background: accent }}>Send OTP</div>
                  </div>
                </div>
              </motion.div>
            ) : (
              <motion.div key="home" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} className="h-full space-y-3 p-4">
                <div className="flex items-center gap-2.5 pt-2">
                  <GymMark name={b.app_name} logoUrl={b.logo_url} color={accent} className="h-9 w-9 rounded-xl text-sm" />
                  <span className="truncate font-display text-sm font-bold text-slate-900">{b.app_name}</span>
                </div>
                <div><div className="font-display text-lg font-bold text-slate-900">{greeting()}, Priya</div><div className="text-xs text-slate-500">{b.tagline ?? `Welcome to ${b.app_name}`}</div></div>
                <div className="relative aspect-[16/8] overflow-hidden rounded-2xl text-white" style={{ background: accent }}>
                  {banner?.image_url && <img src={banner.image_url} alt="" className="absolute inset-0 h-full w-full object-cover" />}
                  <div className="absolute inset-0 bg-gradient-to-t from-black/70 to-transparent" />
                  <div className="absolute inset-x-0 bottom-0 p-3">
                    <div className="text-[9px] font-semibold uppercase tracking-[0.12em] opacity-80">{banner ? BANNER_KIND[banner.kind] : "Offer"}</div>
                    <div className="text-sm font-bold leading-tight">{banner?.title ?? "Your banner shows here"}</div>
                  </div>
                </div>
                <div className="rounded-2xl p-4 text-white" style={{ background: b.menu ?? "#0f172a" }}>
                  <div className="text-[10px] opacity-70">Member ID</div>
                  <div className="font-mono text-sm font-bold">{b.gym_code}-M00012</div>
                  <div className="mt-2 text-[11px] opacity-80">Yearly plan • 214 days left</div>
                </div>
                <div className="grid grid-cols-2 gap-2">
                  <div className="rounded-2xl bg-white p-3 text-xs shadow-soft ring-1 ring-slate-200/70"><b className="block font-display text-lg">12</b>visits this month</div>
                  <div className="rounded-2xl p-3 text-xs font-semibold text-white" style={{ background: accent }}>Check in</div>
                </div>
              </motion.div>
            )}
          </AnimatePresence>
        </div>
      </div>
    </div>
  );
}

function CopyRow({ icon: Icon, label, url }: { icon: typeof Link2; label: string; url: string }) {
  const [done, setDone] = useState(false);
  return (
    <div className="flex items-center gap-3 rounded-2xl bg-slate-50 p-3 ring-1 ring-slate-200/70">
      <Icon className="h-4 w-4 shrink-0 text-brand-600" />
      <div className="min-w-0 flex-1"><div className="text-xs font-semibold text-slate-500">{label}</div><div className="truncate font-mono text-[13px] text-slate-800">{url.replace(/^https?:\/\//, "")}</div></div>
      <button type="button" aria-label={`Copy ${label}`} onClick={() => navigator.clipboard?.writeText(url).then(() => { setDone(true); setTimeout(() => setDone(false), 1500); })} className="rounded-lg p-1.5 text-slate-500 hover:bg-white hover:text-slate-900">
        {done ? <Check className="h-4 w-4 text-emerald-600" /> : <Copy className="h-4 w-4" />}
      </button>
      <a href={url} target="_blank" rel="noopener noreferrer" aria-label={`Open ${label}`} className="rounded-lg p-1.5 text-slate-500 hover:bg-white hover:text-slate-900"><ExternalLink className="h-4 w-4" /></a>
    </div>
  );
}

function ShareLinks({ code, domain, base }: { code: string; domain: string | null; base: string }) {
  const root = domain ? `https://${domain}` : base;
  return (
    <Card title="Share your app" subtitle="Send members the app link on WhatsApp. They can add it to their phone like any app.">
      <div className="space-y-2.5">
        <CopyRow icon={Smartphone} label="Member app" url={domain ? root : `${root}/m/${code}`} />
        <CopyRow icon={Link2} label="Staff login" url={domain ? `${root}/login` : `${root}/g/${code}`} />
        {domain && <CopyRow icon={Globe} label="Your web address" url={root} />}
      </div>
      <div className="mt-4 space-y-2 text-sm text-slate-600">
        <p className="flex gap-2"><Phone className="mt-0.5 h-4 w-4 shrink-0 text-slate-400" /><span><b>Android:</b> open the link in Chrome, then tap <b>Install app</b> (or menu ⋮ → Add to Home screen).</span></p>
        <p className="flex gap-2"><Clock className="mt-0.5 h-4 w-4 shrink-0 text-slate-400" /><span><b>iPhone:</b> open the link in Safari, tap Share, then <b>Add to Home Screen</b>.</span></p>
      </div>
      {!domain && <p className="mt-4 rounded-xl bg-brand-50 p-3 text-xs text-brand-900">Want your own address, like app.yourgym.in? Ask Manima to connect it.</p>}
    </Card>
  );
}
