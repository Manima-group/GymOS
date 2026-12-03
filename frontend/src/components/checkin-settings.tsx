"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { ExternalLink, LocateFixed, MapPinOff, Plus, Trash2 } from "lucide-react";
import { Button, ErrorBox, Field, Input, Modal, Toggle, cx, useLoad, useSubmit } from "./ui";
import { toast } from "./toast";
import { api } from "@/lib/api";

export type OpeningHours = { slots: string[][]; closed_days: number[] };
export type CheckinBranch = {
  id: number; name: string; latitude: number | null; longitude: number | null; has_location: boolean;
  checkin_radius_m: number; checkin_min_gap_hours: number; checkin_location_required: boolean;
  opening_hours: OpeningHours | null; opening_hours_text: string;
};

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
export const BRANCHES_CHANGED = "gymos:branches-changed";

/** "Location check is off for this branch until you set its location." Owners and managers only. */
export function LocationBanner({ branches, onFix }: { branches: CheckinBranch[]; onFix?: (id: number) => void }) {
  const missing = branches.filter((b) => !b.has_location);
  if (!missing.length) return null;
  return (
    <div role="status" className="mb-6 space-y-2">
      {missing.map((b) => (
        <div key={b.id} className="flex flex-wrap items-center gap-3 rounded-2xl bg-amber-50 p-4 text-sm text-amber-900 ring-1 ring-amber-200">
          <MapPinOff className="h-5 w-5 shrink-0 text-amber-600" />
          <span className="min-w-0 flex-1">
            {branches.length > 1 && <b>{b.name}: </b>}Location check is off for this branch until you set its location.
          </span>
          {onFix ? <Button size="sm" variant="secondary" onClick={() => onFix(b.id)}>Set location</Button>
            : <Link href="/app/branches" className="font-semibold underline underline-offset-2">Set location</Link>}
        </div>
      ))}
    </div>
  );
}

