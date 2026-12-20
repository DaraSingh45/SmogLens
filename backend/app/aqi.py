"""India CPCB National AQI helpers for PM2.5 (24-hour breakpoints, µg/m³)."""
from __future__ import annotations

# (pm_low, pm_high, aqi_low, aqi_high, category, color)
CPCB_PM25 = [
    (0, 30, 0, 50, "Good", "#22c55e"),
    (30, 60, 50, 100, "Satisfactory", "#a3e635"),
    (60, 90, 100, 200, "Moderate", "#facc15"),
    (90, 120, 200, 300, "Poor", "#fb923c"),
    (120, 250, 300, 400, "Very Poor", "#ef4444"),
    (250, 500, 400, 500, "Severe", "#a21caf"),
]


def pm25_to_aqi(pm25: float) -> dict:
    pm = max(0.0, float(pm25))
    for lo, hi, alo, ahi, cat, color in CPCB_PM25:
        if pm <= hi:
            aqi = alo + (pm - lo) * (ahi - alo) / (hi - lo)
            return {"aqi": round(aqi), "category": cat, "color": color}
    return {"aqi": 500, "category": "Severe", "color": "#a21caf"}


def category_for(pm25: float) -> str:
    return pm25_to_aqi(pm25)["category"]
