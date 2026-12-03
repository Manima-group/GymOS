"use client";
import { SignOutEverywhereCard, TwoStepCard } from "@/components/security";

export default function AdminSecurity() {
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold">Your account security</h1>
        <p className="mt-1 text-slate-500">A Manima admin login can open every gym, so it needs two-step login. In production the console stays locked until it is on.</p>
      </div>
      <TwoStepCard />
      <SignOutEverywhereCard />
    </div>
  );
}
