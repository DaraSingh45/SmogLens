"use client";
import { motion } from "framer-motion";
import { Baby, Bike, Cigarette, Footprints, HardHat, HeartPulse, Hourglass, ShieldAlert, TrendingDown, TrendingUp, Minus, AppWindow, Scale } from "lucide-react";
import { Analysis } from "@/lib/api";

const ICON: Record<string, any> = { walk: Footprints, run: Bike, kids: Baby, work: HardHat, window: AppWindow, heart: HeartPulse };
const LEVEL = {
  ok: { label: "Go", cls: "bg-emerald-400/15 text-emerald-200 ring-emerald-300/30" },
  limit: { label: "Limit", cls: "bg-amber-400/15 text-amber-200 ring-amber-300/30" },
  avoid: { label: "Avoid", cls: "bg-red-500/15 text-red-200 ring-red-400/30" },
} as const;
const fade = (d = 0) => ({ initial: { opacity: 0, y: 14 }, animate: { opacity: 1, y: 0 }, transition: { delay: d, duration: 0.5 } });

export default function InsightsPanel({ a }: { a: Analysis }) {
  const ins = a.insights;
  if (!ins) return null;
  const hist = a.mode === "historical";
  const maxC = Math.max(...ins.comparisons.map((c) => c.pm25), 60);
  const KIND: Record<string, string> = { you: a.final.color, station: "#facc15", model: "#a78bfa", history: "#f0abfc", who: "#34d399" };
  const tr = ins.trend;
  return (
    <div className="grid gap-6 lg:grid-cols-[1.15fr_1fr]">
      <motion.div {...fade(0.1)} className="glass p-5">
        <p className="label">Health impact{hist ? " · at that moment" : ""}</p>
        <h3 className="font-display text-lg font-semibold">What this air means for your body</h3>
        <div className="mt-4 grid grid-cols-3 gap-3">
          {[
            { icon: Scale, v: `${ins.who_multiple}×`, k: "the WHO 24-h safe limit" },
            { icon: Cigarette, v: `≈ ${ins.cigarettes_per_day}`, k: "cigarettes / day equivalent" },
            { icon: Hourglass, v: `${ins.hour_equivalent} h`, k: "of WHO-safe air in 1 h outside" },
          ].map((t, i) => (
            <motion.div key={t.k} {...fade(0.2 + i * 0.08)} className="rounded-2xl border border-white/[0.07] bg-white/[0.03] p-3">
              <t.icon size={16} style={{ color: a.final.color }} />
              <p className="mt-2 font-display text-2xl font-bold">{t.v}</p>
              <p className="text-[11px] leading-tight text-white/50">{t.k}</p>
            </motion.div>
          ))}
        </div>
        <div className="mt-4 flex items-start gap-2 rounded-2xl border border-white/[0.07] bg-white/[0.03] p-3 text-sm">
          <ShieldAlert size={16} className="mt-0.5 shrink-0" style={{ color: a.final.color }} />
          <p><b className="capitalize">Mask: {ins.mask.level}.</b> <span className="text-white/70">{ins.mask.text}</span></p>
        </div>
        {ins.activities && (
          <>
            <p className="mt-5 text-xs uppercase tracking-wider text-white/40">Activity guide</p>
            <div className="mt-2 grid gap-2 sm:grid-cols-2">
              {ins.activities.map((x, i) => {
                const I = ICON[x.icon] || Footprints; const L = LEVEL[x.level];
                return (
                  <motion.div key={x.name} {...fade(0.3 + i * 0.05)} className="flex items-start gap-3 rounded-2xl border border-white/[0.06] bg-white/[0.025] p-3">
                    <I size={18} className="mt-0.5 shrink-0 text-white/70" />
                    <div className="min-w-0 flex-1"><p className="text-sm font-medium">{x.name}</p><p className="text-xs text-white/50">{x.note}</p></div>
                    <span className={`shrink-0 rounded-full px-2.5 py-0.5 text-[11px] font-semibold ring-1 ${L.cls}`}>{L.label}</span>
                  </motion.div>
                );
              })}
            </div>
          </>
        )}
        <p className="mt-3 text-[10px] text-white/35">{ins.references.join(" · ")}. General information, not medical advice.</p>
      </motion.div>

      <motion.div {...fade(0.2)} className="glass p-5">
        <p className="label">Context</p>
        <h3 className="font-display text-lg font-semibold">How this compares</h3>
        <div className="mt-4 space-y-3">
          {ins.comparisons.map((c, i) => (
            <div key={c.label}>
              <div className="flex justify-between text-sm"><span className={c.kind === "you" ? "font-semibold" : "text-white/75"}>{c.label}</span>
                <span className="font-mono">{Math.round(c.pm25)} <span className="text-white/40">µg/m³</span></span></div>
              <div className="mt-1 h-2.5 overflow-hidden rounded-full bg-white/[0.06]">
                <motion.div initial={{ width: 0 }} animate={{ width: `${Math.max(2, (c.pm25 / maxC) * 100)}%` }} transition={{ delay: 0.3 + i * 0.1, duration: 0.9 }}
                  className="h-full rounded-full" style={{ background: KIND[c.kind], boxShadow: c.kind === "you" ? `0 0 14px ${KIND[c.kind]}` : undefined }} />
              </div>
            </div>
          ))}
        </div>
        {tr && (
          <motion.div {...fade(0.6)} className="mt-5 rounded-2xl border border-white/[0.07] bg-white/[0.03] p-4">
            <div className="flex items-center gap-2 text-sm font-semibold">
              {tr.direction === "improving" ? <TrendingDown size={16} className="text-emerald-300" /> : tr.direction === "worsening" ? <TrendingUp size={16} className="text-red-300" /> : <Minus size={16} className="text-white/60" />}
              Next few hours: <span className="capitalize">{tr.direction}</span>
              <span className="text-white/50">({tr.change_pct > 0 ? "+" : ""}{tr.change_pct}%)</span>
            </div>
            <p className="mt-1 text-xs text-white/55">Forecast peak {Math.round(tr.peak.pm25)} µg/m³ at {tr.peak.time} · cleanest {Math.round(tr.low.pm25)} µg/m³ at {tr.low.time}</p>
          </motion.div>
        )}
        {a.autocal && (
          <p className="mt-4 text-xs text-white/50">
            {a.autocal.n ? `Photo estimate auto-calibrated ×${a.autocal.factor} from ${a.autocal.n} station-matched scan(s).` : "Auto-calibration: learns from scans made near a ground station (add an OpenAQ key)."}
            {a.autocal.learned_from_this_scan ? " This scan added a calibration point." : ""}
          </p>
        )}
      </motion.div>
    </div>
  );
}
