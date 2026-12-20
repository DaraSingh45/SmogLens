"use client";
import { animate, motion, useMotionValue, useTransform } from "framer-motion";
import { Activity, Atom, Brain, Camera, ChevronDown, Clock, MapPinned, CloudFog, Droplets, Eye, Flame, Gauge as GaugeIcon, Layers, RotateCcw, ShieldCheck, Sparkles, Sun, Wind } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Analysis, CATS, Photo, VERDICT_TEXT } from "@/lib/api";
import InsightsPanel from "./InsightsPanel";

const fade = (d = 0) => ({ initial: { opacity: 0, y: 18 }, animate: { opacity: 1, y: 0 }, transition: { delay: d, duration: 0.55, ease: [0.22, 1, 0.36, 1] as [number, number, number, number] } });

function CountUp({ to, decimals = 0, duration = 1.6 }: { to: number; decimals?: number; duration?: number }) {
  const v = useMotionValue(0);
  const txt = useTransform(v, (x) => x.toFixed(decimals));
  useEffect(() => { const c = animate(v, to, { duration, ease: [0.16, 1, 0.3, 1] }); return c.stop; }, [to, v, duration]);
  return <motion.span>{txt}</motion.span>;
}

function Gauge({ a }: { a: Analysis }) {
  const f = a.final;
  const frac = Math.min(f.aqi / 500, 1);
  const R = 120, C = Math.PI * R; // half circle
  return (
    <div className="relative mx-auto w-full max-w-[360px]">
      <svg viewBox="0 0 300 175" className="w-full overflow-visible">
        <defs>
          <linearGradient id="g-aqi" x1="0" x2="1">
            {CATS.map((c, i) => <stop key={c.name} offset={`${(i / (CATS.length - 1)) * 100}%`} stopColor={c.color} />)}
          </linearGradient>
          <filter id="glow"><feGaussianBlur stdDeviation="6" result="b" /><feMerge><feMergeNode in="b" /><feMergeNode in="SourceGraphic" /></feMerge></filter>
        </defs>
        <path d={`M30 150 A${R} ${R} 0 0 1 270 150`} fill="none" stroke="rgba(255,255,255,0.07)" strokeWidth="18" strokeLinecap="round" />
        <motion.path d={`M30 150 A${R} ${R} 0 0 1 270 150`} fill="none" stroke="url(#g-aqi)" strokeWidth="18" strokeLinecap="round" filter="url(#glow)"
          strokeDasharray={C} initial={{ strokeDashoffset: C }} animate={{ strokeDashoffset: C * (1 - frac) }} transition={{ duration: 1.8, ease: [0.16, 1, 0.3, 1] }} />
        <motion.circle r="9" fill="#fff" initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: 1.6 }}
          cx={150 - R * Math.cos(Math.PI * frac)} cy={150 - R * Math.sin(Math.PI * frac)} style={{ filter: `drop-shadow(0 0 10px ${f.color})` }} />
      </svg>
      <div className="absolute inset-x-0 bottom-0 flex flex-col items-center">
        <span className="label">AQI (India)</span>
        <span className="font-display text-7xl font-bold leading-none tracking-tight" style={{ textShadow: `0 0 40px ${f.color}88` }}><CountUp to={f.aqi} /></span>
        <motion.span {...fade(1.2)} className="mt-2 rounded-full px-3 py-1 text-sm font-semibold text-ink" style={{ background: f.color }}>{f.category}</motion.span>
      </div>
    </div>
  );
}

function RangeBar({ a }: { a: Analysis }) {
  const max = Math.max(300, a.final.high * 1.15);
  const pos = (v: number) => `${Math.min(100, (v / max) * 100)}%`;
  return (
    <div className="mt-6">
      <div className="flex items-baseline justify-between">
        <span className="label">PM2.5 estimate</span>
        <span className="font-mono text-sm text-white/70"><span className="font-display text-2xl text-white"><CountUp to={a.final.pm25} /></span> µg/m³</span>
      </div>
      <div className="relative mt-3 h-2.5 rounded-full bg-gradient-to-r from-emerald-500/40 via-yellow-400/40 via-60% to-fuchsia-600/50">
        <motion.div initial={{ scaleX: 0 }} animate={{ scaleX: 1 }} transition={{ delay: 0.8, duration: 0.9 }} style={{ left: pos(a.final.low), width: `calc(${pos(a.final.high)} - ${pos(a.final.low)})`, transformOrigin: "left" }}
          className="absolute -top-1 h-4.5 h-[18px] rounded-full border border-white/40 bg-white/15 backdrop-blur" />
        <motion.div initial={{ left: "0%" }} animate={{ left: pos(a.final.pm25) }} transition={{ duration: 1.6, ease: [0.16, 1, 0.3, 1] }}
          className="absolute -top-2 h-6 w-1 -translate-x-1/2 rounded-full bg-white shadow-[0_0_14px_white]" />
      </div>
      <div className="mt-2 flex justify-between font-mono text-[11px] text-white/45"><span>likely {Math.round(a.final.low)}</span><span>to {Math.round(a.final.high)} µg/m³</span></div>
    </div>
  );
}