/** The same banner for any /app page: loads the branches itself and refreshes after a save. */
export function AppLocationBanner() {
  const list = useLoad<CheckinBranch[]>(() => api("/branches"));
  useEffect(() => {
    const h = () => list.reload();
    window.addEventListener(BRANCHES_CHANGED, h);
    return () => window.removeEventListener(BRANCHES_CHANGED, h);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  return list.data ? <LocationBanner branches={list.data} /> : null;
}

function mapsUrl(lat: string, lng: string) {
  return `https://www.google.com/maps?q=${encodeURIComponent(`${lat},${lng}`)}`;
}

/** Owner / manager: where the branch is, how strict check-in is, and opening hours. */
export function CheckinSettings({ branch, onClose, onSaved }: { branch: CheckinBranch; onClose: () => void; onSaved: () => void }) {
  const [lat, setLat] = useState(branch.latitude?.toString() ?? "");
  const [lng, setLng] = useState(branch.longitude?.toString() ?? "");
  const [radius, setRadius] = useState(branch.checkin_radius_m);
  const [gap, setGap] = useState(branch.checkin_min_gap_hours);
  const [required, setRequired] = useState(branch.checkin_location_required);
  const [useHours, setUseHours] = useState(!!branch.opening_hours);
  const [hours, setHours] = useState<OpeningHours>(branch.opening_hours ?? { slots: [["05:00", "22:00"]], closed_days: [] });
  const [locating, setLocating] = useState(false);
  const [fix, setFix] = useState<string | null>(null);
  const { busy, error, run, setError } = useSubmit();

  const locate = () => {
    if (!("geolocation" in navigator)) { setError(new Error("This browser can't share its location. Type the numbers instead.")); return; }
    setLocating(true); setFix(null);
    navigator.geolocation.getCurrentPosition((p) => {
      setLat(p.coords.latitude.toFixed(6)); setLng(p.coords.longitude.toFixed(6));
      setFix(`Got it, accurate to about ${Math.round(p.coords.accuracy)} m.${p.coords.accuracy > 50 ? " For a better reading, stand inside the gym with GPS on and try again." : ""}`);
      setLocating(false);
    }, (e) => {
      setError(new Error(e.code === e.PERMISSION_DENIED ? "Location permission was refused. Allow it for this site, or type the numbers." : "Couldn't get your location. Try again near a window, or type the numbers."));
      setLocating(false);
    }, { enableHighAccuracy: true, timeout: 15000, maximumAge: 0 });
  };

  /** Pasting "17.4948, 78.3996" (as copied from Google Maps) into either box fills both. */
  const pastePair = (v: string, set: (v: string) => void) => {
    const m = v.match(/^\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*$/);
    if (m) { setLat(m[1]); setLng(m[2]); } else set(v);
  };

  const setSlot = (i: number, j: number, v: string) => setHours({ ...hours, slots: hours.slots.map((s, k) => (k === i ? (j === 0 ? [v, s[1]] : [s[0], v]) : s)) });
  const toggleDay = (d: number) => setHours({ ...hours, closed_days: hours.closed_days.includes(d) ? hours.closed_days.filter((x) => x !== d) : [...hours.closed_days, d] });

  const save = (e: React.FormEvent) => {
    e.preventDefault();
    run(async () => {
      await api(`/branches/${branch.id}/checkin-settings`, { method: "PUT", body: {
        latitude: lat.trim() === "" ? null : Number(lat), longitude: lng.trim() === "" ? null : Number(lng),
        checkin_radius_m: radius, checkin_min_gap_hours: gap, checkin_location_required: required,
        opening_hours: useHours ? hours : null,
      } });
      toast.success("Check-in settings saved");
      window.dispatchEvent(new Event(BRANCHES_CHANGED));
      onSaved();
    });
  };

  const hasPoint = lat.trim() !== "" && lng.trim() !== "" && !Number.isNaN(Number(lat)) && !Number.isNaN(Number(lng));

  return (
    <Modal open onClose={onClose} wide title={`Check-in location • ${branch.name}`}
      subtitle="Members can check in only when their phone is near this point. Their location is used for that check only and never stored.">
      <form className="space-y-6" onSubmit={save}>
        <section className="space-y-3">
          <Button type="button" variant="soft" loading={locating} onClick={locate}><LocateFixed className="h-4 w-4" />Use my current location</Button>
          {fix && <p className="text-xs text-emerald-700">{fix}</p>}
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Latitude" hint="Between -90 and 90">
              <Input inputMode="decimal" value={lat} onChange={(e) => pastePair(e.target.value, setLat)} placeholder="17.494800" aria-invalid={lat !== "" && (Number.isNaN(Number(lat)) || Math.abs(Number(lat)) > 90)} />
            </Field>
            <Field label="Longitude" hint="Between -180 and 180">
              <Input inputMode="decimal" value={lng} onChange={(e) => pastePair(e.target.value, setLng)} placeholder="78.399600" aria-invalid={lng !== "" && (Number.isNaN(Number(lng)) || Math.abs(Number(lng)) > 180)} />
            </Field>
          </div>
          <p className="text-xs text-slate-500">
            {hasPoint
              ? <a className="inline-flex items-center gap-1 font-semibold text-brand-700" href={mapsUrl(lat, lng)} target="_blank" rel="noreferrer">Check this point on Google Maps <ExternalLink className="h-3 w-3" /></a>
              : <>Tip: in Google Maps, press and hold your gym&apos;s entrance, copy the numbers that appear and paste them here.</>}
          </p>
        </section>

        <section className="grid gap-3 sm:grid-cols-2">
          <Field label="Allowed distance (metres)" hint="50 to 1000. 150 m suits most gyms.">
            <Input type="number" min={50} max={1000} step={10} value={radius} onChange={(e) => setRadius(Number(e.target.value))} required />
          </Field>
          <Field label="Minimum gap between check-ins (hours)" hint="1 to 24. A member can check in once in this time.">
            <Input type="number" min={1} max={24} value={gap} onChange={(e) => setGap(Number(e.target.value))} required />
          </Field>
        </section>

        <Toggle checked={required} onChange={setRequired} label="Require location to check in"
          description="Switch off only if your gym's GPS signal is very poor. Check-ins are still recorded and shown in Check-in review." />

        <section className="space-y-3">
          <Toggle checked={useHours} onChange={setUseHours} label="Opening hours"
            description="Check-in works from 30 minutes before opening until 30 minutes after closing." />
          {useHours && (
            <div className="space-y-3 rounded-2xl bg-slate-50 p-4">
              {hours.slots.map((s, i) => (
                <div key={i} className="flex flex-wrap items-center gap-2">
                  <Input type="time" aria-label={`Opens (time ${i + 1})`} className="w-36" value={s[0]} onChange={(e) => setSlot(i, 0, e.target.value)} required />
                  <span className="text-sm text-slate-500">to</span>
                  <Input type="time" aria-label={`Closes (time ${i + 1})`} className="w-36" value={s[1]} onChange={(e) => setSlot(i, 1, e.target.value)} required />
                  {hours.slots.length > 1 && (
                    <button type="button" aria-label="Remove these hours" className="rounded-lg p-2 text-slate-400 hover:bg-white hover:text-red-600"
                      onClick={() => setHours({ ...hours, slots: hours.slots.filter((_, k) => k !== i) })}><Trash2 className="h-4 w-4" /></button>
                  )}
                </div>
              ))}
              {hours.slots.length < 3 && (
                <Button type="button" size="sm" variant="ghost" onClick={() => setHours({ ...hours, slots: [...hours.slots, ["16:00", "22:00"]] })}>
                  <Plus className="h-4 w-4" />Add evening hours
                </Button>
              )}
              <div>
                <div className="mb-1.5 text-sm font-semibold text-slate-700">Closed on</div>
                <div className="flex flex-wrap gap-1.5">
                  {DAYS.map((d, i) => (
                    <button type="button" key={d} aria-pressed={hours.closed_days.includes(i)} onClick={() => toggleDay(i)}
                      className={cx("rounded-full px-3 py-1.5 text-xs font-semibold ring-1 transition",
                        hours.closed_days.includes(i) ? "bg-ink text-white ring-ink" : "bg-white text-slate-600 ring-slate-200 hover:ring-slate-300")}>{d}</button>
                  ))}
                </div>
              </div>
            </div>
          )}
        </section>

        <ErrorBox error={error} />
        <div className="flex gap-2">
          <Button type="button" variant="secondary" className="flex-1" onClick={onClose}>Cancel</Button>
          <Button className="flex-1" loading={busy}>Save</Button>
        </div>
      </form>
    </Modal>
  );
}
