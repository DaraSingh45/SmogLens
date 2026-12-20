"""SmogLens agents. Each agent: LLM first (structured JSON, validated), deterministic fallback always.

Golden rule: physics + ML produce the numbers; the LLM checks, explains and improves inputs.
"""
from __future__ import annotations

import json
import math
import re

from ..aqi import pm25_to_aqi
from ..fusion import VERDICTS
from ..knowledge.kb import retrieve
from ..llm.providers import ask_json

LIGHTING = ["daylight_clear", "overcast", "backlit_sun", "low_sun", "night", "artificial"]
OBSTRUCTIONS = ["window_glass", "lens_smudge", "reflection", "heavy_filter", "screen_photo", "none"]
SOURCES = ["bonfire_smoke", "garbage_burning", "construction_dust", "vehicle_exhaust", "industrial_stack", "fireworks", "cooking_smoke", "none"]
FOG_CUES = ["none", "white_uniform_haze", "yellow_brown_haze", "mixed"]
HAZE_GRADES = ["none", "light", "moderate", "heavy", "severe"]
DEPTH_Q = ["good", "medium", "poor"]


def _pick(v, allowed, default):
    return v if v in allowed else default


def _picks(vs, allowed):
    if not isinstance(vs, list):
        return []
    out = [v for v in vs if v in allowed and v != "none"]
    return sorted(set(out))


# ---------------------------------------------------------------- Scene Analyst
SCENE_SYSTEM = """You are the Scene Analyst of SmogLens, an air-quality-from-photos system.
You inspect ONE photo and describe properties that matter for measuring haze physically.
You do NOT estimate PM2.5 or AQI numbers. Be conservative and factual. Output JSON only."""

SCENE_PROMPT = """Return JSON with exactly these keys:
{
 "outdoor": true|false,
 "depth_quality": one of %s   (good = long sightline with objects >300 m away; poor = close-up/indoor),
 "est_far_distance_m": number  (rough distance in metres of the farthest clearly visible non-sky object),
 "lighting": one of %s,
 "obstructions": list from %s,
 "local_sources": list from %s  (only if smoke/dust is clearly visible),
 "fog_cues": one of %s,
 "haze_grade": one of %s  (visual impression of haze in the distance),
 "edited_or_filtered": true|false,
 "usable": true|false  (false if indoor, night, close-up, through glass, or a photo of a screen),
 "retake_hint": short instruction to get a better photo, or null,
 "scene_summary": one short sentence describing the scene
}""" % (DEPTH_Q, LIGHTING, OBSTRUCTIONS, SOURCES, FOG_CUES, HAZE_GRADES)


def heuristic_scene(phys: dict, brightness: float, sun: dict | None) -> dict:
    span = math.log(max(phys["depth_range_m"][1], 1) / max(phys["depth_range_m"][0], 1))
    outdoor = phys["sky_fraction"] > 0.03 or (phys["valid_fraction"] > 0.3 and span > 3.0)
    dq = "good" if (phys["sky_fraction"] > 0.05 and span > 3.5) else ("medium" if span > 2.5 else "poor")
    night = brightness < 45 or (sun is not None and sun.get("elevation_deg", 30) < -4)
    lighting = "night" if night else ("low_sun" if sun and sun.get("elevation_deg", 30) < 12 else "daylight_clear")
    fog = "none"
    if phys["airlight_whiteness"] > 0.95 and phys["saturation"] < 0.16 and phys["mean_transmission"] < 0.65:
        fog = "white_uniform_haze"
    elif phys["airlight_warmth"] > 1.08 and phys["mean_transmission"] < 0.75:
        fog = "yellow_brown_haze"
    mt = phys["mean_transmission"]
    grade = "none" if mt > 0.85 else "light" if mt > 0.72 else "moderate" if mt > 0.58 else "heavy" if mt > 0.42 else "severe"
    usable = outdoor and not night and dq != "poor"
    hint = None
    if not outdoor or dq == "poor":
        hint = "Step outside and frame a scene with buildings or trees at least 200 m away."
    elif night:
        hint = "Night photos are unreliable; retake in daylight or rely on the station estimate."
    return {
        "outdoor": outdoor, "depth_quality": dq, "est_far_distance_m": 400.0 if dq == "good" else 220.0,
        "lighting": lighting, "obstructions": [], "local_sources": [], "fog_cues": fog, "haze_grade": grade,
        "edited_or_filtered": False, "usable": usable, "retake_hint": hint,
        "scene_summary": "Outdoor scene" if outdoor else "Close-up or indoor scene", "by": "heuristic",
    }


