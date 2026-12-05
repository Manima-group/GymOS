import { gymManifest } from "@/lib/gym-meta";

export async function GET(_req: Request, { params }: { params: Promise<{ code: string }> }) {
  return gymManifest((await params).code, "member");
}
