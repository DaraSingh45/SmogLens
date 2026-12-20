"use client";
import { useEffect, useRef } from "react";

/** Drifting smog particles + aurora glow. Tint follows the CSS var --aqi (set after a scan). */
export default function HazeBackground() {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const c = ref.current!;
    const ctx = c.getContext("2d")!;
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let w = 0, h = 0, raf = 0;
    const dpr = Math.min(window.devicePixelRatio || 1, 1.5);
    const N = window.innerWidth < 700 ? 40 : 80;
    const ps = Array.from({ length: N }, () => ({
      x: Math.random(), y: Math.random(), r: 30 + Math.random() * 120, vx: (Math.random() - 0.5) * 0.00012,
      vy: -0.00004 - Math.random() * 0.00008, a: 0.02 + Math.random() * 0.05,
    }));
    const resize = () => {
      w = c.width = window.innerWidth * dpr; h = c.height = window.innerHeight * dpr;
      c.style.width = window.innerWidth + "px"; c.style.height = window.innerHeight + "px";
    };
    resize();
    window.addEventListener("resize", resize);
    const hexToRgb = (hex: string) => {
      const m = hex.trim().replace("#", "");
      const n = parseInt(m.length === 3 ? m.split("").map((x) => x + x).join("") : m, 16);
      return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
    };
    const draw = () => {
      const tint = hexToRgb(getComputedStyle(document.documentElement).getPropertyValue("--aqi") || "#5eead4");
      ctx.clearRect(0, 0, w, h);
      for (const p of ps) {
        p.x += p.vx; p.y += p.vy;
        if (p.y < -0.2) { p.y = 1.2; p.x = Math.random(); }
        if (p.x < -0.2) p.x = 1.2; if (p.x > 1.2) p.x = -0.2;
        const g = ctx.createRadialGradient(p.x * w, p.y * h, 0, p.x * w, p.y * h, p.r * dpr);
        g.addColorStop(0, `rgba(${tint[0]},${tint[1]},${tint[2]},${p.a})`);
        g.addColorStop(1, "rgba(0,0,0,0)");
        ctx.fillStyle = g;
        ctx.beginPath(); ctx.arc(p.x * w, p.y * h, p.r * dpr, 0, Math.PI * 2); ctx.fill();
      }
      if (!reduce) raf = requestAnimationFrame(draw);
    };
    draw();
    return () => { cancelAnimationFrame(raf); window.removeEventListener("resize", resize); };
  }, []);
  return (
    <div aria-hidden className="pointer-events-none fixed inset-0 -z-10 overflow-hidden">
      <div className="absolute inset-0 grid-bg" />
      <div className="absolute -top-40 left-1/2 h-[520px] w-[900px] -translate-x-1/2 rounded-full opacity-40 blur-[120px] transition-colors duration-1000"
        style={{ background: "radial-gradient(closest-side, var(--aqi), transparent)" }} />
      <div className="absolute bottom-[-200px] right-[-100px] h-[420px] w-[620px] rounded-full bg-violet-500/20 blur-[120px]" />
      <canvas ref={ref} className="absolute inset-0" />
      <div className="absolute inset-0 bg-[radial-gradient(ellipse_at_center,transparent_40%,rgba(4,6,12,0.85))]" />
    </div>
  );
}
