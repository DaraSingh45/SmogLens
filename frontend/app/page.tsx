"use client";
import { AnimatePresence, motion } from "framer-motion";
import { AlertTriangle, Atom, Brain, ShieldCheck } from "lucide-react";
import { useState } from "react";
import Analyzing from "@/components/Analyzing";
import Capture from "@/components/Capture";
import Result from "@/components/Result";
import { analyze, Analysis } from "@/lib/api";
import type { PhotoMeta } from "@/lib/meta";

const WORDS = ["See", "the", "air."];

export default function Home() {
  const [files, setFiles] = useState<File[]>([]);
  const [metas, setMetas] = useState<Map<File, PhotoMeta>>(new Map());
  const setMeta = (f: File, m: PhotoMeta) => setMetas((prev) => new Map(prev).set(f, m));
  const [loc, setLoc] = useState<{ lat: number; lon: number } | null>(null);
  const [lang, setLang] = useState("en");
  const [stage, setStage] = useState<"capture" | "analyzing" | "result">("capture");
  const [res, setRes] = useState<Analysis | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const run = async () => {
    setErr(null); setStage("analyzing");
    window.scrollTo({ top: 0, behavior: "smooth" });
    try {
      const [r] = await Promise.all([analyze(files, loc, lang, files.map((f) => metas.get(f))), new Promise((ok) => setTimeout(ok, 2600))]);
      setRes(r as Analysis); setStage("result");
    } catch (e: any) {
      setErr(e?.message || "Something went wrong"); setStage("capture");
    }
  };

  return (
    <div>
      <AnimatePresence mode="wait">
        {stage === "capture" && (
          <motion.section key="cap" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0, y: -10 }}>
            <div className="py-10 text-center sm:py-16">
              <motion.span initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} className="chip mx-auto">
                <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-cyan-300" /> Winter smog season · physics + AI
              </motion.span>
              <h1 className="mt-6 font-display text-5xl font-bold tracking-tight sm:text-7xl">
                {WORDS.map((w, i) => (
                  <motion.span key={w} initial={{ opacity: 0, y: 30, filter: "blur(12px)" }} animate={{ opacity: 1, y: 0, filter: "blur(0px)" }}
                    transition={{ delay: 0.15 + i * 0.14, duration: 0.7, ease: [0.22, 1, 0.36, 1] }} className={`inline-block pr-4 ${i === 2 ? "text-gradient" : ""}`}>{w}</motion.span>
                ))}
              </h1>
              <motion.p initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: 0.7 }} className="mx-auto mt-5 max-w-2xl text-base text-white/60 sm:text-lg">
                Point your phone at any street, skyline or field. SmogLens measures the haze with optical physics, checks it against weather and stations, and tells you the PM2.5 on <i>your</i> street.
              </motion.p>
              <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: 0.9 }} className="mt-6 flex flex-wrap justify-center gap-2 text-xs">
                <span className="chip"><Atom size={12} />Atmospheric scattering model</span>
                <span className="chip"><Brain size={12} />LLM scene + reasoning agents</span>
                <span className="chip"><ShieldCheck size={12} />Fog-vs-smog correction</span>
              </motion.div>
            </div>
            {err && (
              <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="mb-4 flex items-center gap-2 rounded-2xl border border-red-400/30 bg-red-500/10 px-4 py-3 text-sm text-red-100">
                <AlertTriangle size={16} />{err}
              </motion.div>
            )}
            <Capture files={files} setFiles={setFiles} metas={metas} setMeta={setMeta} loc={loc} setLoc={setLoc} lang={lang} setLang={setLang} onAnalyze={run}
              coachHint={res && !res.coach.done ? res.coach.message : null} />
            <div className="mt-8 grid gap-4 sm:grid-cols-3">
              {[
                ["1 · Depth", "A depth map separates 'far away' from 'hazy', so any outdoor scene works, not just the sky."],
                ["2 · Physics", "Transmission t = e^(−βd). We solve for the extinction coefficient β and convert it to PM2.5 with humidity correction."],
                ["3 · Agents", "LLM agents vet the photo, resolve conflicts with stations and fog, and explain the result in plain language."],
              ].map(([t, d], i) => (
                <motion.div key={t} initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 1 + i * 0.1 }} className="glass p-5">
                  <p className="font-display font-semibold">{t}</p><p className="mt-1.5 text-sm text-white/55">{d}</p>
                </motion.div>
              ))}
            </div>
          </motion.section>
        )}
        {stage === "analyzing" && <motion.section key="an"><Analyzing files={files} /></motion.section>}
        {stage === "result" && res && (
          <motion.section key="res" initial={{ opacity: 0 }} animate={{ opacity: 1 }}>
            <Result a={res} onAddPhoto={() => setStage("capture")} onReset={() => { setFiles([]); setRes(null); setStage("capture"); document.documentElement.style.setProperty("--aqi", "#5eead4"); }} />
          </motion.section>
        )}
      </AnimatePresence>
    </div>
  );
}
