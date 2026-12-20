"""External context: weather, model air-quality forecast, ground stations, fire hotspots, sun.

All calls are best-effort with short timeouts; failures return None and the pipeline
degrades gracefully (offline mode works for demos without internet).
"""
from __future__ import annotations

import asyncio
import csv
import io
import logging
import math
from datetime import datetime, timedelta, timezone

import httpx

from ..config import settings

log = logging.getLogger("smoglens.context")


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=settings.context_timeout_s, headers={"User-Agent": "SmogLens/1.0"})


async def get_weather(lat: float, lon: float) -> dict | None:
    """Open-Meteo (free, no key): current humidity/temp/dew point/wind/cloud + boundary layer."""
    if settings.offline:
        return None
    url = "https://api.open-meteo.com/v1/forecast"
    params = {
        "latitude": lat, "longitude": lon, "timezone": "auto",
        "current": "temperature_2m,relative_humidity_2m,dew_point_2m,wind_speed_10m,wind_direction_10m,cloud_cover,visibility",
        "hourly": "boundary_layer_height", "forecast_days": 1,
    }
    try:
        async with _client() as c:
            r = await c.get(url, params=params)
            r.raise_for_status()
            j = r.json()
        cur = j.get("current", {})
        blh = None
        try:
            times = j["hourly"]["time"]
            now_h = cur.get("time", "")[:13]
            idx = next((i for i, t in enumerate(times) if t[:13] == now_h), 0)
            blh = j["hourly"]["boundary_layer_height"][idx]
        except Exception:
            pass
        return {
            "temperature_c": cur.get("temperature_2m"),
            "rh": cur.get("relative_humidity_2m"),
            "dew_point_c": cur.get("dew_point_2m"),
            "wind_kmh": cur.get("wind_speed_10m"),
            "wind_dir_deg": cur.get("wind_direction_10m"),
            "cloud_cover": cur.get("cloud_cover"),
            "visibility_m": cur.get("visibility"),
            "boundary_layer_m": blh,
            "local_time": cur.get("time"),
            "source": "Open-Meteo",
        }
    except Exception as exc:
        log.info("weather unavailable: %s", exc)
        return None


async def get_model_aq(lat: float, lon: float) -> dict | None:
    """Open-Meteo Air Quality (CAMS model): current PM2.5 + 48 h hourly forecast."""
    if settings.offline:
        return None
    url = "https://air-quality-api.open-meteo.com/v1/air-quality"
    params = {"latitude": lat, "longitude": lon, "timezone": "auto", "current": "pm2_5,pm10",
              "hourly": "pm2_5", "forecast_days": 2}
    try:
        async with _client() as c:
            r = await c.get(url, params=params)
            r.raise_for_status()
            j = r.json()
        hourly = [{"time": t, "pm25": v} for t, v in zip(j["hourly"]["time"], j["hourly"]["pm2_5"]) if v is not None]
        return {"pm25": j.get("current", {}).get("pm2_5"), "pm10": j.get("current", {}).get("pm10"),
                "hourly": hourly, "source": "CAMS via Open-Meteo"}
    except Exception as exc:
        log.info("model AQ unavailable: %s", exc)
        return None


def _haversine_km(a_lat, a_lon, b_lat, b_lon) -> float:
    R = 6371.0
    p1, p2 = math.radians(a_lat), math.radians(b_lat)
    dp, dl = p2 - p1, math.radians(b_lon - a_lon)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R * math.asin(math.sqrt(h))


