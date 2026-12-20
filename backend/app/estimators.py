"""Per-photo PM2.5 ensemble. No single estimator can collapse the result.

  physics      beta (1/km) from depth regression -> PM2.5. Sharp, but depends on the metric
               distance scale (an LLM's "buildings are ~2 km away" changes it a lot).
  haze_index   SCALE-FREE: far-scene transmission + dark-channel level. Doesn't need distance.
  visual_grade the LLM's categorical haze grade -> fixed PM band (a table, not an LLM number).
  learned      gradient-boosting model trained on labelled photos (scripts/train_model.py), if present.

Combined by inverse variance in log space; then the station-learned auto-calibration factor is applied.
"""
from __future__ import annotations

import json
import logging
import math
from functools import lru_cache

from .config import settings
from .physics.calibration import BETA_FLOOR, beta_to_pm25, hygroscopic_factor

log = logging.getLogger("smoglens.estimators")

# Visual haze grade -> typical winter North-India PM2.5 band centre (ug/m3). Fixed table.
GRADE_PM = {"none": 18.0, "light": 42.0, "moderate": 90.0, "heavy": 175.0, "severe": 320.0}

LEARNED_FEATURES = ["beta_per_km", "far_transmission", "mean_transmission", "dark_channel_mean", "contrast",
                    "horizon_contrast", "saturation", "airlight_whiteness", "airlight_warmth", "sky_fraction",
                    "sky_brightness", "valid_fraction", "fit_r2", "rh", "hour_sin", "hour_cos"]


def haze_index(phys: dict) -> float:
    """0 = crystal clear, 1 = whited-out. Blend of far-scene optical depth and dark-channel level."""
    h_t = (1.0 - phys.get("far_transmission", phys.get("mean_transmission", 0.7))) / 0.6
    h_d = (phys.get("dark_channel_mean", 0.3) - 0.15) / 0.55
    return float(min(1.0, max(0.0, 0.55 * h_t + 0.45 * h_d)))


def haze_index_pm(phys: dict, rh: float | None) -> float:
    hi = haze_index(phys)
    pm = 8.0 * math.exp(5.3 * hi)
    # humid air makes the same particles look hazier -> correct back to dry mass
    pm *= math.sqrt(hygroscopic_factor(60) / hygroscopic_factor(rh))
    return float(min(max(pm, 3.0), 900.0))


def feature_row(phys: dict, rh: float | None, hour: float | None) -> dict:
    h = 12.0 if hour is None else hour
    row = {k: float(phys.get(k, 0.0) or 0.0) for k in LEARNED_FEATURES if k in phys}
    row.update(rh=float(rh if rh is not None else 60.0), hour_sin=math.sin(2 * math.pi * h / 24), hour_cos=math.cos(2 * math.pi * h / 24))
    return row


@lru_cache(maxsize=1)
def _learned_model():
    mp = settings.calibration_path.parent / "aqi_model.joblib"
    meta = settings.calibration_path.parent / "aqi_model.json"
    if not (mp.is_file() and meta.is_file()):
        return None
    try:
        import joblib

        m = joblib.load(mp)
        info = json.loads(meta.read_text())
        log.info("Loaded learned photo model (%s)", info.get("metrics"))
        return m, info
    except Exception as exc:  # pragma: no cover
        log.warning("learned model unavailable: %s", exc)
        return None


def learned_status() -> dict | None:
    lm = _learned_model()
    return None if lm is None else {"metrics": lm[1].get("metrics"), "n_train": lm[1].get("n_train")}


def estimate_photo(phys: dict, scene: dict, rh: float | None, hour: float | None) -> dict:
    comps = []
    cal = beta_to_pm25(phys["beta_per_km"], rh, phys)
    sig_phys = phys["sigma_log"]
    if phys["beta_per_km"] < BETA_FLOOR + 0.15:   # barely above the clean-scene bias: weak signal
        sig_phys *= 1.7
    if phys.get("valid_fraction", 1) < 0.15:
        sig_phys *= 1.4
    comps.append({"name": "physics", "label": "Haze physics (β vs depth)", "pm25": cal["pm25"], "sigma": round(sig_phys, 3)})
    comps.append({"name": "haze_index", "label": "Scale-free haze index", "pm25": round(haze_index_pm(phys, rh), 1), "sigma": 0.55,
                  "index": round(haze_index(phys), 3)})
    if scene.get("by") == "llm" and scene.get("haze_grade") in GRADE_PM:
        comps.append({"name": "visual_grade", "label": f"AI visual grade: {scene['haze_grade']}", "pm25": GRADE_PM[scene["haze_grade"]], "sigma": 0.65})
    lm = _learned_model()
    if lm is not None:
        model, info = lm
        row = feature_row(phys, rh, hour)
        try:
            x = [[row.get(f, 0.0) for f in info["features"]]]
            pm = float(math.exp(model.predict(x)[0]))
            comps.append({"name": "learned", "label": "Trained ML model", "pm25": round(min(max(pm, 2), 999), 1),
                          "sigma": float(info.get("residual_sigma", 0.45))})
        except Exception as exc:  # pragma: no cover
            log.warning("learned predict failed: %s", exc)
    w = [1 / c["sigma"] ** 2 for c in comps]
    W = sum(w)
    mu = sum(wi * math.log(max(c["pm25"], 1.0)) for wi, c in zip(w, comps)) / W
    for c, wi in zip(comps, w):
        c["weight"] = round(wi / W, 3)
    # estimators share the same pixels -> don't shrink below a floor
    sigma = max(1 / math.sqrt(W), 0.28)
    # disagreement between estimators widens the band
    spread = math.sqrt(sum(wi * (math.log(max(c["pm25"], 1)) - mu) ** 2 for wi, c in zip(w, comps)) / W)
    sigma = math.sqrt(sigma ** 2 + (0.5 * spread) ** 2)
    return {"pm25": round(math.exp(mu), 1), "sigma": round(sigma, 3), "components": comps, "calibration": cal}
