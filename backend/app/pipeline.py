"""SmogLens analysis pipeline (photos -> calibrated PM2.5 with explanation)."""
from __future__ import annotations

import asyncio
import base64
import io
import logging
import math
import time
import uuid
from datetime import datetime, timezone

import cv2
import httpx
import numpy as np

from .agents import agents
from .aqi import pm25_to_aqi
from .config import settings
from .context import sources as ctx
from .fusion import combine_photos, fuse, station_sigma
from . import metadata as md
from . import autocal
from .estimators import estimate_photo, learned_status
from . import insights_pack
from .storage import stats as history_stats
from .physics.calibration import DEFAULT_MEE, hygroscopic_factor
from .llm.providers import get_provider
from .physics.calibration import beta_to_pm25
from .physics.depth import estimate_depth
from .physics.haze import analyze_haze, decode_image, resize_max
from .storage import crowd_near, get_store

log = logging.getLogger("smoglens.pipeline")

GRADE_IDX = {"none": 0, "light": 1, "moderate": 2, "heavy": 3, "severe": 4}
CAT_GRADE = {"Good": 0, "Satisfactory": 1, "Moderate": 2, "Poor": 2.5, "Very Poor": 3, "Severe": 4}


def _data_url(b: bytes) -> str:
    return "data:image/jpeg;base64," + base64.b64encode(b).decode()


async def reverse_geocode(lat: float, lon: float) -> str:
    if settings.offline:
        return f"{lat:.3f}, {lon:.3f}"
    try:
        async with httpx.AsyncClient(timeout=5, headers={"User-Agent": "SmogLens/1.0 (hackathon demo)"}) as c:
            r = await c.get("https://nominatim.openstreetmap.org/reverse",
                            params={"lat": lat, "lon": lon, "format": "jsonv2", "zoom": 14})
            a = r.json().get("address", {})
        parts = [a.get(k) for k in ("suburb", "neighbourhood", "city_district", "town", "city", "village", "state_district")]
        parts = [p for p in parts if p]
        return ", ".join(dict.fromkeys(parts))[:80] or f"{lat:.3f}, {lon:.3f}"
    except Exception:
        return f"{lat:.3f}, {lon:.3f}"


def _photo_sigma(phys: dict, scene: dict, extra: float) -> float:
    s = math.sqrt(phys["sigma_log"] ** 2 + extra ** 2)
    mult = 1.0
    if scene["lighting"] == "backlit_sun":
        mult *= 1.3
    elif scene["lighting"] in ("low_sun", "artificial"):
        mult *= 1.15
    if scene["obstructions"]:
        mult *= 1.8
    if scene["edited_or_filtered"]:
        mult *= 2.0
    if scene["depth_quality"] == "medium":
        mult *= 1.2
    return round(s * mult, 3)


async def _process_photo(idx: int, data: bytes, sun: dict | None, use_llm: bool) -> dict:
    t0 = time.time()
    bgr = decode_image(data)
    small = resize_max(bgr)
    brightness = float(cv2.cvtColor(small, cv2.COLOR_BGR2HSV)[..., 2].mean())
    ok, jpeg = cv2.imencode(".jpg", resize_max(bgr, 768), [cv2.IMWRITE_JPEG_QUALITY, 82])
    jpeg = jpeg.tobytes()

    scene_task = asyncio.create_task(agents.scene_analyst(jpeg)) if use_llm else None
    depth = await asyncio.to_thread(estimate_depth, small)
    scene, trace = (await scene_task) if scene_task else (None, {"provider": "mock", "ok": False})
    # Clip the LLM's distance guess: in visible haze the farthest *usable* objects are rarely beyond ~1.5 km,
    # and an over-estimate here was the main cause of near-zero readings on real smoggy photos.
    far = min(max(scene["est_far_distance_m"], 120.0), 1500.0) if scene else 400.0
    hz = await asyncio.to_thread(analyze_haze, small, far, depth)
    phys = hz.public()
    heur = agents.heuristic_scene(phys, brightness, sun)
    if scene is None:
        scene = heur
        if scene["est_far_distance_m"] != 400.0:
            hz = await asyncio.to_thread(analyze_haze, small, scene["est_far_distance_m"], depth)
            phys = hz.public()
    else:
        # physics sanity: the LLM can veto, but a clearly indoor/close-up scene stays unusable
        if heur["depth_quality"] == "poor" and not heur["outdoor"]:
            scene["usable"] = False
            scene["retake_hint"] = scene.get("retake_hint") or heur["retake_hint"]
    return {
        "index": idx, "scene": scene, "scene_trace": trace, "physics": phys,
        "images": {"original": _data_url(hz.preview_jpeg), "heatmap": _data_url(hz.heatmap_jpeg), "dehazed": _data_url(hz.dehazed_jpeg)},
        "_thumb": hz.preview_jpeg, "_hash": md.dhash(small), "ms": int((time.time() - t0) * 1000),
    }


