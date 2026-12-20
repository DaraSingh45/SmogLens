"use client";
import { motion } from "framer-motion";
import { Atom, Brain, CloudSun, Eye, GitMerge, ShieldCheck, Sparkles } from "lucide-react";
import { useEffect, useMemo, useState } from "react";

const STEPS = [
  { icon: Eye, name: "Scene Analyst", text: "Checking each photo: outdoor? depth? glass? smoke?" },
  { icon: Atom, name: "Physics Engine", text: "Depth map → transmission → extinction coefficient β" },
  { icon: CloudSun, name: "Context", text: "Humidity, wind, CAMS forecast, nearby stations" },
  { icon: ShieldCheck, name: "Reasoning Verifier", text: "Cross-checking photos vs stations vs fog" },
  { icon: GitMerge, name: "Bayesian Fusion", text: "Weighting every source by its uncertainty" },
  { icon: Brain, name: "Insight Agent", text: "Writing a grounded explanation" },
];

export default function Analyzing({ files }: { files: File[] }) {
  const [step, setStep] = useState(0);
  const urls = useMemo(() => files.map((f) => URL.createObjectURL(f)), [files]);
  useEffect(() => {
    const id = setInterval(() => setStep((s) => Math.min(s + 1, STEPS.length - 1)), 900);
    return () => clearInterval(id);
  }, []);
  return (
    <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} className="grid gap-6 lg:grid-cols-[1.3fr_1fr]">
      <div className="glass relative overflow-hidden p-4">
        <div className={`grid gap-3 ${urls.length > 1 ? "grid-cols-2" : "grid-cols-1"}`}>
          {urls.slice(0, 4).map((u, i) => (
            <div key={u} className="relative aspect-[4/3] overflow-hidden rounded-2xl ring-1 ring-white/10">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={u} alt="" className="h-full w-full object-cover opacity-80" />
              <div className="absolute inset-0 grid-bg opacity-60" />
              <div className="scanline absolute inset-x-0 top-0 animate-scan" style={{ animationDelay: `${i * 0.35}s` }} />
              <div className="absolute bottom-2 left-2 chip bg-black/50 font-mono">β fitting… {i + 1}</div>
            </div>
          ))}
        </div>
      </div>
      <div className="glass p-6">
        <p className="label">Agents at work</p>
        <h2 className="mt-1 font-display text-2xl font-semibold">Reading the air<span className="animate-pulse">…</span></h2>
        <ol className="mt-6 space-y-3">
          {STEPS.map((s, i) => {
            const state = i < step ? "done" : i === step ? "active" : "todo";
            return (
              <motion.li key={s.name} initial={{ opacity: 0, x: 12 }} animate={{ opacity: state === "todo" ? 0.35 : 1, x: 0 }} transition={{ delay: i * 0.06 }}
                className="flex items-start gap-3">
                <span className={`mt-0.5 grid h-8 w-8 shrink-0 place-items-center rounded-xl ring-1 ${state === "done" ? "bg-emerald-400/15 text-emerald-300 ring-emerald-300/30" : state === "active" ? "bg-cyan-300/15 text-cyan-200 ring-cyan-300/40 shadow-[0_0_20px_-4px_#5eead4]" : "bg-white/5 text-white/40 ring-white/10"}`}>
                  {state === "active" ? <Sparkles size={15} className="animate-spin [animation-duration:2.5s]" /> : <s.icon size={15} />}
                </span>
                <div>
                  <p className="text-sm font-medium">{s.name}</p>
                  <p className="text-xs text-white/50">{s.text}</p>
                </div>
              </motion.li>
            );
          })}
        </ol>
      </div>
    </motion.div>
  );
}