async def scene_analyst(jpeg: bytes) -> tuple[dict | None, dict]:
    data, trace = await ask_json(SCENE_SYSTEM, SCENE_PROMPT, [jpeg], max_tokens=500)
    if not data:
        return None, trace
    try:
        out = {
            "outdoor": bool(data.get("outdoor", True)),
            "depth_quality": _pick(data.get("depth_quality"), DEPTH_Q, "medium"),
            "est_far_distance_m": float(min(max(float(data.get("est_far_distance_m") or 300), 20), 5000)),
            "lighting": _pick(data.get("lighting"), LIGHTING, "daylight_clear"),
            "obstructions": _picks(data.get("obstructions"), OBSTRUCTIONS),
            "local_sources": _picks(data.get("local_sources"), SOURCES),
            "fog_cues": _pick(data.get("fog_cues"), FOG_CUES, "none"),
            "haze_grade": _pick(data.get("haze_grade"), HAZE_GRADES, "moderate"),
            "edited_or_filtered": bool(data.get("edited_or_filtered", False)),
            "usable": bool(data.get("usable", True)),
            "retake_hint": (str(data["retake_hint"])[:160] if data.get("retake_hint") else None),
            "scene_summary": str(data.get("scene_summary", ""))[:160],
            "by": "llm",
        }
        return out, trace
    except Exception as exc:
        trace["error"] = f"validation: {exc}"
        return None, trace


# ---------------------------------------------------------------- Capture Coach
def coach_rules(photos: list[dict], photo_sigma: float | None) -> dict:
    usable = [p for p in photos if p["scene"]["usable"]]
    tips = []
    for i, p in enumerate(photos, 1):
        s = p["scene"]
        if not s["usable"]:
            tips.append(f"Photo {i}: {s.get('retake_hint') or 'not usable for haze measurement.'}")
        elif "window_glass" in s["obstructions"]:
            tips.append(f"Photo {i} looks like it was taken through glass; step outside.")
        elif s["lighting"] == "backlit_sun":
            tips.append(f"Photo {i} is backlit; face away from the sun for the next one.")
    good_depth = any(p["scene"]["depth_quality"] == "good" for p in usable)
    done = bool(usable) and (photo_sigma is not None and (photo_sigma <= 0.42 or len(usable) >= 4))
    if not usable:
        nxt = "Take an outdoor photo with a long view: a road, skyline or tree line far away."
    elif not good_depth:
        nxt = "Add one photo pointing at something at least 300 m away to sharpen the estimate."
    elif not done:
        nxt = "One more photo in a different direction will tighten the error band."
    else:
        nxt = "Enough evidence collected."
    return {"done": done, "next_step": nxt, "tips": tips[:4], "usable_photos": len(usable)}


async def capture_coach(photos: list[dict], photo_sigma: float | None) -> dict:
    base = coach_rules(photos, photo_sigma)
    summary = [{"photo": i + 1, **{k: p["scene"][k] for k in ("usable", "depth_quality", "lighting", "obstructions", "retake_hint")}}
               for i, p in enumerate(photos)]
    data, trace = await ask_json(
        "You are the friendly Capture Coach of SmogLens. You help a user take better photos for haze measurement. "
        "Keep it to 1-2 short sentences, practical, warm. Do not mention numbers.",
        f"Photo checks: {json.dumps(summary)}\nRule-based decision: {json.dumps(base)}\n"
        'Return JSON {"message": "..."} phrasing the next step for the user.', max_tokens=200)
    base["message"] = (data or {}).get("message") or (base["next_step"] if not base["tips"] else base["tips"][0] + " " + base["next_step"])
    base["message"] = str(base["message"])[:300]
    base["trace"] = trace
    return base


