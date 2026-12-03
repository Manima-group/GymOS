import { Plus_Jakarta_Sans } from "next/font/google";
import { AdminShell } from "@/components/admin/shell";
import { SessionProvider } from "@/lib/session";
import "./admin.css";

const jakarta = Plus_Jakarta_Sans({ subsets: ["latin"], display: "swap", weight: ["400", "500", "600", "700", "800"] });

export const metadata = { title: "Manima control room · Gym-OS" };

export default function AdminLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className={`${jakarta.className} adm-root text-slate-900 antialiased`}>
      <SessionProvider require="admin"><AdminShell>{children}</AdminShell></SessionProvider>
    </div>
  );
}
