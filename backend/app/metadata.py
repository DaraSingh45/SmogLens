"""Photo metadata checks: were all photos taken at the same place, around the same time, recently,
unedited, and not duplicates of each other?

Metadata sources (most trusted first):
  1. EXIF read on the server from the uploaded bytes (only present if the client sent originals).
  2. EXIF read in the browser from the ORIGINAL file before it is downscaled (canvas re-encoding
     strips EXIF), sent as JSON in the `meta` form field.
Photos without metadata (screenshots, WhatsApp forwards, privacy-stripped uploads) are marked
"unverified": allowed with a wider error band, or rejected when STRICT_METADATA=1.
"""
from __future__ import annotations

import io
import json
import math
import time
from datetime import datetime, timedelta, timezone

import cv2
import numpy as np

from .config import _env

MAX_SPREAD_KM = float(_env("MAX_SPREAD_KM", "1.5"))           # photos must be within this of each other
MAX_TIME_SPREAD_MIN = float(_env("MAX_TIME_SPREAD_MIN", "60"))  # ... and taken within this window
LIVE_WINDOW_H = float(_env("LIVE_WINDOW_H", _env("MAX_PHOTO_AGE_H", "3")))  # older scenes use historical mode (archived weather, no live stations)
DEVICE_MAX_KM = float(_env("DEVICE_MAX_KM", "3"))              # photo GPS vs phone's current location
STRICT_METADATA = _env("STRICT_METADATA", "0") == "1"

EDITORS = ("photoshop", "lightroom", "snapseed", "picsart", "vsco", "gimp", "canva", "facetune", "meitu", "remini", "pixlr")


def _km(a, b, c, d) -> float:
    R = 6371.0
    p1, p2 = math.radians(a), math.radians(c)
    h = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(d - b) / 2) ** 2
    return 2 * R * math.asin(math.sqrt(min(1.0, h)))


def server_exif(data: bytes, tz_offset_min: int | None) -> dict:
    """EXIF from the uploaded bytes (empty if the browser already stripped it)."""
    out: dict = {}
    try:
        from PIL import Image

        ex = Image.open(io.BytesIO(data)).getexif()
        if not ex:
            return out
        sub = ex.get_ifd(0x8769)
        dt = sub.get(36867) or ex.get(306)
        off = sub.get(36881)  # OffsetTimeOriginal "+05:30"
        if dt:
            naive = datetime.strptime(str(dt)[:19], "%Y:%m:%d %H:%M:%S")
            if off and len(str(off)) >= 6:
                sign = 1 if str(off)[0] == "+" else -1
                hh, mm = int(str(off)[1:3]), int(str(off)[4:6])
                tz = timezone(sign * timedelta(hours=hh, minutes=mm))
            else:
                tz = timezone(timedelta(minutes=tz_offset_min if tz_offset_min is not None else 330))
            out["taken_ms"] = int(naive.replace(tzinfo=tz).timestamp() * 1000)
        gps = ex.get_ifd(0x8825)
        if gps and 2 in gps and 4 in gps:
            conv = lambda v: float(v[0]) + float(v[1]) / 60 + float(v[2]) / 3600  # noqa: E731
            lat, lon = conv(gps[2]), conv(gps[4])
            out["lat"] = -lat if gps.get(1) == "S" else lat
            out["lon"] = -lon if gps.get(3) == "W" else lon
        out["make"], out["model"], out["software"] = ex.get(271), ex.get(272), ex.get(305)
        out["source"] = "server-exif"
    except Exception:
        pass
    return {k: v for k, v in out.items() if v is not None}


def parse_client_meta(raw: str | None, n: int) -> tuple[list[dict], dict]:
    """`meta` form field: {"tz_offset_min": 330, "photos": [{taken_ms, lat, lon, make, model, software}]}"""
    empty = [{} for _ in range(n)]
    if not raw:
        return empty, {}
    try:
        j = json.loads(raw)
        photos = j.get("photos") or []
        out = []
        for i in range(n):
            m = photos[i] if i < len(photos) and isinstance(photos[i], dict) else {}
            clean = {}
            for k in ("taken_ms", "lat", "lon"):
                if isinstance(m.get(k), (int, float)) and math.isfinite(m[k]):
                    clean[k] = m[k]
            for k in ("make", "model", "software"):
                if isinstance(m.get(k), str):
                    clean[k] = m[k][:60]
            if not (-90 <= clean.get("lat", 0) <= 90 and -180 <= clean.get("lon", 0) <= 180):
                clean.pop("lat", None), clean.pop("lon", None)
            if clean:
                clean["source"] = "client-exif"
            out.append(clean)
        return out, {"tz_offset_min": j.get("tz_offset_min")}
    except Exception:
        return empty, {}


def dhash(img_bgr: np.ndarray) -> int:
    g = cv2.resize(cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY), (9, 8), interpolation=cv2.INTER_AREA)
    bits = (g[:, 1:] > g[:, :-1]).flatten()
    return int("".join("1" if b else "0" for b in bits), 2)