function Compare({ before, after }: { before: string; after: string }) {
  const [x, setX] = useState(50);
  const ref = useRef<HTMLDivElement>(null);
  const move = (clientX: number) => {
    const r = ref.current!.getBoundingClientRect();
    setX(Math.max(0, Math.min(100, ((clientX - r.left) / r.width) * 100)));
  };
  return (
    <div ref={ref} className="relative aspect-[4/3] w-full cursor-ew-resize select-none overflow-hidden rounded-2xl"
      onPointerMove={(e) => e.buttons && move(e.clientX)} onPointerDown={(e) => move(e.clientX)}>
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src={after} alt="clean air" className="absolute inset-0 h-full w-full object-cover" draggable={false} />
      <div className="absolute inset-0 overflow-hidden" style={{ clipPath: `inset(0 ${100 - x}% 0 0)` }}>
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src={before} alt="now" className="absolute inset-0 h-full w-full object-cover" draggable={false} />
      </div>
      <div className="absolute inset-y-0 w-0.5 bg-white shadow-[0_0_20px_white]" style={{ left: `${x}%` }}>
        <div className="absolute top-1/2 grid h-9 w-9 -translate-x-1/2 -translate-y-1/2 place-items-center rounded-full bg-white text-ink shadow-xl">⇆</div>
      </div>
      <span className="chip absolute left-3 top-3 bg-black/50">Now</span>
      <span className="chip absolute right-3 top-3 bg-black/50">With clean air</span>
    </div>
  );
}

