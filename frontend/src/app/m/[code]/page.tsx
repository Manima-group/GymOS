"use client";
import { useParams } from "next/navigation";
import { MemberHome } from "@/components/member-home";
import { normalizeGymCode } from "@/lib/api";

/** One gym's member app, e.g. /m/POWERFIT. A white-label gym shows its own brand here and installs as its own app. */
export default function GymMemberApp() {
  const { code } = useParams<{ code: string }>();
  return <MemberHome gymCode={normalizeGymCode(code ?? "")} />;
}
