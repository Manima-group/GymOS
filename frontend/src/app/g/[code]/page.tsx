"use client";
import { useParams } from "next/navigation";
import { StaffLogin } from "@/components/staff-login";
import { normalizeGymCode } from "@/lib/api";

/** The gym's own staff login link, e.g. /g/POWERFIT (printed on staff cards). A white-label gym shows its own
 * full-screen login here, and staff can add it to their phone's home screen as the gym's app. */
export default function GymLoginLink() {
  const { code } = useParams<{ code: string }>();
  return <StaffLogin fixedCode={normalizeGymCode(code ?? "")} />;
}
