"use client";
import { KeyRound, LogOut, ShieldCheck } from "lucide-react";
import { useEffect, useState } from "react";
import { Badge, Button, Card, ErrorBox, Field, Input, Spinner, useLoad, useSubmit } from "@/components/ui";
import { api, auth } from "@/lib/api";

type Status = { enabled: boolean; enabled_at: string | null; backup_codes_left: number; required: boolean };

function QrSvg({ text }: { text: string }) {
  const [svg, setSvg] = useState("");
  useEffect(() => { import("qrcode").then((q) => q.toString(text, { type: "svg", margin: 1, width: 200 }).then(setSvg)); }, [text]);
  return <div className="h-[200px] w-[200px] rounded-xl bg-white p-2 ring-1 ring-slate-200" dangerouslySetInnerHTML={{ __html: svg }} />;
}

/** Two-step login: password + a 6-digit code from an authenticator app on the phone. */
export function TwoStepCard() {
  const status = useLoad<Status>(() => api("/auth/2fa", { org: false }));
  const [setup, setSetup] = useState<{ secret: string; otpauth_uri: string } | null>(null);
  const [backup, setBackup] = useState<string[] | null>(null);
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [disabling, setDisabling] = useState(false);
  const { busy, error, run } = useSubmit();
  const s = status.data;
  if (status.loading && !s) return <Spinner />;

  const reset = () => { setPassword(""); setCode(""); };
  const start = () => run(async () => { setSetup(await api("/auth/2fa/setup", { org: false, body: { password } })); reset(); });
  const enable = () => run(async () => {
    const r = await api("/auth/2fa/enable", { org: false, body: { code } });
    auth.set(r); setBackup(r.backup_codes); setSetup(null); reset(); status.reload();
  });
  const disable = () => run(async () => {
    await api("/auth/2fa/disable", { org: false, body: { password, code } });
    setDisabling(false); reset(); status.reload();
  });

  return (
    <Card title={<span className="flex items-center gap-2"><ShieldCheck className="h-5 w-5 text-emerald-600" />Two-step login</span>}
      subtitle="After your password, also type a 6-digit code from an app on your phone (Google Authenticator, Microsoft Authenticator or Authy). A stolen password alone is then not enough."
      action={s?.enabled ? <Badge tone="green" dot>On</Badge> : <Badge tone={s?.required ? "red" : "slate"}>{s?.required ? "Required" : "Off"}</Badge>}>
      {backup ? (
        <div className="space-y-3">
          <p className="text-sm font-semibold">Save these backup codes now. Each one works once if you lose your phone. They won&apos;t be shown again.</p>
          <div className="grid max-w-sm grid-cols-2 gap-2 font-mono text-sm">{backup.map((c) => <span key={c} className="rounded-lg bg-slate-50 px-3 py-2 ring-1 ring-slate-200">{c}</span>)}</div>
          <Button variant="secondary" onClick={() => { navigator.clipboard?.writeText(backup.join("\n")); }}>Copy codes</Button>
          <Button onClick={() => setBackup(null)}>I&apos;ve saved them</Button>
        </div>
      ) : setup ? (
        <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); enable(); }}>
          <p className="text-sm text-slate-600">1. In your authenticator app, tap <b>+</b> and scan this QR code.</p>
          <QrSvg text={setup.otpauth_uri} />
          <p className="text-xs text-slate-500">Can&apos;t scan? Type this key: <code className="break-all font-mono">{setup.secret}</code></p>
          <Field label="2. Type the 6-digit code the app shows"><Input inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={code} onChange={(e) => setCode(e.target.value)} required className="max-w-40 font-mono tracking-widest" /></Field>
          <ErrorBox error={error} />
          <div className="flex gap-2"><Button loading={busy}>Turn on</Button><Button type="button" variant="ghost" onClick={() => setSetup(null)}>Cancel</Button></div>
        </form>
      ) : s?.enabled ? (
        disabling ? (
          <form className="max-w-md space-y-4" onSubmit={(e) => { e.preventDefault(); disable(); }}>
            <Field label="Password"><Input type="password" value={password} onChange={(e) => setPassword(e.target.value)} required autoComplete="current-password" /></Field>
            <Field label="Code from the app (or a backup code)"><Input inputMode="numeric" value={code} onChange={(e) => setCode(e.target.value)} required className="max-w-48 font-mono" /></Field>
            <ErrorBox error={error} />
            <div className="flex gap-2"><Button variant="danger" loading={busy}>Turn off</Button><Button type="button" variant="ghost" onClick={() => setDisabling(false)}>Cancel</Button></div>
          </form>
        ) : (
          <div className="flex flex-wrap items-center gap-3 text-sm text-slate-600">
            <span>On since {s.enabled_at ? new Date(s.enabled_at).toLocaleDateString("en-IN") : "—"} · {s.backup_codes_left} backup codes left</span>
            <Button size="sm" variant="ghost" onClick={() => setDisabling(true)}>Turn off</Button>
          </div>
        )
      ) : (
        <form className="max-w-md space-y-4" onSubmit={(e) => { e.preventDefault(); start(); }}>
          <Field label="Confirm your password to start"><Input type="password" value={password} onChange={(e) => setPassword(e.target.value)} required autoComplete="current-password" /></Field>
          <ErrorBox error={error} />
          <Button loading={busy}><KeyRound className="h-4 w-4" />Set up two-step login</Button>
        </form>
      )}
    </Card>
  );
}

/** Ends every login of this account (lost phone, shared computer). */
export function SignOutEverywhereCard() {
  const { busy, error, run } = useSubmit();
  return (
    <Card title="Sign out of all devices" subtitle="Lost a phone or used a shared computer? This logs your account out everywhere, including here.">
      <ErrorBox error={error} />
      <Button variant="secondary" loading={busy} onClick={() => {
        if (!window.confirm("Log out of every phone and computer, including this one?")) return;
        run(async () => { await api("/auth/logout-all", { org: false, body: {} }); auth.clear(); window.location.href = "/login"; });
      }}><LogOut className="h-4 w-4" />Sign out everywhere</Button>
    </Card>
  );
}