def check(metas: list[dict], hashes: list[int] | None, device: tuple[float, float] | None, now_ms: int | None = None) -> dict:
    """Returns per-photo verdicts + a summary. Exclusion reasons are human-readable."""
    now_ms = now_ms or int(time.time() * 1000)
    n = len(metas)
    per = [{"index": i, "status": "ok", "flags": [], "exclude": None, **{k: metas[i].get(k) for k in ("taken_ms", "lat", "lon", "make", "model", "source")}} for i in range(n)]

    # duplicates (same or near-identical image uploaded twice would fake a tighter error band)
    for i in range(n if hashes else 0):
        for j in range(i):
            if per[j]["exclude"] is None and bin(hashes[i] ^ hashes[j]).count("1") <= 4:
                per[i]["exclude"] = f"duplicate of photo {j + 1}"

    # edited
    for i, m in enumerate(metas):
        sw = (m.get("software") or "").lower()
        if any(e in sw for e in EDITORS):
            per[i]["flags"].append(f"edited with {m['software']}")
            per[i]["edited"] = True

    # time: reference = median capture time; also must be recent
    times = [(i, m["taken_ms"]) for i, m in enumerate(metas) if m.get("taken_ms")]
    ref_t = sorted(t for _, t in times)[len(times) // 2] if times else None
    for i, t in times:
        if t > now_ms + 10 * 60_000:
            per[i]["flags"].append("timestamp in the future")
        age_h = (now_ms - t) / 3_600_000
        per[i]["age_min"] = round(max(age_h, 0) * 60)
        if age_h > LIVE_WINDOW_H:
            per[i]["historical"] = True
        dmin = abs(t - ref_t) / 60_000
        per[i]["minutes_from_group"] = round(dmin)
        if dmin > MAX_TIME_SPREAD_MIN and per[i]["exclude"] is None:
            gap = f"{round(dmin)} min" if dmin < 120 else f"{round(dmin / 60)} h" if dmin < 2880 else f"{round(dmin / 1440)} days" if dmin < 525600 else f"{dmin / 525600:.1f} years"
            per[i]["exclude"] = f"taken {gap} apart from the other photos"

    # place: reference = median GPS of photos (robust to one outlier), else device location
    pts = [(i, m["lat"], m["lon"]) for i, m in enumerate(metas) if m.get("lat") is not None and m.get("lon") is not None]
    if pts:
        ref = (float(np.median([p[1] for p in pts])), float(np.median([p[2] for p in pts])))
    else:
        ref = device
    for i, la, lo in pts:
        d = _km(la, lo, ref[0], ref[1])
        per[i]["km_from_group"] = round(d, 2)
        if d > MAX_SPREAD_KM and per[i]["exclude"] is None:
            per[i]["exclude"] = f"taken {d:.1f} km away from the other photos"
        if device:
            dd = _km(la, lo, device[0], device[1])
            per[i]["km_from_device"] = round(dd, 2)
            if dd > DEVICE_MAX_KM:
                per[i]["flags"].append(f"{dd:.1f} km from your current location")

    for p in per:
        has_t, has_g = p.get("taken_ms") is not None, p.get("lat") is not None
        if p["exclude"]:
            p["status"] = "excluded"
        elif not has_t and not has_g:
            p["status"] = "unverified"
            p["flags"].append("no camera metadata (screenshot or forwarded image?)")
            if STRICT_METADATA:
                p["exclude"], p["status"] = "no camera metadata (strict mode)", "excluded"
        elif not (has_t and has_g):
            p["status"] = "partial"
            p["flags"].append("no GPS in photo" if not has_g else "no capture time in photo")

    kept = [p for p in per if not p["exclude"]]
    kt = [p["taken_ms"] for p in kept if p.get("taken_ms")]
    kg = [(p["lat"], p["lon"]) for p in kept if p.get("lat") is not None]
    spread_km = max((_km(a[0], a[1], b[0], b[1]) for a in kg for b in kg), default=0.0)
    summary = {
        "verified": sum(p["status"] == "ok" for p in per), "partial": sum(p["status"] == "partial" for p in per),
        "unverified": sum(p["status"] == "unverified" for p in per), "excluded": sum(p["status"] == "excluded" for p in per),
        "time_spread_min": round((max(kt) - min(kt)) / 60_000) if len(kt) > 1 else 0,
        "place_spread_km": round(spread_km, 2),
        "same_place": len(kg) < 2 or spread_km <= MAX_SPREAD_KM,
        "same_time": len(kt) < 2 or (max(kt) - min(kt)) / 60_000 <= MAX_TIME_SPREAD_MIN,
        "scene_time_ms": int(np.median(kt)) if kt else None,
        "scene_location": (float(np.median([g[0] for g in kg])), float(np.median([g[1] for g in kg]))) if kg else None,
        "historical": bool(kt) and (now_ms - int(np.median(kt))) / 3_600_000 > LIVE_WINDOW_H,
        "scene_age_h": round((now_ms - int(np.median(kt))) / 3_600_000, 1) if kt else None,
        "limits": {"place_km": MAX_SPREAD_KM, "time_min": MAX_TIME_SPREAD_MIN, "live_window_h": LIVE_WINDOW_H},
    }
    return {"photos": per, "summary": summary}
