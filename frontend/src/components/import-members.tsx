"use client";
import { AnimatePresence, motion } from "framer-motion";
import { CheckCircle2, Download, FileSpreadsheet, UploadCloud } from "lucide-react";
import { useRef, useState } from "react";
import { toast } from "./toast";
import { Badge, Button, ErrorBox, Modal, cx, useSubmit } from "./ui";
import { openAuthed, upload } from "@/lib/api";

type Row = { row: number; status: "ok" | "skipped" | "error"; name: string; phone: string; message: string };
type Result = { dry_run: boolean; summary: { ok: number; skipped: number; error: number; created?: number }; rows: Row[] };

/** Excel / CSV member import: download template → upload → check every row → import. */
export function ImportMembers({ open, onClose, onDone }: { open: boolean; onClose: () => void; onDone: () => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [check, setCheck] = useState<Result | null>(null);
  const [drag, setDrag] = useState(false);
  const ref = useRef<HTMLInputElement>(null);
  const { busy, error, run, setError } = useSubmit();
  const reset = () => { setFile(null); setCheck(null); setError(null); };

  const pick = (f: File | undefined) => {
    if (!f) return;
    reset(); setFile(f);
    run(async () => setCheck(await upload<Result>("/members/import", f, { dry_run: true })));
  };
  const doImport = () => run(async () => {
    const r = await upload<Result>("/members/import", file!, { dry_run: false });
    toast.success(`${r.summary.created ?? r.summary.ok} members imported`, r.summary.skipped ? `${r.summary.skipped} were already members` : undefined);
    reset(); onDone();
  });

  return (
    <Modal open={open} onClose={() => { reset(); onClose(); }} wide title="Import members from Excel"
      subtitle="Fill our template (or use your own sheet with the same column names). We check every row before adding anyone.">
      <div className="space-y-5">
        <div className="flex flex-wrap items-center gap-3 rounded-2xl bg-slate-50 p-4">
          <FileSpreadsheet className="h-8 w-8 text-emerald-600" />
          <div className="min-w-0 flex-1 text-sm"><div className="font-semibold">Step 1: Get the template</div><div className="text-slate-500">Name and phone are required. Plan, start date and amount paid are optional.</div></div>
          <Button size="sm" variant="secondary" onClick={() => openAuthed("/members/import/template.xlsx", "gym-os-members-template.xlsx")}><Download className="h-4 w-4" />Template</Button>
        </div>
        <button type="button" onClick={() => ref.current?.click()}
          onDragOver={(e) => { e.preventDefault(); setDrag(true); }} onDragLeave={() => setDrag(false)}
          onDrop={(e) => { e.preventDefault(); setDrag(false); pick(e.dataTransfer.files[0]); }}
          className={cx("flex w-full flex-col items-center gap-2 rounded-2xl border-2 border-dashed p-8 text-center transition",
            drag ? "border-brand-500 bg-brand-50" : "border-slate-200 hover:border-brand-300 hover:bg-slate-50")}>
          <UploadCloud className={cx("h-9 w-9", drag ? "text-brand-500" : "text-slate-400")} />
          <span className="text-sm font-semibold">{file ? file.name : "Step 2: Drop your file here or click to choose"}</span>
          <span className="text-xs text-slate-500">.xlsx or .csv, up to 5 MB</span>
        </button>
        <input ref={ref} type="file" accept=".xlsx,.csv" className="hidden" onChange={(e) => { pick(e.target.files?.[0]); e.target.value = ""; }} />
        <ErrorBox error={error} />
        <AnimatePresence>
          {check && (
            <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} className="space-y-4">
              <div className="grid grid-cols-3 gap-3 text-center">
                <div className="rounded-2xl bg-emerald-50 p-3"><div className="font-display text-2xl font-bold text-emerald-700">{check.summary.ok}</div><div className="text-xs text-emerald-800">ready to add</div></div>
                <div className="rounded-2xl bg-slate-50 p-3"><div className="font-display text-2xl font-bold">{check.summary.skipped}</div><div className="text-xs text-slate-500">already members</div></div>
                <div className="rounded-2xl bg-red-50 p-3"><div className="font-display text-2xl font-bold text-red-700">{check.summary.error}</div><div className="text-xs text-red-800">need fixing</div></div>
              </div>
              <div className="max-h-64 overflow-y-auto rounded-2xl ring-1 ring-slate-200">
                <table className="w-full text-sm">
                  <tbody className="divide-y divide-slate-100">
                    {check.rows.map((r) => (
                      <tr key={r.row}>
                        <td className="px-4 py-2 text-xs text-slate-400">Row {r.row}</td>
                        <td className="px-4 py-2 font-medium">{r.name || "—"}<div className="text-xs text-slate-500">{r.phone}</div></td>
                        <td className="px-4 py-2 text-xs text-slate-600">{r.message}</td>
                        <td className="px-4 py-2 text-right"><Badge tone={r.status === "ok" ? "green" : r.status === "error" ? "red" : "slate"}>{r.status === "ok" ? "Ready" : r.status === "error" ? "Fix" : "Skip"}</Badge></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {check.summary.error > 0 && <p className="text-xs text-slate-500">Rows marked &quot;Fix&quot; will be left out. Correct them in your file and upload again, or import the ready rows now.</p>}
              <div className="flex justify-end">
                <Button onClick={doImport} loading={busy} disabled={!check.summary.ok}><CheckCircle2 className="h-4 w-4" />Import {check.summary.ok} members</Button>
              </div>
            </motion.div>
          )}
        </AnimatePresence>
      </div>
    </Modal>
  );
}
