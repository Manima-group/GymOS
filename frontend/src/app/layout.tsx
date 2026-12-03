import type { Metadata, Viewport } from "next";
import { Plus_Jakarta_Sans, Sora } from "next/font/google";
import { Toaster } from "@/components/toast";
import "./globals.css";

const jakarta = Plus_Jakarta_Sans({ subsets: ["latin"], variable: "--font-jakarta", display: "swap" });
const display = Sora({ subsets: ["latin"], variable: "--font-display-face", weight: ["600", "700", "800"], display: "swap" });

export const metadata: Metadata = {
  title: "Gym-OS — Gym management made simple",
  description: "Members, QR check-in, payments and reminders for gyms. Powered by Manima AI Tech Solutions.",
  manifest: "/manifest.webmanifest",
};

export const viewport: Viewport = { themeColor: "#0b1220", width: "device-width", initialScale: 1 };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${jakarta.variable} ${display.variable}`}>
      <body>
        {children}
        <Toaster />
      </body>
    </html>
  );
}
