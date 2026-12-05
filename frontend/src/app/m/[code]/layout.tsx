import type { Metadata } from "next";
import { gymMetadata } from "@/lib/gym-meta";

export async function generateMetadata({ params }: { params: Promise<{ code: string }> }): Promise<Metadata> {
  return gymMetadata((await params).code, "member");
}

export default function Layout({ children }: { children: React.ReactNode }) {
  return children;
}