async def get_stations(lat: float, lon: float) -> list[dict]:
    """OpenAQ v3 nearest PM2.5 stations (needs free OPENAQ_API_KEY)."""
    if settings.offline or not settings.openaq_api_key:
        return []
    headers = {"X-API-Key": settings.openaq_api_key}
    try:
        async with _client() as c:
            r = await c.get("https://api.openaq.org/v3/locations", headers=headers,
                            params={"coordinates": f"{lat},{lon}", "radius": 25000, "parameters_id": 2, "limit": 6})
            r.raise_for_status()
            locs = r.json().get("results", [])

            async def latest(loc):
                pm_sensor = next((s["id"] for s in loc.get("sensors", []) if s.get("parameter", {}).get("name") == "pm25"), None)
                if not pm_sensor:
                    return None
                rr = await c.get(f"https://api.openaq.org/v3/locations/{loc['id']}/latest", headers=headers)
                if rr.status_code != 200:
                    return None
                for m in rr.json().get("results", []):
                    if m.get("sensorsId") == pm_sensor and m.get("value") is not None:
                        coords = loc.get("coordinates", {})
                        ts = m.get("datetime", {}).get("utc")
                        age_h = None
                        if ts:
                            age_h = (datetime.now(timezone.utc) - datetime.fromisoformat(ts.replace("Z", "+00:00"))).total_seconds() / 3600
                        return {
                            "name": loc.get("name"), "pm25": float(m["value"]),
                            "distance_km": round(_haversine_km(lat, lon, coords.get("latitude", lat), coords.get("longitude", lon)), 2),
                            "age_hours": round(age_h, 1) if age_h is not None else None,
                            "lat": coords.get("latitude"), "lon": coords.get("longitude"), "source": "OpenAQ",
                        }
                return None

            res = await asyncio.gather(*(latest(l) for l in locs), return_exceptions=True)
        out = [x for x in res if isinstance(x, dict) and 0 <= x["pm25"] < 1500]
        return sorted(out, key=lambda s: s["distance_km"])[:4]
    except Exception as exc:
        log.info("stations unavailable: %s", exc)
        return []


async def get_fire_hotspots(lat: float, lon: float, wind_dir_deg: float | None) -> dict | None:
    """NASA FIRMS VIIRS active fires in the last 24 h within ~400 km (needs FIRMS_MAP_KEY).
    Counts fires roughly upwind (wind_dir = direction the wind comes FROM)."""
    if settings.offline or not settings.firms_map_key:
        return None
    box = f"{lon - 4},{lat - 4},{lon + 4},{lat + 4}"
    url = f"https://firms.modaps.eosdis.nasa.gov/api/area/csv/{settings.firms_map_key}/VIIRS_SNPP_NRT/{box}/1"
    try:
        async with _client() as c:
            r = await c.get(url)
            r.raise_for_status()
        rows = list(csv.DictReader(io.StringIO(r.text)))
        total, upwind = 0, 0
        for row in rows:
            try:
                flat, flon = float(row["latitude"]), float(row["longitude"])
            except Exception:
                continue
            total += 1
            if wind_dir_deg is not None:
                brg = math.degrees(math.atan2(flon - lon, flat - lat)) % 360
                if min(abs(brg - wind_dir_deg), 360 - abs(brg - wind_dir_deg)) < 45:
                    upwind += 1
        return {"total_400km": total, "upwind": upwind if wind_dir_deg is not None else None, "source": "NASA FIRMS VIIRS"}
    except Exception as exc:
        log.info("FIRMS unavailable: %s", exc)
        return None


def sun_position(lat: float, lon: float, when: datetime | None = None) -> dict:
    """NOAA-style solar elevation/azimuth (degrees)."""
    when = (when or datetime.now(timezone.utc)).astimezone(timezone.utc)
    doy = when.timetuple().tm_yday
    hour = when.hour + when.minute / 60 + when.second / 3600
    g = 2 * math.pi / 365 * (doy - 1 + (hour - 12) / 24)
    eqtime = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g) - 0.014615 * math.cos(2 * g) - 0.040849 * math.sin(2 * g))
    decl = 0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g) - 0.006758 * math.cos(2 * g) + 0.000907 * math.sin(2 * g) - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g)
    tst = hour * 60 + eqtime + 4 * lon
    ha = math.radians(tst / 4 - 180)
    la = math.radians(lat)
    cos_zen = math.sin(la) * math.sin(decl) + math.cos(la) * math.cos(decl) * math.cos(ha)
    zen = math.acos(max(-1, min(1, cos_zen)))
    elev = 90 - math.degrees(zen)
    az = math.degrees(math.atan2(math.sin(ha), math.cos(ha) * math.sin(la) - math.tan(decl) * math.cos(la))) + 180
    return {"elevation_deg": round(elev, 1), "azimuth_deg": round(az % 360, 1), "is_day": elev > 0}


