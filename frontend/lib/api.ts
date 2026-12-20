import type { PhotoMeta } from "./meta";
const DEFAULT_API = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace(/\/$/, "");
export let API = DEFAULT_API;
let resolved: Promise<string> | null = null;

/** Optional /config.json ({"apiUrl": "..."}) lets one static build point at any API host. */
export function apiBase(): Promise<string> {
  if (!resolved) {
    resolved = fetch("/config.json", { cache: "no-store" })
      .then((r) => (r.ok ? r.json() : {}))
      .then((c: any) => { if (c?.apiUrl) API = String(c.apiUrl).replace(/\/$/, ""); return API; })
      .catch(() => API);
  }
  return resolved;
}

export type Scene = {
  outdoor: boolean; depth_quality: "good" | "medium" | "poor"; est_far_distance_m: number; lighting: string;
  obstructions: string[]; local_sources: string[]; fog_cues: string; haze_grade: string; edited_or_filtered: boolean;
  usable: boolean; retake_hint: string | null; scene_summary: string; by: "llm" | "heuristic";
};
export type Photo = {
  index: number; scene: Scene; usable: boolean; pm25: number; sigma: number; visibility_km: number; ms: number;
  physics: { beta_per_km: number; sigma_log: number; fit_r2: number; depth_range_m: [number, number]; depth_backend: string;
    mean_transmission: number; sky_fraction: number; valid_fraction: number; airlight: number[] };
  calibration: { pm25_physics: number; f_rh: number; method: string; beta_corrected_per_km: number };
  images: { original: string; heatmap: string; dehazed: string };
  exclusion?: string;
  estimators?: { name: string; label: string; pm25: number; sigma: number; weight: number; index?: number }[];
  metadata: { status: "ok" | "partial" | "unverified" | "excluded"; flags: string[]; exclude: string | null; taken_ms?: number;
    km_from_group?: number; minutes_from_group?: number; age_min?: number; make?: string; model?: string; source?: string };
};
export type MetaSummary = { verified: number; partial: number; unverified: number; excluded: number; time_spread_min: number;
  place_spread_km: number; same_place: boolean; same_time: boolean; historical: boolean; scene_age_h: number | null;
  limits: { place_km: number; time_min: number; live_window_h: number } };
export type Source = { pm25: number; sigma: number; label: string };
export type Analysis = {
  id: string; created_at: string; elapsed_ms: number; mode: "live" | "historical"; scene_time: string | null;
  location: { lat: number | null; lon: number | null; place: string | null };
  final: { pm25: number; low: number; high: number; sigma: number; aqi: number; category: string; color: string; visibility_km: number | null; fog_likely: boolean };
  photos: Photo[]; metadata: MetaSummary; sources: Record<string, Source>; weights: Record<string, number>;
  verdict: { verdict: string; reasons: string[]; confidence: string; by: string; rule_suggestion: string };
  coach: { done: boolean; message: string; next_step: string; tips: string[]; usable_photos: number };
  insight: { headline: string; why: string[]; guidance: string[]; best_window: string | null; confidence_note: string; by: string; sources?: string[]; dropped_claims?: number };
  context: { weather: Record<string, any> | null; model_pm25: number | null; stations: any[]; fires: any; sun: any; best_window: any; forecast: { time: string; pm25: number }[] };
  timeline: { agent: string; by: string; detail: string }[];
  llm: { provider: string; model: string };
  autocal?: { factor: number; n: number; learned_from_this_scan: boolean; raw_photo_pm25: number | null };
  learned_model?: { metrics: Record<string, any>; n_train: number } | null;
  insights?: {
    who_multiple: number; cigarettes_per_day: number; hour_equivalent: number; references: string[];
    mask: { level: string; text: string };
    activities?: { name: string; icon: string; level: "ok" | "limit" | "avoid"; note: string }[];
    trend?: { direction: string; change_pct: number; next_hours_pm25: number; peak: { time: string; pm25: number }; low: { time: string; pm25: number } } | null;
    comparisons: { label: string; pm25: number; kind: string }[];
  };
};
export type Reading = { id: string; ts: number; historical?: boolean; lat: number | null; lon: number | null; place: string; pm25: number; low: number; high: number; aqi: number; category: string; color: string; verdict: string; fog: boolean; thumb?: string };

