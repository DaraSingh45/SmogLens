"use client";
import dynamic from "next/dynamic";
import { motion } from "framer-motion";
import { RefreshCw } from "lucide-react";
import { useEffect, useState } from "react";
import { CATS, readings as fetchReadings, Reading, stats as fetchStats } from "@/lib/api";

const LiveMap = dynamic(() => import("@/components/LiveMap"), { ssr: false, loading: () => <div className="h-full w-full animate-pulse rounded-3xl bg-white/5" /> });

export default function MapPage() {
  const [rows, setRows] = useState<Reading[]>([]);
  const [st, setSt] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [range, setRange] = useState<"week" | "all">("all");
  const load = () => { setLoading(true); Promise.all([fetchReadings(), fetchStats()]).then(([r, s]) => { setRows(r); setSt(s); }).finally(() => setLoading(false)); };
  useEffect(() => { load(); const id = setInterval(load, 30000); return () => clearInterval(id); }, []);
  const shown = range === "all" ? rows : rows.filter((r) => r.ts * 1000 >= Date.now() - 7 * 864e5);
  const mapped = shown.filter((r) => r.lat != null);
  return (
    <div className="grid gap-6 lg:grid-cols-[1fr_320px]">
      <motion.div initial={{ opacity: 0, scale: 0.98 }} animate={{ opacity: 1, scale: 1 }} className="glass h-[70vh] overflow-hidden p-1.5">
        <LiveMap readings={mapped} />
      </motion.div>
      <motion.aside initial={{ opacity: 0, x: 20 }} animate={{ opacity: 1, x: 0 }} className="space-y-4">
        <div className="glass p-5">
          <div className="flex items-center justify-between"><p className="label">Crowd smog map</p>
            <div className="flex items-center gap-2">
              <div className="glass-strong flex p-0.5 text-[11px]">
                {(["week", "all"] as const).map((k) => (
                  <button key={k} onClick={() => setRange(k)} className={`rounded-lg px-2 py-1 ${range === k ? "bg-white/15 text-white" : "text-white/50"}`}>{k === "week" ? "7 days" : "All time"}</button>
                ))}
              </div>
              <button onClick={load} className="text-white/50 hover:text-white"><RefreshCw size={15} className={loading ? "animate-spin" : ""} /></button>
            </div></div>
          <p className="mt-3 font-display text-4xl font-bold">{shown.length}</p>
          <p className="text-sm text-white/50">scans · {mapped.length} on the map{shown.length - mapped.length ? ` · ${shown.length - mapped.length} without location` : ""}</p>
          {st?.count ? (<>
            <p className="mt-4 font-display text-2xl">{st.mean_pm25} <span className="text-sm text-white/50">µg/m³ average</span></p>
            <p className="mt-1 text-sm text-white/50">{Math.round((st.fog_share || 0) * 100)}% of scans flagged fog</p>
          </>) : <p className="mt-4 text-sm text-white/50">No scans yet. Every scan with location adds a live point here.</p>}
        </div>
        {shown.length > 0 && (
          <div className="glass p-5">
            <p className="label">Category mix</p>
            <div className="mt-3 flex h-3 overflow-hidden rounded-full">
              {CATS.map((c) => {
                const n = shown.filter((r) => r.category === c.name).length;
                return n ? <motion.div key={c.name} title={`${c.name}: ${n}`} initial={{ width: 0 }} animate={{ width: `${(n / shown.length) * 100}%` }} transition={{ duration: 0.8 }} style={{ background: c.color }} /> : null;
              })}
            </div>
            <div className="mt-2 flex flex-wrap gap-x-3 gap-y-1 text-[11px] text-white/55">
              {CATS.map((c) => { const n = shown.filter((r) => r.category === c.name).length; return n ? <span key={c.name}><span className="mr-1 inline-block h-2 w-2 rounded-full" style={{ background: c.color }} />{c.name} {n}</span> : null; })}
            </div>
            {st?.all_time?.avg_pm25_by_local_hour && Object.keys(st.all_time.avg_pm25_by_local_hour).length > 1 && (
              <>
                <p className="label mt-5">Average by hour of day</p>
                <div className="mt-2 flex h-16 items-end gap-[3px]">
                  {Array.from({ length: 24 }, (_, h) => {
                    const v = st.all_time.avg_pm25_by_local_hour[h]; const mx = Math.max(...Object.values(st.all_time.avg_pm25_by_local_hour as Record<string, number>));
                    return <motion.div key={h} title={v ? `${h}:00 · ${v} µg/m³` : `${h}:00 · no scans`} initial={{ height: 0 }} animate={{ height: v ? `${(v / mx) * 100}%` : "6%" }} transition={{ delay: h * 0.02 }}
                      className={`flex-1 rounded-t ${v ? "bg-gradient-to-t from-violet-400/60 to-cyan-300" : "bg-white/10"}`} />;
                  })}
                </div>
                <div className="flex justify-between font-mono text-[10px] text-white/35"><span>0h</span><span>12h</span><span>23h</span></div>
              </>
            )}
          </div>
        )}
        <div className="glass max-h-[45vh] overflow-y-auto p-3">
          {[...shown].sort((a, b) => b.ts - a.ts).slice(0, 30).map((r, i) => (
            <motion.div key={r.id} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: i * 0.03 }}
              className="flex items-center gap-3 rounded-2xl px-3 py-2.5 hover:bg-white/5">
              <span className="h-3 w-3 shrink-0 rounded-full" style={{ background: r.color, boxShadow: `0 0 10px ${r.color}` }} />
              <div className="min-w-0 flex-1"><p className="truncate text-sm">{r.place || (r.lat != null ? `${r.lat.toFixed(3)}, ${r.lon!.toFixed(3)}` : "Unknown location")}</p>
                <p className="text-[11px] text-white/40">{new Date(r.ts * 1000).toLocaleString()}{r.historical ? " · historical" : ""}</p></div>
              <span className="font-mono text-sm">{Math.round(r.pm25)}</span>
            </motion.div>
          ))}
        </div>
      </motion.aside>
    </div>
  );
}
