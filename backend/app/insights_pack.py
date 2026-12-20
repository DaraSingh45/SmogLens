"""Deterministic, source-backed insight pack shown next to every scan.
All numbers are computed here from the final estimate (no LLM numbers).

References:
  WHO Global Air Quality Guidelines (2021): 24-hour PM2.5 guideline 15 ug/m3, annual 5 ug/m3.
  Berkeley Earth rule of thumb: breathing 22 ug/m3 PM2.5 for a day ~ smoking one cigarette.
"""
from __future__ import annotations

from datetime import datetime

WHO_24H = 15.0
CIG_UGM3 = 22.0

ACTIVITIES = [
    # name, icon, thresholds (ok_max, limit_max) in ug/m3; above limit_max -> avoid
    ("Walk / commute", "walk", 60, 250),
    ("Run or cycle", "run", 30, 90),
    ("Kids playing outside", "kids", 60, 90),
    ("Outdoor work", "work", 90, 250),
    ("Open windows", "window", 60, 120),
    ("Elderly / heart or lung patients outdoors", "heart", 30, 90),
]
NOTES = {
    "walk": {"ok": "Fine for everyone.", "limit": "Keep it short, avoid busy roads; N95 if long.", "avoid": "Postpone if you can; wear an N95 if you must go."},
    "run": {"ok": "Good conditions for exercise.", "limit": "Go easy and short, or move it indoors.", "avoid": "Exercise indoors today."},
    "kids": {"ok": "Outdoor play is fine.", "limit": "Limit to short play; skip if a child has asthma.", "avoid": "Keep play indoors."},
    "work": {"ok": "Normal work is fine.", "limit": "Wear an N95 and take indoor breaks.", "avoid": "Minimise exposure; N95 essential, frequent breaks."},
    "window": {"ok": "Ventilate freely.", "limit": "Ventilate in the afternoon when air mixes best.", "avoid": "Keep closed at peak hours; air out briefly in the afternoon."},
    "heart": {"ok": "Fine with usual care.", "limit": "Short outings only; carry medication.", "avoid": "Stay indoors and follow your doctor's advice."},
}


def _level(pm: float, ok: float, lim: float) -> str:
    return "ok" if pm <= ok else "limit" if pm <= lim else "avoid"


def _trend(forecast: list[dict], pm_now_model: float | None) -> dict | None:
    if not forecast or len(forecast) < 7:
        return None
    now = datetime.now()
    fut = [f for f in forecast if datetime.fromisoformat(f["time"]) >= now.replace(minute=0, second=0, microsecond=0)]
    if len(fut) < 7:
        return None
    a = sum(f["pm25"] for f in fut[:2]) / 2
    b = sum(f["pm25"] for f in fut[4:7]) / 3
    ch = (b - a) / max(a, 1)
    direction = "improving" if ch < -0.12 else "worsening" if ch > 0.12 else "steady"
    peak = max(fut[:24], key=lambda f: f["pm25"])
    low = min(fut[:24], key=lambda f: f["pm25"])
    return {"direction": direction, "change_pct": round(ch * 100), "next_hours_pm25": round(b, 1),
            "peak": {"time": peak["time"][11:16], "pm25": round(peak["pm25"], 1)},
            "low": {"time": low["time"][11:16], "pm25": round(low["pm25"], 1)}}


def build(final: dict, sources: dict, context: dict, mode: str, history: dict | None) -> dict:
    pm = float(final["pm25"])
    out: dict = {
        "who_multiple": round(pm / WHO_24H, 1),
        "cigarettes_per_day": round(pm / CIG_UGM3, 1),
        "hour_equivalent": round(pm / WHO_24H, 1),  # 1 h here = N h at the WHO guideline level
        "references": ["WHO Air Quality Guidelines 2021 (24-h PM2.5: 15 µg/m³)", "Berkeley Earth (22 µg/m³ for a day ≈ 1 cigarette)"],
    }
    if pm <= 30:
        mask = ("not needed", "No mask needed.")
    elif pm <= 60:
        mask = ("optional", "Optional for sensitive people on long outings.")
    elif pm <= 120:
        mask = ("recommended", "A well-fitted N95/FFP2 is recommended outdoors.")
    else:
        mask = ("essential", "Wear a well-fitted N95/FFP2 outdoors; cloth and surgical masks don't filter PM2.5 well.")
    out["mask"] = {"level": mask[0], "text": mask[1]}
    if mode == "live":
        out["activities"] = [{"name": n, "icon": ic, "level": (lv := _level(pm, ok, lim)), "note": NOTES[ic][lv]} for n, ic, ok, lim in ACTIVITIES]
        out["trend"] = _trend(context.get("forecast") or [], context.get("model_pm25"))
    comps = [{"label": "This scan", "pm25": round(pm, 1), "kind": "you"}]
    if "station" in sources:
        comps.append({"label": "Nearest station", "pm25": round(sources["station"]["pm25"], 1), "kind": "station"})
    if "model" in sources:
        comps.append({"label": "CAMS model", "pm25": round(sources["model"]["pm25"], 1), "kind": "model"})
    if history and history.get("count"):
        comps.append({"label": "All SmogLens scans (avg)", "pm25": history["mean_pm25"], "kind": "history"})
    comps.append({"label": "WHO 24-h guideline", "pm25": WHO_24H, "kind": "who"})
    out["comparisons"] = comps
    return out
