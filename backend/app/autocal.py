"""Self-calibration from station-matched scans.

Every LIVE scan with a fresh ground station (<= 6 km, <= 2 h old) yields a labelled pair:
    r = ln(station_pm25 / photo_pm25_uncorrected)
The correction applied to future photo estimates is a shrunk mean of recent r values,
    c = sum(r) / (n + 2)        (n small -> stays near 0; grows as evidence accumulates)
so the photo estimator adapts to the local camera/climate/haze type without manual training.
"""
from __future__ import annotations

import json
import math
import threading
import time

from .config import settings

_lock = threading.Lock()
MAX_PAIRS = 60
WINDOW_DAYS = 60


def _path():
    p = settings.data_dir / "autocal.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def _load() -> list[dict]:
    p = _path()
    try:
        return json.loads(p.read_text()) if p.is_file() else []
    except Exception:
        return []


def _save(pairs: list[dict]) -> None:
    _path().write_text(json.dumps(pairs))


def correction() -> dict:
    cut = time.time() - WINDOW_DAYS * 86400
    pairs = [p for p in _load() if p["ts"] >= cut][-MAX_PAIRS:]
    if not pairs:
        return {"factor": 1.0, "log": 0.0, "n": 0}
    c = sum(p["r"] for p in pairs) / (len(pairs) + 2)
    c = max(-1.5, min(1.5, c))
    return {"factor": round(math.exp(c), 3), "log": round(c, 3), "n": len(pairs)}


def add_pair(photo_pm: float, station: dict, verdict: str) -> bool:
    if verdict in ("FOG_DOMINANT", "LOCAL_SOURCE", "STATION_STALE"):
        return False
    if station.get("distance_km", 99) > 6 or (station.get("age_hours") or 0) > 2 or photo_pm <= 0:
        return False
    r = math.log(max(station["pm25"], 1) / max(photo_pm, 1))
    with _lock:
        pairs = _load()
        pairs.append({"ts": time.time(), "r": round(r, 4), "photo": photo_pm, "station": station["pm25"]})
        _save(pairs[-MAX_PAIRS:])
    return True