function PhotoInspector({ photos }: { photos: Photo[] }) {
  const [sel, setSel] = useState(0);
  const [tab, setTab] = useState<"original" | "heatmap" | "clean">("heatmap");
  const p = photos[sel];
  const flags = [
    ...p.scene.obstructions.map((o) => ({ t: o.replace(/_/g, " "), c: "text-red-300" })),
    ...p.scene.local_sources.map((o) => ({ t: o.replace(/_/g, " "), c: "text-orange-300" })),
    ...(p.scene.fog_cues !== "none" ? [{ t: p.scene.fog_cues.replace(/_/g, " "), c: "text-sky-300" }] : []),
  ];
  return (
    <div className="glass p-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div><p className="label">Physics view</p><h3 className="font-display text-lg font-semibold">What the camera saw</h3></div>
        <div className="glass-strong flex p-1 text-xs">
          {([["original", "Original", Camera], ["heatmap", "Haze map", Layers], ["clean", "Clean air", Sparkles]] as const).map(([k, l, I]) => (
            <button key={k} onClick={() => setTab(k)} className={`relative flex items-center gap-1.5 rounded-xl px-3 py-1.5 ${tab === k ? "text-white" : "text-white/55"}`}>
              {tab === k && <motion.span layoutId="tab-pill" className="absolute inset-0 rounded-xl bg-white/10" />}<I size={13} className="relative" /><span className="relative">{l}</span>
            </button>
          ))}
        </div>
      </div>
      <div className="mt-4">
        {tab === "clean" ? <Compare before={p.images.original} after={p.images.dehazed} /> : (
          <motion.div key={tab + sel} initial={{ opacity: 0, scale: 1.02 }} animate={{ opacity: 1, scale: 1 }} className="relative aspect-[4/3] overflow-hidden rounded-2xl">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={tab === "heatmap" ? p.images.heatmap : p.images.original} alt="" className="h-full w-full object-cover" />
            {tab === "heatmap" && (
              <div className="absolute bottom-3 left-3 right-3 flex items-center gap-2 rounded-xl bg-black/55 px-3 py-2 text-[11px] backdrop-blur">
                <span>clear</span><span className="h-1.5 flex-1 rounded-full bg-gradient-to-r from-black via-fuchsia-700 via-50% to-yellow-200" /><span>dense haze</span>
              </div>
            )}
          </motion.div>
        )}
      </div>
      {photos.length > 1 && (
        <div className="mt-3 flex gap-2 overflow-x-auto pb-1">
          {photos.map((ph, i) => (
            <button key={i} onClick={() => setSel(i)} className={`relative h-14 w-20 shrink-0 overflow-hidden rounded-xl ring-2 transition ${i === sel ? "ring-cyan-300" : "ring-transparent opacity-60 hover:opacity-100"}`}>
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={ph.images.original} alt="" className="h-full w-full object-cover" />
              {!ph.usable && <span className="absolute inset-0 grid place-items-center bg-black/65 px-1 text-center text-[9px] leading-tight">{ph.exclusion ? "excluded" : "not used"}</span>}
            </button>
          ))}
        </div>
      )}
      <div className="mt-4 grid grid-cols-2 gap-2 text-xs sm:grid-cols-4">
        <Stat k="This photo" v={p.usable ? `${Math.round(p.pm25)} µg/m³` : "excluded"} />
        <Stat k="Extinction β" v={`${p.calibration.beta_corrected_per_km.toFixed(2)} /km`} />
        <Stat k="Visibility" v={`${p.visibility_km} km`} />
        <Stat k="Depth used" v={`${Math.round(p.physics.depth_range_m[0])}–${Math.round(p.physics.depth_range_m[1])} m`} />
      </div>
      <div className="mt-3 flex flex-wrap gap-1.5">
        <span className="chip"><Eye size={12} />{p.scene.by === "llm" ? "LLM scene check" : "heuristic check"}</span>
        <span className="chip">depth: {p.scene.depth_quality}</span>
        <span className="chip"><Sun size={12} />{p.scene.lighting.replace(/_/g, " ")}</span>
        {flags.map((f) => <span key={f.t} className={`chip ${f.c}`}>{f.t}</span>)}
      </div>
      {p.estimators && p.estimators.length > 0 && (
        <div className="mt-4 rounded-2xl border border-white/[0.07] bg-white/[0.025] p-3">
          <p className="text-[10px] uppercase tracking-wider text-white/40">How this photo was estimated · ensemble</p>
          <div className="mt-2 space-y-2">
            {p.estimators.map((e) => (
              <div key={e.name} className="text-xs">
                <div className="flex justify-between"><span className="text-white/75">{e.label}</span><span className="font-mono">{Math.round(e.pm25)} µg/m³ · {(e.weight * 100).toFixed(0)}%</span></div>
                <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-white/[0.06]">
                  <motion.div key={sel + e.name} initial={{ width: 0 }} animate={{ width: `${Math.max(3, e.weight * 100)}%` }} transition={{ duration: 0.7 }}
                    className="h-full rounded-full bg-gradient-to-r from-cyan-300 to-violet-400" />
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
      <MetaLine p={p} />
      {p.scene.scene_summary && <p className="mt-3 text-xs text-white/50">“{p.scene.scene_summary}”</p>}
    </div>
  );
}

function MetaLine({ p }: { p: Photo }) {
  const m = p.metadata;
  if (!m) return null;
  const tone = { ok: "text-emerald-200", partial: "text-amber-200", unverified: "text-white/70", excluded: "text-red-300" }[m.status];
  const txt = { ok: "metadata verified", partial: "partial metadata", unverified: "no camera metadata", excluded: "excluded" }[m.status];
  return (
    <div className="mt-2 flex flex-wrap gap-1.5 text-xs">
      <span className={`chip ${tone}`}><Clock size={12} />{txt}</span>
      {m.taken_ms && <span className="chip">{new Date(m.taken_ms).toLocaleString([], { hour: "2-digit", minute: "2-digit", day: "numeric", month: "short" })}</span>}
      {m.km_from_group != null && <span className="chip">{m.km_from_group < 1 ? `${Math.round(m.km_from_group * 1000)} m` : `${m.km_from_group} km`} from group</span>}
      {m.make && <span className="chip">{m.make} {m.model}</span>}
      {p.exclusion && <span className="chip text-red-300">{p.exclusion}</span>}
      {m.flags.filter((f) => !f.startsWith("no camera")).map((f) => <span key={f} className="chip text-amber-200">{f}</span>)}
    </div>
  );
}

const Stat = ({ k, v }: { k: string; v: string }) => (
  <div className="rounded-xl border border-white/[0.07] bg-white/[0.03] px-3 py-2"><p className="text-[10px] uppercase tracking-wider text-white/40">{k}</p><p className="mt-0.5 font-mono text-white/90">{v}</p></div>
);

const SRC_META: Record<string, { name: string; icon: any; color: string }> = {
  photos: { name: "Your photos", icon: Camera, color: "#5eead4" },
  model: { name: "CAMS model", icon: Activity, color: "#a78bfa" },
  station: { name: "Ground station", icon: GaugeIcon, color: "#facc15" },
  crowd: { name: "Nearby scans", icon: Layers, color: "#f0abfc" },
};

function Evidence({ a }: { a: Analysis }) {
  const v = VERDICT_TEXT[a.verdict.verdict] || VERDICT_TEXT.CONSISTENT;
  return (
    <div className="glass p-5">
      <p className="label">Evidence fusion</p>
      <h3 className="font-display text-lg font-semibold">Who said what, and how much we trust it</h3>
      {a.metadata && (
        <div className="mt-3 flex flex-wrap gap-1.5 text-xs">
          <span className={`chip ${a.metadata.same_place ? "text-emerald-200" : "text-red-200"}`}><MapPinned size={12} />{a.metadata.same_place ? "Same place" : "Different places"}{a.metadata.place_spread_km ? ` · ${a.metadata.place_spread_km} km` : ""}</span>
          <span className={`chip ${a.metadata.same_time ? "text-emerald-200" : "text-red-200"}`}><Clock size={12} />{a.metadata.same_time ? "Same time" : "Different times"}{a.metadata.time_spread_min ? ` · ${a.metadata.time_spread_min} min` : ""}</span>
          <span className="chip">{a.metadata.verified} verified · {a.metadata.partial + a.metadata.unverified} partial · {a.metadata.excluded} excluded</span>
        </div>
      )}
      <div className="mt-4 space-y-3">
        {Object.entries(a.sources).map(([k, s], i) => {
          const m = SRC_META[k] || { name: k, icon: Layers, color: "#fff" };
          const w = a.weights[k] || 0;
          return (
            <div key={k}>
              <div className="flex items-center justify-between text-sm">
                <span className="flex items-center gap-2"><m.icon size={14} style={{ color: m.color }} />{m.name}<span className="hidden text-xs text-white/40 sm:inline">· {s.label}</span></span>
                <span className="font-mono text-white/80">{Math.round(s.pm25)} <span className="text-white/40">µg/m³</span></span>
              </div>
              <div className="mt-1.5 h-2 overflow-hidden rounded-full bg-white/[0.06]">
                <motion.div initial={{ width: 0 }} animate={{ width: `${Math.max(3, w * 100)}%` }} transition={{ delay: 0.3 + i * 0.12, duration: 0.9 }}
                  className="h-full rounded-full" style={{ background: m.color, boxShadow: `0 0 12px ${m.color}` }} />
              </div>
              <p className="mt-1 text-right text-[10px] text-white/40">weight {(w * 100).toFixed(0)}%</p>
            </div>
          );
        })}
      </div>
      <motion.div {...fade(0.6)} className="mt-4 rounded-2xl border p-4" style={{ borderColor: v.tone + "44", background: v.tone + "12" }}>
        <div className="flex items-center gap-2 text-sm font-semibold" style={{ color: v.tone }}><ShieldCheck size={16} />Verifier: {v.title}
          <span className="ml-auto chip text-[10px]">{a.verdict.by === "llm" ? "LLM reasoning" : "rule engine"} · {a.verdict.confidence}</span></div>
        <ul className="mt-2 space-y-1 text-sm text-white/75">{a.verdict.reasons.map((r) => <li key={r}>• {r}</li>)}</ul>
      </motion.div>
    </div>
  );
}

function Forecast({ a }: { a: Analysis }) {
  const pts = a.context.forecast || [];
  if (pts.length < 4) return null;
  const W = 520, H = 120, max = Math.max(...pts.map((p) => p.pm25), 60);
  const xy = pts.map((p, i) => [(i / (pts.length - 1)) * W, H - (p.pm25 / max) * (H - 10) - 5]);
  const d = xy.map(([x, y], i) => `${i ? "L" : "M"}${x.toFixed(1)} ${y.toFixed(1)}`).join(" ");
  return (
    <div className="glass p-5">
      <div className="flex items-center justify-between"><div><p className="label">Next 48 h · CAMS forecast</p><h3 className="font-display text-lg font-semibold">When is the air cleaner?</h3></div>
        {a.context.best_window && <span className="chip text-emerald-200"><Clock size={12} />{a.context.best_window.start}–{a.context.best_window.end}</span>}</div>
      <svg viewBox={`0 0 ${W} ${H}`} className="mt-3 w-full">
        <defs><linearGradient id="fc" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stopColor="var(--aqi)" stopOpacity="0.45" /><stop offset="1" stopColor="var(--aqi)" stopOpacity="0" /></linearGradient></defs>
        <motion.path d={`${d} L${W} ${H} L0 ${H} Z`} fill="url(#fc)" initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: 0.6 }} />
        <motion.path d={d} fill="none" stroke="var(--aqi)" strokeWidth="2.5" initial={{ pathLength: 0 }} animate={{ pathLength: 1 }} transition={{ duration: 1.6 }} />
      </svg>
      <div className="flex justify-between font-mono text-[10px] text-white/40"><span>{pts[0].time.slice(11, 16)} now</span><span>+24 h</span><span>+48 h</span></div>
    </div>
  );
}

function Context({ a }: { a: Analysis }) {
  const w = a.context.weather;
  const items = [
    w && { i: Droplets, k: "Humidity", v: `${w.rh}%` }, w && { i: Wind, k: "Wind", v: `${w.wind_kmh} km/h` },
    w?.boundary_layer_m != null && { i: Layers, k: "Mixing layer", v: `${Math.round(w.boundary_layer_m)} m` },
    a.final.visibility_km != null && { i: Eye, k: "Visibility (photo)", v: `${a.final.visibility_km} km` },
    a.context.fires && { i: Flame, k: "Fires upwind 24h", v: `${a.context.fires.upwind ?? a.context.fires.total_400km}` },
    a.final.fog_likely && { i: CloudFog, k: "Fog", v: "likely" },
  ].filter(Boolean) as { i: any; k: string; v: string }[];
  if (!items.length) return null;
  return (
    <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
      {items.map((x, n) => (
        <motion.div key={x.k} {...fade(0.2 + n * 0.06)} className="rounded-2xl border border-white/[0.07] bg-white/[0.03] p-3">
          <x.i size={15} className="text-cyan-200" /><p className="mt-2 text-[10px] uppercase tracking-wider text-white/40">{x.k}</p><p className="font-mono text-sm">{x.v}</p>
        </motion.div>
      ))}
    </div>
  );
}

function Timeline({ a }: { a: Analysis }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="glass p-5">
      <button onClick={() => setOpen(!open)} className="flex w-full items-center justify-between">
        <span className="flex items-center gap-2 font-display font-semibold"><Atom size={16} className="text-violet-300" />Under the hood
          <span className="chip text-[10px]">{a.llm.provider} · {a.llm.model}</span><span className="chip text-[10px]">{(a.elapsed_ms / 1000).toFixed(1)} s</span>
          {a.learned_model ? <span className="chip text-[10px] text-emerald-200">trained model · {Math.round((a.learned_model.metrics?.within_one_category || 0) * 100)}% within 1 category</span> : <span className="chip text-[10px]">no trained model yet</span>}</span>
        <ChevronDown className={`transition ${open ? "rotate-180" : ""}`} size={18} />
      </button>
      <motion.div initial={false} animate={{ height: open ? "auto" : 0, opacity: open ? 1 : 0 }} className="overflow-hidden">
        <ol className="mt-4 space-y-2 border-l border-white/10 pl-4">
          {a.timeline.map((t) => (
            <li key={t.agent} className="relative text-sm"><span className="absolute -left-[21px] top-1.5 h-2 w-2 rounded-full bg-cyan-300 shadow-[0_0_8px_#5eead4]" />
              <b>{t.agent}</b> <span className="chip ml-1 text-[10px]">{t.by}</span> <span className="text-white/50">{t.detail}</span></li>
          ))}
        </ol>
        <div className="mt-4 grid gap-2 font-mono text-[11px] text-white/55 sm:grid-cols-2">
          {a.photos.map((p) => (
            <div key={p.index} className="rounded-xl bg-white/[0.03] p-3">photo {p.index + 1}: β_raw={p.physics.beta_per_km} R²={p.physics.fit_r2} σ={p.sigma} depth={p.physics.depth_backend} f(RH)={p.calibration.f_rh} cal={p.calibration.method}</div>
          ))}
        </div>
      </motion.div>
    </div>
  );
}

export default function Result({ a, onAddPhoto, onReset }: { a: Analysis; onAddPhoto: () => void; onReset: () => void }) {
  useEffect(() => { document.documentElement.style.setProperty("--aqi", a.final.color); }, [a.final.color]);
  const ins = a.insight;
  return (
    <div className="space-y-6">
      {a.mode === "historical" && (
        <motion.div {...fade()} className="flex items-start gap-3 rounded-3xl border border-sky-300/25 bg-sky-400/10 p-4 text-sm text-sky-100">
          <Clock size={18} className="mt-0.5 shrink-0" />
          <p><b>Historical scan.</b> These photos were taken {a.scene_time ? new Date(a.scene_time).toLocaleString([], { dateStyle: "medium", timeStyle: "short" }) : "earlier"}.
            The estimate describes that moment, using archived weather for that hour. Live stations, today&apos;s forecast and nearby scans were not used.</p>
        </motion.div>
      )}
      <div className="grid gap-6 lg:grid-cols-[1fr_1.15fr]">
        <motion.div {...fade()} className="glass relative overflow-hidden p-6">
          <div className="absolute -right-20 -top-20 h-60 w-60 rounded-full opacity-30 blur-3xl" style={{ background: a.final.color }} />
          <div className="flex items-center justify-between">
            <div><p className="label">{a.mode === "historical" && a.scene_time ? `Air on ${new Date(a.scene_time).toLocaleString([], { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" })}` : "Air right now"}</p><p className="mt-1 text-sm text-white/70">{a.location.place || "Location not shared"}</p></div>
            {a.final.fog_likely && <span className="chip text-sky-200"><CloudFog size={12} />fog + smog</span>}
          </div>
          <div className="mt-4"><Gauge a={a} /></div>
          <RangeBar a={a} />
          <div className="mt-5"><Context a={a} /></div>
        </motion.div>

        <motion.div {...fade(0.15)} className="glass p-6">
          <div className="flex items-center gap-2"><Brain size={16} className="text-violet-300" /><p className="label">Insight agent</p>
            <span className="chip ml-auto text-[10px]">{ins.by === "llm" ? "LLM · grounded" : "rules"}</span></div>
          <h2 className="mt-3 font-display text-2xl font-semibold leading-snug">{ins.headline}</h2>
          <p className="mt-4 text-xs uppercase tracking-wider text-white/40">Why</p>
          <ul className="mt-2 space-y-2">
            {ins.why.map((w, i) => <motion.li key={w} {...fade(0.4 + i * 0.1)} className="flex gap-2 text-sm text-white/80"><span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full" style={{ background: a.final.color }} />{w}</motion.li>)}
          </ul>
          <p className="mt-5 text-xs uppercase tracking-wider text-white/40">What to do</p>
          <ul className="mt-2 space-y-2">
            {ins.guidance.map((g, i) => <motion.li key={g} {...fade(0.7 + i * 0.1)} className="rounded-xl border border-white/[0.07] bg-white/[0.03] px-3 py-2 text-sm">{g}</motion.li>)}
          </ul>
          {ins.best_window && <p className="mt-4 flex items-center gap-2 text-sm text-emerald-200"><Clock size={14} />{ins.best_window}</p>}
          <p className="mt-3 text-xs text-white/45">{ins.confidence_note}{ins.sources?.length ? ` · Sources: ${ins.sources.join(", ")}` : ""}{ins.dropped_claims ? ` · ${ins.dropped_claims} unverified claim(s) removed by guardrail` : ""}</p>
        </motion.div>
      </div>

      {!a.coach.done && (
        <motion.div {...fade(0.3)} className="flex flex-wrap items-center gap-3 rounded-3xl border border-violet-300/20 bg-violet-400/10 p-4">
          <Sparkles className="text-violet-200" size={18} /><p className="flex-1 text-sm text-violet-100"><b>Capture Coach:</b> {a.coach.message}</p>
          <button onClick={onAddPhoto} className="btn-ghost"><Camera size={15} />Add photo</button>
        </motion.div>
      )}

      <InsightsPanel a={a} />

      <div className="grid gap-6 lg:grid-cols-[1.15fr_1fr]">
        <motion.div {...fade(0.25)}><PhotoInspector photos={a.photos} /></motion.div>
        <motion.div {...fade(0.35)} className="space-y-6"><Evidence a={a} /><Forecast a={a} /></motion.div>
      </div>
      <Timeline a={a} />
      <div className="flex justify-center gap-3"><button onClick={onReset} className="btn-ghost"><RotateCcw size={15} />New scan</button></div>
    </div>
  );
}