export async function health() {
  const r = await fetch(`${await apiBase()}/api/health`, { cache: "no-store" });
  if (!r.ok) throw new Error("API offline");
  return r.json();
}

/** Downscale on-device before upload: faster, and keeps requests small. */
export async function downscale(file: File, maxSide = 1280, quality = 0.85): Promise<Blob> {
  const bmp = await createImageBitmap(file).catch(() => null);
  if (!bmp) return file;
  const s = Math.min(1, maxSide / Math.max(bmp.width, bmp.height));
  const c = document.createElement("canvas");
  c.width = Math.round(bmp.width * s); c.height = Math.round(bmp.height * s);
  c.getContext("2d")!.drawImage(bmp, 0, 0, c.width, c.height);
  return await new Promise((res) => c.toBlob((b) => res(b || file), "image/jpeg", quality));
}

export async function analyze(files: File[], loc: { lat: number; lon: number } | null, language: string,
  metas: (PhotoMeta | undefined)[] = []): Promise<Analysis> {
  const fd = new FormData();
  fd.append("meta", JSON.stringify({ tz_offset_min: -new Date().getTimezoneOffset(), photos: files.map((_, i) => metas[i] || {}) }));
  for (const [i, f] of files.entries()) fd.append("files", await downscale(f), `photo_${i}.jpg`);
  if (loc) { fd.append("lat", String(loc.lat)); fd.append("lon", String(loc.lon)); }
  fd.append("language", language);
  const r = await fetch(`${await apiBase()}/api/analyze`, { method: "POST", body: fd });
  if (!r.ok) {
    let msg = `Analysis failed (${r.status})`;
    try { msg = (await r.json()).detail || msg; } catch {}
    throw new Error(msg);
  }
  return r.json();
}

export async function readings(hours = 24 * 365 * 50): Promise<Reading[]> {
  const r = await fetch(`${await apiBase()}/api/readings?hours=${hours}`, { cache: "no-store" });
  return r.ok ? (await r.json()).readings : [];
}

export async function stats() {
  const r = await fetch(`${await apiBase()}/api/stats`, { cache: "no-store" });
  return r.ok ? r.json() : null;
}

export async function ask(question: string): Promise<{ answer: string; highlights: string[]; by: string }> {
  const r = await fetch(`${await apiBase()}/api/ask`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ question }) });
  if (!r.ok) throw new Error("Ask failed");
  return r.json();
}

export const media = (u?: string | null) => (!u ? "" : u.startsWith("http") ? u : `${API}${u}`);

export const CATS = [
  { name: "Good", max: 30, color: "#22c55e" }, { name: "Satisfactory", max: 60, color: "#a3e635" },
  { name: "Moderate", max: 90, color: "#facc15" }, { name: "Poor", max: 120, color: "#fb923c" },
  { name: "Very Poor", max: 250, color: "#ef4444" }, { name: "Severe", max: 500, color: "#a21caf" },
];
export const VERDICT_TEXT: Record<string, { title: string; tone: string }> = {
  CONSISTENT: { title: "All evidence agrees", tone: "#5eead4" },
  LOCAL_SOURCE: { title: "Local pollution source", tone: "#fb923c" },
  STATION_STALE: { title: "Station data is stale", tone: "#facc15" },
  FOG_DOMINANT: { title: "Fog is inflating the haze", tone: "#93c5fd" },
  PHOTO_UNRELIABLE: { title: "Photo conditions unreliable", tone: "#f87171" },
  MODEL_OUTDATED: { title: "Forecast model outdated", tone: "#c4b5fd" },
};
