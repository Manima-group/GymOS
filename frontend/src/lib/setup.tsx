"use client";
import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { api } from "./api";
import { useSession } from "./session";

export type SetupStep = { key: string; title: string; description: string; required: boolean; done: boolean; href: string };
export type Setup = {
  live: boolean; went_live_at: string | null; steps: SetupStep[]; done: number; total: number;
  required_done: number; required_total: number; can_go_live: boolean; missing: string[];
};

type Ctx = { setup: Setup | null; reload: () => Promise<Setup | null>; setSetup: (s: Setup) => void };
const SetupCtx = createContext<Ctx>({ setup: null, reload: async () => null, setSetup: () => {} });

/** Loads the gym's setup progress once and shares it with the sidebar, the dashboard and the wizard. */
export function SetupProvider({ children }: { children: ReactNode }) {
  const { org } = useSession();
  const [setup, setSetup] = useState<Setup | null>(null);
  const reload = useCallback(async () => {
    try { const s = await api<Setup>("/setup"); setSetup(s); return s; } catch { return null; }
  }, []);
  useEffect(() => { if (org) reload(); }, [org, reload]);
  return <SetupCtx.Provider value={{ setup, reload, setSetup }}>{children}</SetupCtx.Provider>;
}

export const useSetup = () => useContext(SetupCtx);
