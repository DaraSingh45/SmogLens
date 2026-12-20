"use client";
import { AnimatePresence, motion } from "framer-motion";
import { AlertTriangle, Camera, CheckCircle2, Clock, ImagePlus, Languages, LocateFixed, MapPin, Sparkles, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { fmtGap, LIMITS, PhotoMeta, precheck, readMeta } from "@/lib/meta";

const BADGE: Record<string, string> = {
  ok: "bg-emerald-400/90 text-ink", partial: "bg-amber-300/90 text-ink", unverified: "bg-white/80 text-ink", excluded: "bg-red-500/90 text-white",
};

type Loc = { lat: number; lon: number } | null;

export default function Capture({ files, setFiles, metas, setMeta, loc, setLoc, lang, setLang, onAnalyze, coachHint }: {
  files: File[]; setFiles: (f: File[]) => void; metas: Map<File, PhotoMeta>; setMeta: (f: File, m: PhotoMeta) => void; loc: Loc; setLoc: (l: Loc) => void; lang: string; setLang: (l: string) => void;
  onAnalyze: () => void; coachHint?: string | null;
}) {
  const pick = useRef<HTMLInputElement>(null);
  const cam = useRef<HTMLInputElement>(null);
  const [drag, setDrag] = useState(false);
  const [locState, setLocState] = useState<"idle" | "asking" | "ok" | "denied">(loc ? "ok" : "idle");
  const urls = useRef<Map<File, string>>(new Map());
  const url = (f: File) => { if (!urls.current.has(f)) urls.current.set(f, URL.createObjectURL(f)); return urls.current.get(f)!; };

  const add = useCallback((list: FileList | null, origin: "camera" | "upload" = "upload") => {
    if (!list) return;
    const imgs = Array.from(list).filter((f) => f.type.startsWith("image/"));
    const next = [...files, ...imgs].slice(0, 6);
    setFiles(next);
    for (const f of imgs) if (next.includes(f)) readMeta(f, origin, loc).then((m) => setMeta(f, m)).catch(() => setMeta(f, { source: "none" }));
  }, [files, setFiles, setMeta, loc]);

  // Recomputed every render (cheap): always matches the current photo list exactly.
  const known = files.map((f) => metas.get(f));
  const pc = known.length > 0 && known.every(Boolean) ? precheck(known as PhotoMeta[]) : null;

  const locate = () => {
    if (!navigator.geolocation) return setLocState("denied");
    setLocState("asking");
    navigator.geolocation.getCurrentPosition(
      (p) => { setLoc({ lat: +p.coords.latitude.toFixed(5), lon: +p.coords.longitude.toFixed(5) }); setLocState("ok"); },
      () => setLocState("denied"), { enableHighAccuracy: true, timeout: 10000 });
  };
  useEffect(() => { if (!loc) locate(); /* eslint-disable-next-line */ }, []);

  return (
    <div className="glass relative overflow-hidden p-5 sm:p-7">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <p className="label">Step 1 · Capture</p>
          <h2 className="mt-1 font-display text-xl font-semibold">Add 1–6 outdoor photos</h2>
        </div>
        <div className="flex flex-wrap gap-2">
          <button onClick={() => setLang(lang === "en" ? "hi" : "en")} className="chip hover:bg-white/10"><Languages size={13} />{lang === "en" ? "English" : "हिन्दी"}</button>
          <button onClick={locate} className="chip hover:bg-white/10">
            {locState === "ok" && loc ? <><MapPin size={13} className="text-emerald-300" />{loc.lat.toFixed(3)}, {loc.lon.toFixed(3)}</> :
              locState === "asking" ? <><LocateFixed size={13} className="animate-spin" />Locating…</> :
                <><LocateFixed size={13} className="text-amber-300" />{locState === "denied" ? "Location off – tap to retry" : "Use my location"}</>}
          </button>
        </div>
      </div>

      <div
        onDragOver={(e) => { e.preventDefault(); setDrag(true); }} onDragLeave={() => setDrag(false)}
        onDrop={(e) => { e.preventDefault(); setDrag(false); add(e.dataTransfer.files); }}
        className={`mt-5 rounded-2xl border border-dashed p-4 transition ${drag ? "border-cyan-300/70 bg-cyan-300/5" : "border-white/15"}`}>
        {files.length === 0 ? (
          <div className="flex flex-col items-center gap-4 py-8 text-center">
            <motion.div animate={{ y: [0, -6, 0] }} transition={{ repeat: Infinity, duration: 4 }}
              className="grid h-16 w-16 place-items-center rounded-2xl bg-gradient-to-br from-cyan-300/20 to-violet-400/20 ring-1 ring-white/10">
              <ImagePlus className="text-cyan-200" />
            </motion.div>
            <p className="max-w-md text-sm text-white/60">Frame a long view (a road, skyline or tree line 200 m+ away). Different directions give a tighter estimate.</p>
            <div className="flex flex-wrap justify-center gap-2">
              <button onClick={() => cam.current?.click()} className="btn-ghost"><Camera size={16} />Take photo</button>
              <button onClick={() => pick.current?.click()} className="btn-ghost"><ImagePlus size={16} />Upload</button>
            </div>
          </div>
        ) : (
          <div className="grid grid-cols-3 gap-3 sm:grid-cols-6">
            <AnimatePresence>
              {files.map((f, i) => (
                <motion.div key={url(f)} layout initial={{ opacity: 0, scale: 0.85 }} animate={{ opacity: 1, scale: 1 }} exit={{ opacity: 0, scale: 0.8 }}
                  className="group relative aspect-square overflow-hidden rounded-xl ring-1 ring-white/10">
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img src={url(f)} alt={`photo ${i + 1}`} className="h-full w-full object-cover" />
                  <span className="absolute left-1.5 top-1.5 rounded-md bg-black/60 px-1.5 text-[10px] font-mono">{i + 1}</span>
                  {(() => {
                    const b = pc?.photos[i];
                    if (!b) return metas.get(f) ? null : <span className="absolute bottom-1.5 left-1.5 right-1.5 rounded-md bg-black/60 px-1.5 py-0.5 text-center text-[10px]">reading…</span>;
                    return (
                      <motion.span initial={{ opacity: 0, y: 4 }} animate={{ opacity: 1, y: 0 }} title={b.reason || "metadata verified"}
                        className={`absolute bottom-1.5 left-1.5 right-1.5 truncate rounded-md px-1.5 py-0.5 text-center text-[10px] font-semibold ${BADGE[b.status]}`}>
                        {b.status === "excluded" ? b.reason : b.label}
                      </motion.span>
                    );
                  })()}
                  <button onClick={() => setFiles(files.filter((x) => x !== f))} aria-label="remove"
                    className="absolute right-1.5 top-1.5 rounded-full bg-black/60 p-1 opacity-0 transition group-hover:opacity-100"><X size={12} /></button>
                </motion.div>
              ))}
            </AnimatePresence>
            {files.length < 6 && (
              <button onClick={() => pick.current?.click()} className="grid aspect-square place-items-center rounded-xl border border-dashed border-white/15 text-white/50 hover:border-cyan-300/50 hover:text-cyan-200">
                <ImagePlus size={20} />
              </button>
            )}
          </div>
        )}
        <input ref={pick} type="file" accept="image/*" multiple hidden onChange={(e) => { add(e.target.files, "upload"); e.target.value = ""; }} />
        <input ref={cam} type="file" accept="image/*" capture="environment" hidden onChange={(e) => { add(e.target.files, "camera"); e.target.value = ""; }} />
      </div>

      {pc && files.length > 0 && (
        <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="mt-3 flex flex-wrap items-center gap-2 text-xs">
          <span className={`chip ${pc.samePlace ? "text-emerald-200" : "text-red-200"}`}>
            {pc.samePlace ? <CheckCircle2 size={12} /> : <AlertTriangle size={12} />}
            {pc.samePlace ? `Same place${pc.spreadKm ? ` (within ${pc.spreadKm < 1 ? Math.round(pc.spreadKm * 1000) + " m" : pc.spreadKm.toFixed(1) + " km"})` : ""}` : `Spread over ${pc.spreadKm.toFixed(1)} km (limit ${LIMITS.placeKm} km)`}
          </span>
          <span className={`chip ${pc.sameTime ? "text-emerald-200" : "text-red-200"}`}>
            <Clock size={12} />{pc.sameTime ? `Same time${pc.spreadMin ? ` (${Math.round(pc.spreadMin)} min apart)` : ""}` : `${fmtGap(pc.spreadMin)} apart (limit ${LIMITS.timeMin} min)`}
          </span>
          {pc.photos.some((p) => p.status === "unverified") && (
            <span className="chip text-amber-200"><AlertTriangle size={12} />Some photos have no camera metadata: they count with a wider error band</span>
          )}
          {pc.photos.some((p) => p.status === "excluded") && (
            <span className="chip text-red-200"><X size={12} />Red photos will be excluded (taken at another place or time than the rest)</span>
          )}
          {pc.historicalDate && (
            <span className="chip text-sky-200"><Clock size={12} />Historical photos ({pc.historicalDate}): the estimate will describe that moment, using archived weather</span>
          )}
        </motion.div>
      )}

      <AnimatePresence>
        {coachHint && (
          <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }}
            className="mt-4 flex items-start gap-2 rounded-2xl border border-violet-300/20 bg-violet-400/10 px-4 py-3 text-sm text-violet-100">
            <Sparkles size={16} className="mt-0.5 shrink-0" /> <span><b>Capture Coach:</b> {coachHint}</span>
          </motion.div>
        )}
      </AnimatePresence>

      <div className="mt-5 flex flex-wrap items-center justify-between gap-3">
        <p className="text-xs text-white/40">{files.length}/6 photos · images are downscaled on your device · faces are never stored</p>
        <button disabled={!files.length} onClick={onAnalyze} className="btn-glow"><Sparkles size={18} />Analyze air</button>
      </div>
    </div>
  );
}
