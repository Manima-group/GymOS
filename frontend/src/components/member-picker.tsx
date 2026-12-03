"use client";
import { Search, X } from "lucide-react";
import { useState } from "react";
import { Input, useLoad } from "./ui";
import { api } from "@/lib/api";
import { useMemberId } from "@/lib/session";

export type PickedMember = { id: number; full_name: string; member_code: string; phone: string };

/** Type a name / phone / member ID and pick one member. */
export function MemberPicker({ value, onChange, placeholder = "Search name, phone or member ID" }: {
  value: PickedMember | null; onChange: (m: PickedMember | null) => void; placeholder?: string;
}) {
  const [q, setQ] = useState("");
  const fullId = useMemberId();
  const found = useLoad(() => (q.length >= 2 ? api("/members", { params: { q, size: 6 } }) : Promise.resolve(null)), [q]);
  if (value) return (
    <div className="flex h-11 items-center gap-3 rounded-xl bg-brand-50 px-3.5 ring-1 ring-brand-200">
      <span className="grid h-7 w-7 place-items-center rounded-full bg-white text-xs font-bold text-brand-700">{value.full_name[0]}</span>
      <span className="flex-1 truncate text-sm font-semibold">{value.full_name} <span className="font-mono font-normal text-slate-500">{fullId(value.member_code)}</span></span>
      <button type="button" aria-label="Clear" onClick={() => onChange(null)} className="text-slate-400 hover:text-slate-700"><X className="h-4 w-4" /></button>
    </div>
  );
  return (
    <div className="relative">
      <Search className="absolute left-3.5 top-3.5 h-4 w-4 text-slate-400" />
      <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder={placeholder} className="pl-10" aria-label="Find member" />
      {!!found.data?.items?.length && (
        <ul className="absolute z-20 mt-1.5 w-full overflow-hidden rounded-2xl bg-white shadow-lift ring-1 ring-slate-200">
          {found.data.items.map((m: PickedMember) => (
            <li key={m.id}>
              <button type="button" onClick={() => { onChange(m); setQ(""); }} className="flex w-full items-center gap-3 px-4 py-2.5 text-left text-sm hover:bg-slate-50">
                <span className="flex-1 font-medium">{m.full_name}</span><span className="text-xs text-slate-500"><span className="font-mono">{fullId(m.member_code)}</span> • {m.phone}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
