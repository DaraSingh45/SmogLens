/** Read camera metadata from the ORIGINAL file (before downscaling strips EXIF) and pre-check
 *  that photos belong to one place and one moment. The server repeats these checks authoritatively. */
export type PhotoMeta = {
  taken_ms?: number; lat?: number; lon?: number; make?: string; model?: string; software?: string;
  source: "exif" | "camera-capture" | "none";
};

export const LIMITS = { placeKm: 1.5, timeMin: 60, liveWindowH: 3 };

export async function readMeta(file: File, origin: "camera" | "upload", device: { lat: number; lon: number } | null): Promise<PhotoMeta> {
  const m: PhotoMeta = { source: "none" };
  try {
    const exifr = (await import("exifr")).default;
    const e: any = await exifr.parse(file, { tiff: true, exif: true, gps: true, ifd1: false, interop: false, xmp: false, icc: false, iptc: false });
    if (e) {
      const dt: Date | undefined = e.DateTimeOriginal || e.CreateDate || e.ModifyDate;
      if (dt instanceof Date && !isNaN(+dt)) m.taken_ms = +dt;
      if (typeof e.latitude === "number" && typeof e.longitude === "number") { m.lat = e.latitude; m.lon = e.longitude; }
      if (e.Make) m.make = String(e.Make); if (e.Model) m.model = String(e.Model); if (e.Software) m.software = String(e.Software);
      if (m.taken_ms || m.lat != null) m.source = "exif";
    }
  } catch { /* no EXIF */ }
  // A photo captured live from the in-app camera button was taken here and now by this device.
  if (origin === "camera" && Date.now() - file.lastModified < 10 * 60_000) {
    if (!m.taken_ms) m.taken_ms = file.lastModified;
    if (m.lat == null && device) { m.lat = device.lat; m.lon = device.lon; }
    if (m.source === "none") m.source = "camera-capture";
  }
  return m;
}

const km = (a: number, b: number, c: number, d: number) => {
  const R = 6371, r = Math.PI / 180;
  const h = Math.sin(((c - a) * r) / 2) ** 2 + Math.cos(a * r) * Math.cos(c * r) * Math.sin(((d - b) * r) / 2) ** 2;
  return 2 * R * Math.asin(Math.sqrt(Math.min(1, h)));
};
export const fmtGap = (min: number) =>
  min < 120 ? `${Math.round(min)} min` : min < 2880 ? `${Math.round(min / 60)} h` : min < 525600 ? `${Math.round(min / 1440)} days` : `${(min / 525600).toFixed(1)} years`;
const median = (xs: number[]) => [...xs].sort((a, b) => a - b)[Math.floor(xs.length / 2)];

export type PreCheck = { status: "ok" | "partial" | "unverified" | "excluded"; reason?: string; label: string; historical?: boolean };

export function precheck(metas: PhotoMeta[]): { photos: PreCheck[]; samePlace: boolean; sameTime: boolean; spreadKm: number; spreadMin: number; historicalDate: string | null } {
  const now = Date.now();
  const ts = metas.map((m) => m.taken_ms).filter((x): x is number => !!x);
  const gs = metas.filter((m) => m.lat != null) as Required<Pick<PhotoMeta, "lat" | "lon">>[];
  const refT = ts.length ? median(ts) : null;
  const refG = gs.length ? [median(gs.map((g) => g.lat)), median(gs.map((g) => g.lon))] : null;
  const photos = metas.map((m): PreCheck => {
    const old = !!m.taken_ms && (now - m.taken_ms) / 3.6e6 > LIMITS.liveWindowH;
    const time = m.taken_ms ? (old ? new Date(m.taken_ms).toLocaleString([], { day: "numeric", month: "short", year: "2-digit", hour: "2-digit", minute: "2-digit" })
      : new Date(m.taken_ms).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })) : null;
    if (m.taken_ms && refT && Math.abs(m.taken_ms - refT) / 6e4 > LIMITS.timeMin) return { status: "excluded", reason: `${fmtGap(Math.abs(m.taken_ms - refT) / 6e4)} apart`, label: time! };
    if (m.lat != null && refG) {
      const d = km(m.lat, m.lon!, refG[0], refG[1]);
      if (d > LIMITS.placeKm) return { status: "excluded", reason: `${d.toFixed(1)} km away`, label: time || "far" };
    }
    if (m.taken_ms && m.lat != null) return { status: "ok", label: time!, historical: old };
    if (m.taken_ms || m.lat != null) return { status: "partial", reason: m.lat == null ? "no GPS" : "no time", label: time || "GPS only", historical: old };
    return { status: "unverified", reason: "no metadata", label: "no metadata" };
  });
  const keep = metas.filter((_, i) => photos[i].status !== "excluded");
  const kg = keep.filter((m) => m.lat != null) as Required<Pick<PhotoMeta, "lat" | "lon">>[];
  const kt = keep.map((m) => m.taken_ms).filter((x): x is number => !!x);
  const spreadKm = kg.length > 1 ? Math.max(...kg.flatMap((a) => kg.map((b) => km(a.lat, a.lon, b.lat, b.lon)))) : 0;
  const spreadMin = kt.length > 1 ? (Math.max(...kt) - Math.min(...kt)) / 6e4 : 0;
  const _unusedSpreadKm = gs.length > 1 ? Math.max(...gs.flatMap((a) => gs.map((b) => km(a.lat, a.lon, b.lat, b.lon)))) : 0;
  void _unusedSpreadKm;
  const keptTimes = kt.length ? median(kt) : null;
  const historicalDate = keptTimes && (now - keptTimes) / 3.6e6 > LIMITS.liveWindowH
    ? new Date(keptTimes).toLocaleString([], { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" }) : null;
  return { historicalDate, photos, samePlace: spreadKm <= LIMITS.placeKm, sameTime: spreadMin <= LIMITS.timeMin, spreadKm, spreadMin };
}
