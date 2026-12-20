"use client";
import { AnimatePresence, motion } from "framer-motion";
import { Brain, Send } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { ask } from "@/lib/api";

type Msg = { role: "user" | "ai"; text: string; highlights?: string[]; by?: string };
const SUGGEST = ["Where is the air worst this week?", "What time of day is pollution highest?", "How many scans showed fog?", "Which area is cleanest?"];

export default function AskPage() {
  const [msgs, setMsgs] = useState<Msg[]>([{ role: "ai", text: "Ask me anything about the crowd-sourced smog readings. I answer only from the data on the map." }]);
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => { end.current?.scrollIntoView({ behavior: "smooth" }); }, [msgs]);
  const send = async (text: string) => {
    if (!text.trim() || busy) return;
    setMsgs((m) => [...m, { role: "user", text }]); setQ(""); setBusy(true);
    try { const r = await ask(text); setMsgs((m) => [...m, { role: "ai", text: r.answer, highlights: r.highlights, by: r.by }]); }
    catch { setMsgs((m) => [...m, { role: "ai", text: "I couldn't reach the SmogLens API." }]); }
    finally { setBusy(false); }
  };
  return (
    <div className="mx-auto max-w-3xl">
      <div className="py-8 text-center"><p className="label">Ask the map</p><h1 className="mt-2 font-display text-4xl font-bold">Talk to your city&apos;s <span className="text-gradient">air data</span></h1></div>
      <div className="glass flex h-[62vh] flex-col p-4">
        <div className="flex-1 space-y-3 overflow-y-auto pr-1">
          <AnimatePresence initial={false}>
            {msgs.map((m, i) => (
              <motion.div key={i} initial={{ opacity: 0, y: 10, scale: 0.98 }} animate={{ opacity: 1, y: 0, scale: 1 }} className={`flex ${m.role === "user" ? "justify-end" : ""}`}>
                <div className={`max-w-[85%] rounded-2xl px-4 py-3 text-sm ${m.role === "user" ? "bg-gradient-to-br from-cyan-300/25 to-violet-400/25 ring-1 ring-white/10" : "bg-white/[0.05] ring-1 ring-white/[0.07]"}`}>
                  {m.role === "ai" && <p className="mb-1 flex items-center gap-1.5 text-[11px] text-violet-200"><Brain size={12} />SmogLens{m.by ? ` · ${m.by === "llm" ? "LLM" : "rules"}` : ""}</p>}
                  <p className="leading-relaxed">{m.text}</p>
                  {m.highlights?.length ? <ul className="mt-2 space-y-1 text-white/70">{m.highlights.map((h) => <li key={h}>• {h}</li>)}</ul> : null}
                </div>
              </motion.div>
            ))}
          </AnimatePresence>
          {busy && <div className="flex gap-1 px-2">{[0, 1, 2].map((i) => <motion.span key={i} className="h-2 w-2 rounded-full bg-cyan-300" animate={{ opacity: [0.2, 1, 0.2] }} transition={{ repeat: Infinity, duration: 1, delay: i * 0.15 }} />)}</div>}
          <div ref={end} />
        </div>
        <div className="mt-3 flex flex-wrap gap-2">{SUGGEST.map((s) => <button key={s} onClick={() => send(s)} className="chip hover:bg-white/10">{s}</button>)}</div>
        <form onSubmit={(e) => { e.preventDefault(); send(q); }} className="mt-3 flex gap-2">
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Ask about readings, places, times…"
            className="flex-1 rounded-2xl border border-white/10 bg-white/[0.04] px-4 py-3 text-sm outline-none placeholder:text-white/35 focus:border-cyan-300/50" />
          <button className="btn-glow px-4" disabled={busy || !q.trim()} aria-label="send"><Send size={17} /></button>
        </form>
      </div>
    </div>
  );
}