def best_window(hourly: list[dict], hours_ahead: int = 30) -> dict | None:
    """Cleanest 2-hour daytime window (07:00-19:00 local) in the model forecast."""
    if not hourly:
        return None
    now = datetime.now()
    cands = []
    for i in range(len(hourly) - 1):
        t = datetime.fromisoformat(hourly[i]["time"])
        if t < now - timedelta(hours=1) or t > now + timedelta(hours=hours_ahead):
            continue
        if 7 <= t.hour <= 17:
            cands.append((((hourly[i]["pm25"] or 0) + (hourly[i + 1]["pm25"] or 0)) / 2, t))
    if not cands:
        return None
    pm, t = min(cands)
    return {"start": t.strftime("%a %H:%M"), "end": (t + timedelta(hours=2)).strftime("%H:%M"), "pm25": round(pm, 1)}


# ---------------------------------------------------------------- historical mode
def _local_hour_key(when_utc: datetime, offset_s: int) -> str:
    return (when_utc + timedelta(seconds=offset_s)).strftime("%Y-%m-%dT%H:00")


async def get_weather_at(lat: float, lon: float, when_utc: datetime) -> dict | None:
    """Weather for the hour a photo was taken. Recent (<= 80 days): Open-Meteo forecast API with
    past dates; older: Open-Meteo historical archive (ERA5 reanalysis, back to 1940)."""
    if settings.offline:
        return None
    age_days = (datetime.now(timezone.utc) - when_utc).total_seconds() / 86400
    day0 = (when_utc - timedelta(days=1)).strftime("%Y-%m-%d")
    day1 = (when_utc + timedelta(days=1)).strftime("%Y-%m-%d")
    hourly = "temperature_2m,relative_humidity_2m,dew_point_2m,wind_speed_10m,wind_direction_10m,cloud_cover"
    if age_days <= 80:
        url, extra, src = "https://api.open-meteo.com/v1/forecast", ",boundary_layer_height", "Open-Meteo (past hours)"
    else:
        url, extra, src = "https://archive-api.open-meteo.com/v1/archive", "", "Open-Meteo archive (ERA5)"
    try:
        async with _client() as c:
            r = await c.get(url, params={"latitude": lat, "longitude": lon, "timezone": "auto",
                                         "start_date": day0, "end_date": day1, "hourly": hourly + extra})
            r.raise_for_status()
            j = r.json()
        h = j["hourly"]
        key = _local_hour_key(when_utc, int(j.get("utc_offset_seconds", 0)))
        idx = next((i for i, t in enumerate(h["time"]) if t[:13] == key[:13]), None)
        if idx is None:
            return None
        g = lambda k: (h.get(k) or [None] * (idx + 1))[idx]  # noqa: E731
        return {"temperature_c": g("temperature_2m"), "rh": g("relative_humidity_2m"), "dew_point_c": g("dew_point_2m"),
                "wind_kmh": g("wind_speed_10m"), "wind_dir_deg": g("wind_direction_10m"), "cloud_cover": g("cloud_cover"),
                "boundary_layer_m": g("boundary_layer_height"), "local_time": h["time"][idx], "source": src}
    except Exception as exc:
        log.info("historical weather unavailable: %s", exc)
        return None


async def get_model_aq_at(lat: float, lon: float, when_utc: datetime) -> dict | None:
    """CAMS PM2.5 reanalysis/forecast for that hour, if Open-Meteo has it (global coverage is
    limited to recent years). Returns None when the date is out of range."""
    if settings.offline:
        return None
    day0 = (when_utc - timedelta(days=1)).strftime("%Y-%m-%d")
    day1 = (when_utc + timedelta(days=1)).strftime("%Y-%m-%d")
    try:
        async with _client() as c:
            r = await c.get("https://air-quality-api.open-meteo.com/v1/air-quality",
                            params={"latitude": lat, "longitude": lon, "timezone": "auto", "hourly": "pm2_5",
                                    "start_date": day0, "end_date": day1})
            if r.status_code != 200:
                return None
            j = r.json()
        key = _local_hour_key(when_utc, int(j.get("utc_offset_seconds", 0)))
        for t, v in zip(j["hourly"]["time"], j["hourly"]["pm2_5"]):
            if t[:13] == key[:13] and v is not None:
                return {"pm25": float(v), "hourly": [], "source": "CAMS (historical) via Open-Meteo"}
        return None
    except Exception as exc:
        log.info("historical AQ unavailable: %s", exc)
        return None
