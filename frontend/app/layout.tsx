import type { Metadata, Viewport } from "next";
import "./globals.css";
import "leaflet/dist/leaflet.css";
import HazeBackground from "@/components/HazeBackground";
import Nav from "@/components/Nav";

export const metadata: Metadata = {
  title: "SmogLens · See the air",
  description: "Estimate PM2.5 and AQI from any outdoor photo using haze physics, machine learning and AI agents.",
  manifest: "/manifest.webmanifest",
  icons: { icon: "/icon.svg" },
};
export const viewport: Viewport = { themeColor: "#04060c", width: "device-width", initialScale: 1 };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <head>
        <link rel="preconnect" href="https://fonts.googleapis.com" />
        <link rel="preconnect" href="https://fonts.gstatic.com" crossOrigin="" />
        <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600&family=JetBrains+Mono:wght@400;500&family=Space+Grotesk:wght@500;600;700&display=swap" rel="stylesheet" />
      </head>
      <body className="min-h-screen">
        <HazeBackground />
        <Nav />
        <main className="mx-auto max-w-6xl px-4 pb-24 pt-6">{children}</main>
        <footer className="pb-8 text-center text-xs text-white/35">
          SmogLens estimates PM2.5 from photos; it is not a certified monitor.
        </footer>
      </body>
    </html>
  );
}