# ---------------------------------------------------------------- Reasoning Verifier
def verifier_rules(ev: dict) -> tuple[str, list[str]]:
    w = ev.get("weather") or {}
    rh, t, td = w.get("rh"), w.get("temperature_c"), w.get("dew_point_c")
    photo = ev.get("photos") or {}
    station = (ev.get("stations") or [None])[0]
    model = ev.get("model") or {}
    flags = ev.get("scene_flags", {})
    fog_meteo = rh is not None and rh >= 95 and t is not None and td is not None and (t - td) <= 1.5
    if fog_meteo or (flags.get("white_fog") and (rh or 0) >= 90):
        return "FOG_DOMINANT", [f"Humidity {rh}% with temperature near dew point indicates fog droplets, which also scatter light."]
    if photo.get("pm25") and flags.get("grade_mismatch"):
        return "PHOTO_UNRELIABLE", ["The visual haze grade disagrees strongly with the physics estimate."]
    if station and (station.get("age_hours") or 0) > 6:
        return "STATION_STALE", [f"Nearest station data is {station['age_hours']} h old."]
    ref = station["pm25"] if station else model.get("pm25")
    if photo.get("pm25") and ref and flags.get("local_sources") and photo["pm25"] > 1.4 * ref:
        return "LOCAL_SOURCE", ["Smoke or dust is visible in the photo and the photo reads well above the area reference."]
    if photo.get("pm25") and ref and not flags.get("local_sources"):
        ratio = photo["pm25"] / ref
        if ratio < 1 / 2.8 or ratio > 2.8:
            who = "the nearest station" if station else "the CAMS model"
            return "PHOTO_UNRELIABLE", [f"The photo estimate is {ratio:.1f}x {who}, a bigger gap than photo conditions explain."]
    if photo.get("pm25") and model.get("pm25") and not station and ev.get("crowd") and abs(math.log(photo["pm25"] / model["pm25"])) > 0.9:
        cr = ev["crowd"]["pm25"]
        if abs(math.log(cr / photo["pm25"])) < 0.4:
            return "MODEL_OUTDATED", ["Recent crowd photos agree with this photo but not with the model forecast."]
    return "CONSISTENT", ["Photo, model and available stations are within expected error."]


VERIFIER_SYSTEM = """You are the Reasoning Verifier of SmogLens. Several evidence sources estimate PM2.5 for one place
and time: photo physics, a CAMS model forecast, ground stations (with distance and data age), recent crowd photos,
weather (humidity, dew point, wind, boundary layer), fire hotspots and visual scene flags.
Decide which ONE verdict best explains agreement or conflict. You must choose from the allowed list.
You never output a new PM2.5 value. Output JSON only."""


async def verifier(ev: dict) -> dict:
    rule_v, rule_r = verifier_rules(ev)
    prompt = (f"Allowed verdicts: {VERDICTS}\n"
              "Meanings: CONSISTENT; LOCAL_SOURCE (a visible nearby source makes this spot worse than the area); "
              "STATION_STALE (station data old/offline); FOG_DOMINANT (water fog inflates photo haze); "
              "PHOTO_UNRELIABLE (photo conditions make the physics estimate untrustworthy); "
              "MODEL_OUTDATED (fresh local evidence contradicts the model).\n"
              f"Evidence: {json.dumps(ev, default=str)}\n"
              f"Rule-engine suggestion: {rule_v} because {rule_r}\n"
              'Return JSON {"verdict": "...", "reasons": ["max 3 short evidence-based reasons"], "confidence": "high|medium|low"}')
    data, trace = await ask_json(VERIFIER_SYSTEM, prompt, max_tokens=350)
    if data and data.get("verdict") in VERDICTS:
        reasons = [str(r)[:220] for r in (data.get("reasons") or [])][:3] or rule_r
        return {"verdict": data["verdict"], "reasons": reasons, "confidence": _pick(data.get("confidence"), ["high", "medium", "low"], "medium"),
                "rule_suggestion": rule_v, "by": "llm", "trace": trace}
    return {"verdict": rule_v, "reasons": rule_r, "confidence": "medium", "rule_suggestion": rule_v, "by": "rules", "trace": trace}


# ---------------------------------------------------------------- Insight agent
_NUM = re.compile(r"(?<![A-Za-z])\d+(?:\.\d+)?")