async def analyze(files: list[bytes], lat: float | None, lon: float | None, language: str = "en",
                  meta_raw: str | None = None) -> dict:
    t_start = time.time()
    timeline = []
    provider = get_provider()
    use_llm = provider.name != "mock"

    # --- photo metadata (server EXIF if the bytes still carry it, else what the browser read)
    client_meta, client_info = md.parse_client_meta(meta_raw, len(files))
    metas = []
    for i, data in enumerate(files):
        sv = md.server_exif(data, client_info.get("tz_offset_min"))
        metas.append({**client_meta[i], **sv} if sv else client_meta[i])
    device = (lat, lon) if lat is not None and lon is not None else None
    pre = md.check(metas, None, device)["summary"]  # duplicate check runs later, once images are decoded
    historical = bool(pre.get("historical"))
    if lat is None and pre["scene_location"]:
        lat, lon = pre["scene_location"]
    when = datetime.fromtimestamp(pre["scene_time_ms"] / 1000, timezone.utc) if pre["scene_time_ms"] else None
    sun = ctx.sun_position(lat, lon, when) if lat is not None else None
    exif = {"lat": lat} if (device is None and lat is not None) else {}

    # --- context + photos in parallel
    async def none():
        return None

    async def empty():
        return []

    if historical and lat is not None:
        # Old but self-consistent photos: describe THAT moment. Use archived weather/CAMS for the
        # capture hour; live stations, fires, crowd scans and forecasts would describe today instead.
        ctx_tasks = [ctx.get_weather_at(lat, lon, when), ctx.get_model_aq_at(lat, lon, when), empty(), reverse_geocode(lat, lon)]
    else:
        ctx_tasks = [
            ctx.get_weather(lat, lon) if lat is not None else none(),
            ctx.get_model_aq(lat, lon) if lat is not None else none(),
            ctx.get_stations(lat, lon) if lat is not None else empty(),
            reverse_geocode(lat, lon) if lat is not None else none(),
        ]
    photo_tasks = [_process_photo(i, d, sun, use_llm) for i, d in enumerate(files)]
    results = await asyncio.gather(*ctx_tasks, *photo_tasks, return_exceptions=True)
    weather, model_aq, stations, place = [r if not isinstance(r, Exception) else None for r in results[:4]]
    stations = stations or []
    photos = []
    for r in results[4:]:
        if isinstance(r, Exception):
            log.warning("photo failed: %s", r)
            continue
        photos.append(r)
    if not photos:
        raise ValueError("None of the images could be processed")
    timeline.append({"agent": "Scene Analyst", "by": photos[0]["scene"]["by"], "detail": f"{len(photos)} photo(s) inspected"})
    timeline.append({"agent": "Physics Engine", "by": photos[0]["physics"]["depth_backend"], "detail": "dark-channel transmission + depth regression"})
    timeline.append({"agent": "Context", "by": "historical archive" if historical else "Open-Meteo / OpenAQ", "detail": f"weather {'ok' if weather else 'n/a'}, model {'ok' if model_aq else 'n/a'}, {len(stations)} station(s)"})

    fires = await ctx.get_fire_hotspots(lat, lon, (weather or {}).get("wind_dir_deg")) if (lat is not None and not historical) else None
    rh = (weather or {}).get("rh")

    # --- per photo PM2.5: ensemble of estimators (physics, scale-free haze index, AI visual grade, trained model)
    try:
        hour = float((weather or {}).get("local_time", "")[11:13]) if weather and weather.get("local_time") else None
    except ValueError:
        hour = None
    if hour is None:
        hour = float((datetime.fromtimestamp(pre["scene_time_ms"] / 1000) if pre.get("scene_time_ms") else datetime.now()).hour)
    for p in photos:
        est = estimate_photo(p["physics"], p["scene"], rh, hour)
        p["calibration"] = est["calibration"]
        p["estimators"] = est["components"]
        p["pm25"] = est["pm25"]
        f_rh = hygroscopic_factor(rh)
        p["visibility_km"] = round(min(3.912 / (p["pm25"] * DEFAULT_MEE * f_rh / 1000 + 0.013), 99.0), 2)
        p["sigma"] = _photo_sigma({"sigma_log": est["sigma"]}, p["scene"], 0.0)
        p["usable"] = bool(p["scene"]["usable"])
    meta = md.check([metas[p["index"]] for p in photos], [p["_hash"] for p in photos], device)
    for p, m in zip(photos, meta["photos"]):
        m["index"] = p["index"]
        p["metadata"] = m
        if m["exclude"]:
            p["usable"] = False
            p["exclusion"] = m["exclude"]
        elif m["status"] == "unverified":
            p["sigma"] = round(p["sigma"] * 1.25, 3)
        elif m["status"] == "partial":
            p["sigma"] = round(p["sigma"] * 1.1, 3)
        if m.get("edited"):
            p["scene"]["edited_or_filtered"] = True
            p["sigma"] = round(p["sigma"] * 2.0, 3)
    sm = meta["summary"]
    timeline.append({"agent": "Metadata Check", "by": "EXIF time + GPS + duplicate hash",
                     "detail": f"{sm['verified']} verified, {sm['partial'] + sm['unverified']} partial/unverified, {sm['excluded']} excluded"})
    usable = [p for p in photos if p["usable"]]
    if not usable and all(p.get("exclusion") for p in photos):
        raise ValueError("All photos were excluded: " + "; ".join(f"photo {p['index'] + 1}: {p['exclusion']}" for p in photos))
    photo_comb = combine_photos([{"pm25": p["pm25"], "sigma": p["sigma"]} for p in usable])
    cal_state = autocal.correction()
    photo_raw_pm = photo_comb["pm25"] if photo_comb else None
    if photo_comb and cal_state["n"]:
        photo_comb = {**photo_comb, "pm25": photo_comb["pm25"] * cal_state["factor"]}

    # --- scene flags for verifier
    all_sources = sorted({s for p in usable for s in p["scene"]["local_sources"]})
    white_fog = any(p["scene"]["fog_cues"] == "white_uniform_haze" for p in usable)
    mismatch = False
    if photo_comb and any(p["scene"]["by"] == "llm" for p in usable):
        cat = pm25_to_aqi(photo_comb["pm25"])["category"]
        grades = [GRADE_IDX[p["scene"]["haze_grade"]] for p in usable if p["scene"]["by"] == "llm"]
        if grades and abs(sum(grades) / len(grades) - CAT_GRADE[cat]) >= 2.5:
            mismatch = True
    crowd = None if historical else crowd_near(lat, lon)

    srcs = {}
    if photo_comb:
        srcs["photos"] = {"pm25": photo_comb["pm25"], "sigma": photo_comb["sigma"], "label": f"{photo_comb['n']} photo(s), haze physics"}
    if model_aq and model_aq.get("pm25"):
        srcs["model"] = {"pm25": float(model_aq["pm25"]), "sigma": 0.55 if historical else 0.5,
                         "label": "CAMS archive for that hour" if historical else "CAMS forecast (Open-Meteo)"}
    if stations:
        st = stations[0]
        srcs["station"] = {"pm25": st["pm25"], "sigma": station_sigma(st), "label": f"{st['name']} ({st['distance_km']} km)"}
    if crowd:
        srcs["crowd"] = {"pm25": crowd["pm25"], "sigma": crowd["sigma"], "label": f"{crowd['n']} nearby SmogLens scans"}

    scene_time = datetime.fromtimestamp(sm["scene_time_ms"] / 1000, timezone.utc).isoformat() if sm.get("scene_time_ms") else None
    evidence = {
        "mode": "historical" if historical else "live", "scene_time_utc": scene_time,
        "photos": photo_comb, "model": {"pm25": (model_aq or {}).get("pm25")} if model_aq else None,
        "stations": stations[:2], "crowd": crowd, "weather": weather, "fires": fires,
        "scene_flags": {"local_sources": all_sources, "white_fog": white_fog, "grade_mismatch": mismatch,
                        "lighting": [p["scene"]["lighting"] for p in usable]},
    }

    # --- verifier + coach in parallel
    ver, coach = await asyncio.gather(agents.verifier(evidence), agents.capture_coach(photos, photo_comb["sigma"] if photo_comb else None))
    excl = [f"Photo {p['index'] + 1} not used: {p['exclusion']}." for p in photos if p.get("exclusion")]
    if excl:
        coach["tips"] = (excl + coach["tips"])[:4]
        coach["message"] = excl[0] + " " + coach["message"]
    timeline.append({"agent": "Reasoning Verifier", "by": ver["by"], "detail": ver["verdict"]})
    timeline.append({"agent": "Capture Coach", "by": coach["trace"].get("provider", "rules") if coach["trace"].get("ok") else "rules", "detail": "done" if coach["done"] else "needs more photos"})

    fused = fuse(srcs, ver["verdict"])
    cal_added = False
    if not historical and stations and photo_raw_pm:
        cal_added = autocal.add_pair(photo_raw_pm, stations[0], ver["verdict"])
    if fused["pm25"] is None:
        raise ValueError("No usable evidence: add an outdoor photo or enable location")
    aqi = pm25_to_aqi(fused["pm25"])
    vis = [p["visibility_km"] for p in usable]
    fog_likely = ver["verdict"] == "FOG_DOMINANT" or (rh is not None and rh >= 95)
    final = {**fused, **aqi, "visibility_km": round(float(np.median(vis)), 2) if vis else None,
             "fog_likely": fog_likely}
    timeline.append({"agent": "Bayesian Fusion", "by": "inverse-variance (log space)", "detail": f"{len(srcs)} source(s)"})

    bw = None if historical else ctx.best_window((model_aq or {}).get("hourly", []))
    ins_ev = {"mode": evidence["mode"], "scene_time_utc": scene_time, "final": {k: final[k] for k in ("pm25", "low", "high", "aqi", "category", "visibility_km", "fog_likely")},
              "verdict": ver["verdict"], "verifier_reasons": ver["reasons"], "weather": weather, "fires": fires,
              "scene_flags": evidence["scene_flags"], "best_window": bw,
              "sources": {k: {"pm25": round(v["pm25"], 1), "weight": fused["weights"].get(k)} for k, v in srcs.items()},
              "place": place}
    ins = await agents.insight(ins_ev, language)
    timeline.append({"agent": "Insight Agent", "by": ins["by"], "detail": f"grounded in {len(ins.get('sources', []))} doc(s)"})

    # --- persist
    rid = uuid.uuid4().hex[:12]
    thumb = cv2.imencode(".jpg", resize_max(cv2.imdecode(np.frombuffer(photos[0]["_thumb"], np.uint8), 1), 320), [cv2.IMWRITE_JPEG_QUALITY, 75])[1].tobytes()
    thumb_url = None
    try:
        store = get_store()
        thumb_url = store.save_image(f"{rid}.jpg", thumb)
        # every scan is stored (Ask-the-Map needs them); the map only plots scans with a location
        store.put({"id": rid, "ts": (sm["scene_time_ms"] / 1000) if historical else time.time(), "scanned_at": time.time(),
                   "lat": lat, "lon": lon, "place": place or ("Unknown location" if lat is None else ""),
                   "pm25": final["pm25"], "low": final["low"], "high": final["high"], "aqi": final["aqi"],
                   "category": final["category"], "color": final["color"], "verdict": ver["verdict"], "fog": fog_likely,
                   "n_photos": len(photos), "historical": historical, "thumb": thumb_url})
    except Exception as exc:
        log.warning("storage failed: %s", exc)

    for p in photos:
        p.pop("_thumb", None)
        p.pop("_hash", None)
    try:
        _hist = history_stats().get("all_time")
    except Exception:
        _hist = None
    return {
        "id": rid, "created_at": datetime.now(timezone.utc).isoformat(),
        "location": {"lat": lat, "lon": lon, "place": place, "from_exif": bool(exif)},
        "mode": "historical" if historical else "live", "scene_time": scene_time,
        "final": final, "photos": photos, "metadata": meta["summary"], "sources": srcs, "weights": fused["weights"],
        "verdict": {k: v for k, v in ver.items() if k != "trace"}, "coach": {k: v for k, v in coach.items() if k != "trace"},
        "insight": {k: v for k, v in ins.items() if k != "trace"},
        "context": {"weather": weather, "model_pm25": (model_aq or {}).get("pm25"), "stations": stations, "fires": fires,
                    "sun": sun, "best_window": bw, "forecast": (model_aq or {}).get("hourly", [])[:48]},
        "timeline": timeline, "llm": provider.info(), "thumb": thumb_url,
        "autocal": {**cal_state, "learned_from_this_scan": cal_added, "raw_photo_pm25": round(photo_raw_pm, 1) if photo_raw_pm else None},
        "learned_model": learned_status(),
        "insights": insights_pack.build(final, srcs, {"forecast": (model_aq or {}).get("hourly", []), "model_pm25": (model_aq or {}).get("pm25")},
                                        "historical" if historical else "live", _hist),
        "elapsed_ms": int((time.time() - t_start) * 1000),
    }
