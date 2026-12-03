"use client";
import { useParams, useRouter } from "next/navigation";
import { useEffect } from "react";
import { normalizeGymCode } from "@/lib/api";

/** Short staff login link for a gym, e.g. /g/POWERFIT (printed on staff cards; a subdomain can point here later). */
export default function GymLoginLink() {
  const { code } = useParams<{ code: string }>();
  const router = useRouter();
  useEffect(() => { router.replace(`/login?gym=${encodeURIComponent(normalizeGymCode(code ?? ""))}`); }, [code, router]);
  return null;
}