def _numbers_ok(text: str, allowed: set[str]) -> bool:
    for n in _NUM.findall(text):
        if n in allowed:
            continue
        try:
            if float(n) <= 10:  # small counts, "2-hour", "N95" handled below
                continue
        except ValueError:
            pass
        if n in {"95", "2.5", "10"}:  # N95, PM2.5, PM10
            continue
        return False
    return True


def _allowed_numbers(ev: dict) -> set[str]:
    blob = json.dumps(ev, default=str)
    nums = set(_NUM.findall(blob))
    extra = set()
    for n in list(nums):
        try:
            f = float(n)
            extra.update({str(round(f)), f"{f:.1f}", f"{f:.0f}"})
        except ValueError:
            pass
    return nums | extra


def insight_rules(ev: dict) -> dict:
    f = ev["final"]
    cat = f["category"]
    why = []
    w = ev.get("weather") or {}
    if w.get("wind_kmh") is not None and w["wind_kmh"] < 6:
        why.append(f"Calm winds ({w['wind_kmh']} km/h) let pollution build up near the ground.")
    if w.get("boundary_layer_m") is not None and w["boundary_layer_m"] < 500:
        why.append(f"A shallow mixing layer ({round(w['boundary_layer_m'])} m) is trapping smoke and dust.")
    if ev.get("fires") and (ev["fires"].get("upwind") or 0) > 20:
        why.append(f"{ev['fires']['upwind']} fire hotspots were detected upwind in the last 24 h.")
    srcs = ev.get("scene_flags", {}).get("local_sources") or []
    if srcs:
        why.append("Visible local source in your photo: " + ", ".join(s.replace("_", " ") for s in srcs) + ".")
    if ev.get("verdict") == "FOG_DOMINANT":
        why.append("High humidity means part of the haze is water fog, so the photo signal was down-weighted.")
    if not why:
        why.append("Estimate combines haze physics from your photos with model and station data.")
    guidance = {
        "Good": ["Air is clean; a great time to be outdoors."],
        "Satisfactory": ["Fine for most people; sensitive groups can watch for symptoms."],
        "Moderate": ["People with asthma or heart conditions should limit long outdoor exertion."],
        "Poor": ["Reduce long or strenuous outdoor activity.", "Consider a well-fitted N95 mask outdoors."],
        "Very Poor": ["Avoid outdoor exercise, especially early morning.", "Wear an N95 mask outdoors; keep windows closed at peak hours."],
        "Severe": ["Stay indoors as much as possible; avoid all outdoor exertion.", "Children, elders and people with heart or lung disease need extra care."],
    }[cat]
    bw = ev.get("best_window")
    if ev.get("mode") == "historical":
        when = (ev.get("scene_time_utc") or "")[:10]
        return {
            "headline": f"On {when}, the air here was {cat}: PM2.5 about {round(f['pm25'])} µg/m³.",
            "why": why[:4],
            "guidance": ["This describes the air when the photos were taken, not today.",
                         "Take a new scan to see current conditions and today's advice."],
            "best_window": None,
            "confidence_note": f"Likely range {round(f['low'])}-{round(f['high'])} µg/m³ (archived weather; no live stations).",
            "by": "rules",
        }
    return {
        "headline": f"{cat} air right now: PM2.5 about {round(f['pm25'])} µg/m³.",
        "why": why[:4],
        "guidance": guidance,
        "best_window": (f"Cleanest forecast window: {bw['start']}-{bw['end']} (about {round(bw['pm25'])} µg/m³)." if bw else None),
        "confidence_note": f"Likely range {round(f['low'])}-{round(f['high'])} µg/m³.",
        "by": "rules",
    }


INSIGHT_SYSTEM = """You are the Insight agent of SmogLens. Explain an air-quality estimate to a citizen in clear,
simple language (English, or Hindi if asked). Use ONLY numbers that appear in the evidence; never invent values.
If evidence.mode is "historical", the photos were taken in the past (scene_time_utc): write in the past tense,
describe the air at that moment, do not give advice for today, and suggest a new scan for current conditions.
Ground advice in the provided knowledge snippets. General guidance only, never a medical diagnosis.
Output JSON only."""


