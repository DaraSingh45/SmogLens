"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { motion } from "framer-motion";
import { Camera, Map, MessageCircleQuestion } from "lucide-react";
import { useEffect, useState } from "react";
import { health } from "@/lib/api";

const items = [
  { href: "/", label: "Scan", icon: Camera },
  { href: "/map/", label: "Map", icon: Map },
  { href: "/ask/", label: "Ask", icon: MessageCircleQuestion },
];

export default function Nav() {
  const path = usePathname();
  const [h, setH] = useState<any>(null);
  const [down, setDown] = useState(false);
  useEffect(() => { health().then(setH).catch(() => setDown(true)); }, []);
  const norm = (p: string) => (p.endsWith("/") ? p : p + "/");
  return (
    <header className="sticky top-0 z-40 px-4 pt-4">
      <div className="mx-auto flex max-w-6xl items-center justify-between gap-3">
        <Link href="/" className="group flex items-center gap-2.5">
          <span className="relative grid h-9 w-9 place-items-center rounded-xl bg-gradient-to-br from-cyan-300 to-violet-400 shadow-[0_0_30px_-5px_rgba(167,139,250,0.8)]">
            <span className="h-3.5 w-3.5 rounded-full border-2 border-ink" />
            <span className="absolute inset-0 rounded-xl ring-1 ring-white/30" />
          </span>
          <span className="font-display text-lg font-semibold tracking-tight">Smog<span className="text-gradient">Lens</span></span>
        </Link>
        <nav className="glass-strong flex items-center gap-1 p-1">
          {items.map(({ href, label, icon: Icon }) => {
            const active = norm(path) === href;
            return (
              <Link key={href} href={href} className="relative rounded-2xl px-3.5 py-2 text-sm sm:px-4">
                {active && <motion.span layoutId="nav-pill" className="absolute inset-0 rounded-2xl bg-white/10 ring-1 ring-white/15" transition={{ type: "spring", stiffness: 400, damping: 32 }} />}
                <span className={`relative flex items-center gap-2 ${active ? "text-white" : "text-white/60 hover:text-white/90"}`}>
                  <Icon size={16} /> <span className="hidden sm:inline">{label}</span>
                </span>
              </Link>
            );
          })}
        </nav>
        <div className="chip hidden md:inline-flex" title={h ? `${h.llm.provider} · ${h.llm.model}` : ""}>
          <span className={`h-2 w-2 rounded-full ${down ? "bg-red-400" : h ? "bg-emerald-400 shadow-[0_0_10px_#34d399]" : "bg-white/30"}`} />
          {down ? "API offline" : h ? `${h.llm.provider === "mock" ? "rules mode" : h.llm.provider} · ${h.depth_backend === "depth-anything-v2" ? "DepthAnything" : "geo-depth"}` : "connecting"}
        </div>
      </div>
    </header>
  );
}
