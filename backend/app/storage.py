"""Reading storage: JSON file + ./data/images (DATA_DIR)."""
from __future__ import annotations

import json
import math
import threading
import time
from collections import defaultdict
from pathlib import Path

from .config import settings

_lock = threading.Lock()


def _dist_km(a, b, c, d):
    R = 6371.0
    p1, p2 = math.radians(a), math.radians(c)
    h = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(d - b) / 2) ** 2
    return 2 * R * math.asin(math.sqrt(h))


class LocalStore:
    def __init__(self):
        self.dir = settings.data_dir
        (self.dir / "images").mkdir(parents=True, exist_ok=True)
        self.file = self.dir / "readings.json"

    def _load(self) -> list[dict]:
        if not self.file.is_file():
            return []
        try:
            return json.loads(self.file.read_text())
        except Exception:
            return []

    def save_image(self, key: str, data: bytes) -> str:
        (self.dir / "images" / key).write_bytes(data)
        return f"/media/{key}"

    def put(self, rec: dict) -> None:
        with _lock:
            rows = self._load()
            rows.append(rec)
            self.file.write_text(json.dumps(rows[-5000:]))

    def recent(self, hours: float = 72) -> list[dict]:
        cut = time.time() - hours * 3600
        return [r for r in self._load() if r.get("ts", 0) >= cut]

    def media_path(self, key: str) -> Path:
        return self.dir / "images" / key


_store = None


def get_store():
    global _store
    if _store is None:
        _store = LocalStore()
    return _store


def crowd_near(lat: float | None, lon: float | None, radius_km: float = 2.5, hours: float = 3) -> dict | None:
    if lat is None or lon is None:
        return None
    rows = [r for r in get_store().recent(hours) if r.get("lat") is not None and _dist_km(lat, lon, r["lat"], r["lon"]) <= radius_km]
    if len(rows) < 2:
        return None
    vals = sorted(r["pm25"] for r in rows)
    med = vals[len(vals) // 2]
    return {"pm25": med, "n": len(rows), "sigma": max(0.3, 0.55 / math.sqrt(len(rows)) + 0.2)}


def _summ(rows: list[dict]) -> dict:
    if not rows:
        return {"count": 0}
    by_place = defaultdict(list)
    by_hour = defaultdict(list)
    for r in rows:
        by_place[r.get("place") or "Unknown location"].append(r["pm25"])
        by_hour[time.localtime(r["ts"]).tm_hour].append(r["pm25"])
    places = sorted(({"place": p, "avg_pm25": round(sum(v) / len(v), 1), "scans": len(v)} for p, v in by_place.items()),
                    key=lambda x: x["avg_pm25"])
    hours_avg = {h: round(sum(v) / len(v), 1) for h, v in sorted(by_hour.items())}
    cats = defaultdict(int)
    for r in rows:
        cats[r.get("category", "?")] += 1
    return {
        "count": len(rows),
        "mean_pm25": round(sum(r["pm25"] for r in rows) / len(rows), 1),
        "max_pm25": max(r["pm25"] for r in rows), "min_pm25": min(r["pm25"] for r in rows),
        "worst_place": places[-1], "cleanest_place": places[0], "places": places[-15:],
        "avg_pm25_by_local_hour": hours_avg,
        "worst_hour": max(hours_avg, key=hours_avg.get) if hours_avg else None,
        "scans_by_category": dict(cats),
        "fog_scans": sum(1 for r in rows if r.get("fog")),
        "verdicts": {v: sum(1 for r in rows if r.get("verdict") == v) for v in {r.get("verdict") for r in rows}},
    }


def stats(hours: float | None = None) -> dict:
    """All-time stats plus a last-7-days slice, and the latest scans (Ask-the-Map grounding)."""
    rows = get_store().recent(24 * 365 * 100)  # everything
    now = time.time()
    week = [r for r in rows if r.get("ts", 0) >= now - 7 * 86400]
    latest = sorted(rows, key=lambda r: r.get("scanned_at", r.get("ts", 0)), reverse=True)[:12]
    out = {
        "all_time": _summ(rows),
        "last_7_days": _summ(week),
        "historical_scans": sum(1 for r in rows if r.get("historical")),
        "scans_without_location": sum(1 for r in rows if r.get("lat") is None),
        "latest_scans": [{"place": r.get("place") or "Unknown location", "pm25": r["pm25"], "category": r.get("category"),
                          "photo_time": time.strftime("%Y-%m-%d %H:%M", time.localtime(r["ts"])),
                          "historical": bool(r.get("historical")), "fog": bool(r.get("fog"))} for r in latest],
        "note": "photo_time is when the photos were taken; historical scans describe past moments.",
    }
    # backwards-compatible top-level fields used by the map page
    a = out["all_time"]
    out.update({"count": a["count"], "mean_pm25": a.get("mean_pm25"),
                "fog_share": round(a["fog_scans"] / a["count"], 2) if a["count"] else 0,
                "worst": {"place": a["worst_place"]["place"], "pm25": a["worst_place"]["avg_pm25"]} if a["count"] else None,
                "best": {"place": a["cleanest_place"]["place"], "pm25": a["cleanest_place"]["avg_pm25"]} if a["count"] else None,
                "worst_hour": a.get("worst_hour")})
    return out