async def insight(ev: dict, language: str = "en") -> dict:
    base = insight_rules(ev)
    kb = retrieve(f"{ev['final']['category']} {ev.get('verdict','')} fog smog winter sources precautions GRAP "
                  + " ".join(ev.get("scene_flags", {}).get("local_sources") or []))
    prompt = (f"Language: {'Hindi (Devanagari)' if language == 'hi' else 'English'}\n"
              f"Evidence: {json.dumps(ev, default=str)}\n"
              f"Knowledge snippets: {json.dumps(kb)}\n"
              'Return JSON {"headline": "one line", "why": ["2-4 causes tied to evidence"], '
              '"guidance": ["2-3 practical general precautions"], "best_window": "sentence or null", '
              '"confidence_note": "one line about the uncertainty range"}')
    data, trace = await ask_json(INSIGHT_SYSTEM, prompt, max_tokens=700)
    if not data:
        base["trace"] = trace
        base["sources"] = sorted({k["source"] for k in kb})
        return base
    allowed = _allowed_numbers({**ev, "kb": kb})
    out = {"by": "llm", "trace": trace, "sources": sorted({k["source"] for k in kb}), "dropped_claims": 0}
    for key in ("headline", "best_window", "confidence_note"):
        v = data.get(key)
        if isinstance(v, str) and _numbers_ok(v, allowed):
            out[key] = v[:300]
        else:
            out[key] = base[key]
            out["dropped_claims"] += 1 if v else 0
    for key in ("why", "guidance"):
        items = [str(x)[:260] for x in (data.get(key) or []) if isinstance(x, (str,))]
        kept = [x for x in items if _numbers_ok(x, allowed)]
        out["dropped_claims"] += len(items) - len(kept)
        out[key] = kept[:4] or base[key]
    return out


# ---------------------------------------------------------------- Ask the Map
ASK_SYSTEM = """You are SmogLens 'Ask the Map'. You answer questions about the SmogLens scans that users have made
(PM2.5 estimated from photos). Use ONLY the statistics provided: all_time, last_7_days and latest_scans.
If the question says 'this week' but last_7_days has no scans, answer from all_time and say so.
Mention that historical scans describe the moment the photos were taken. Be concise and concrete. Output JSON only."""


async def ask_map(question: str, stats: dict) -> dict:
    if not stats.get("count"):
        return {**_ask_rules(stats), "trace": {"provider": "rules", "ok": False}}
    data, trace = await ask_json(
        ASK_SYSTEM,
        f"Question: {question}\nStatistics: {json.dumps(stats, default=str)}\n"
        'Return JSON {"answer": "2-4 sentences", "highlights": ["up to 3 short bullet facts"]}', max_tokens=450)
    if data and data.get("answer"):
        allowed = _allowed_numbers(stats)
        hl = [str(h)[:200] for h in (data.get("highlights") or []) if _numbers_ok(str(h), allowed)][:3]
        ans = str(data["answer"])[:900]
        if not _numbers_ok(ans, allowed):
            ans = _ask_rules(stats)["answer"]
        return {"answer": ans, "highlights": hl, "by": "llm", "trace": trace}
    return {**_ask_rules(stats), "trace": trace}


def _ask_rules(stats: dict) -> dict:
    if not stats.get("count"):
        return {"answer": "No scans saved yet. Run a scan on the Scan page and it will show up here.", "highlights": [], "by": "rules"}
    a, w = stats["all_time"], stats["last_7_days"]
    scope, s = ("in the last 7 days", w) if w.get("count") else ("so far (none in the last 7 days)", a)
    ans = (f"{s['count']} scan(s) {scope}; average PM2.5 is {s['mean_pm25']} µg/m³ "
           f"({pm25_to_aqi(s['mean_pm25'])['category']}). Worst: {s['worst_place']['place']} "
           f"at {s['worst_place']['avg_pm25']} µg/m³.")
    hl = [f"Cleanest: {s['cleanest_place']['place']} at {s['cleanest_place']['avg_pm25']} µg/m³"]
    if s.get("worst_hour") is not None:
        hl.append(f"Highest readings around {s['worst_hour']}:00")
    if stats.get("historical_scans"):
        hl.append(f"{stats['historical_scans']} historical scan(s) describe past moments")
    return {"answer": ans, "highlights": hl, "by": "rules"}
