"""beta (1/km) -> PM2.5 (µg/m³) calibration, with humidity (hygroscopic growth) correction.

Physics default:
    beta_ext [1/Mm] = beta_air + MEE * f(RH) * PM2.5
    f(RH) = (1 - RH)^-gamma          (particles swell in humid air)
A learned correction (scripts/train_calibration.py) can refine this from labelled photos
(e.g. the India/Nepal AQI image dataset + OpenAQ); it is loaded from models/calibration.json.
"""
from __future__ import annotations

import json
import logging
import math
from functools import lru_cache

from ..config import settings

log = logging.getLogger("smoglens.calibration")

BETA_AIR_PER_KM = 0.013   # Rayleigh scattering of clean air at ~550 nm
DEFAULT_MEE = 3.6         # m^2/g dry mass extinction efficiency for urban PM2.5
DEFAULT_GAMMA = 0.45
CAMERA_GAIN = 1.1         # envelope beta vs true extinction (validated on synthetic haze)
BETA_FLOOR = 0.25         # apparent beta of a clean scene from scene-colour bias (1/km)

FEATURES = ["log_pm_phys", "saturation", "contrast", "airlight_whiteness", "sky_fraction", "mean_transmission", "rh"]


def hygroscopic_factor(rh_percent: float | None, gamma: float = DEFAULT_GAMMA) -> float:
    if rh_percent is None:
        rh_percent = 60.0
    rh = min(max(rh_percent, 0.0), 97.0) / 100.0
    return (1.0 - rh) ** (-gamma)


@lru_cache(maxsize=1)
def _learned() -> dict | None:
    p = settings.calibration_path
    if p.is_file():
        try:
            cfg = json.loads(p.read_text())
            log.info("Loaded learned calibration %s", p)
            return cfg
        except Exception as exc:  # pragma: no cover
            log.warning("Bad calibration file: %s", exc)
    return None


def beta_to_pm25(beta_per_km: float, rh_percent: float | None, features: dict | None = None) -> dict:
    cfg = _learned() or {}
    mee = cfg.get("mee", DEFAULT_MEE)
    gamma = cfg.get("gamma", DEFAULT_GAMMA)
    gain = cfg.get("gain", CAMERA_GAIN)
    floor = cfg.get("beta_floor", BETA_FLOOR)
    f_rh = hygroscopic_factor(rh_percent, gamma)
    x = (beta_per_km - floor) * gain
    beta_true = 0.08 * math.log1p(math.exp(x / 0.08)) + BETA_AIR_PER_KM   # soft floor: no hard collapse to zero
    beta_aer_mm = max(0.0, beta_true - BETA_AIR_PER_KM) * 1000.0 + 15.0
    pm_phys = max(2.0, beta_aer_mm / (mee * f_rh))
    method = "physics"
    pm = pm_phys
    extra_sigma = 0.0
    if cfg.get("weights") and features is not None:
        x = {
            "log_pm_phys": math.log(pm_phys),
            "saturation": features.get("saturation", 0.3),
            "contrast": features.get("contrast", 0.2),
            "airlight_whiteness": features.get("airlight_whiteness", 0.9),
            "sky_fraction": features.get("sky_fraction", 0.2),
            "mean_transmission": features.get("mean_transmission", 0.6),
            "rh": (rh_percent or 60.0) / 100.0,
        }
        w = cfg["weights"]
        z = w[0] + sum(w[i + 1] * x[name] for i, name in enumerate(cfg.get("feature_names", FEATURES)))
        pm = float(math.exp(z))
        method = "learned"
        extra_sigma = cfg.get("residual_sigma", 0.0)
    return {
        "pm25": round(min(pm, 999.0), 1),
        "pm25_physics": round(min(pm_phys, 999.0), 1),
        "f_rh": round(f_rh, 3),
        "beta_corrected_per_km": round(beta_true, 4),
        "visibility_km": round(min(3.912 / max(beta_true, 1e-3), 99.0), 2),
        "method": method,
        "extra_sigma": extra_sigma,
    }
