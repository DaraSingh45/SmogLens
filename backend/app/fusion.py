"""Bayesian (inverse-variance, log-space) fusion of photo estimates with context priors.

The Reasoning Verifier (an LLM agent) picks ONE verdict from a fixed set; each verdict maps
to pre-defined, tested uncertainty multipliers below. The LLM never edits numbers itself.
"""
from __future__ import annotations

import math

VERDICT_RULES = {
    "CONSISTENT": {},
    "LOCAL_SOURCE": {"photos": 0.8, "station": 1.7, "model": 1.7, "crowd": 1.2},
    "STATION_STALE": {"station": 3.0},
    "FOG_DOMINANT": {"photos": 1.9, "model": 0.85},
    "PHOTO_UNRELIABLE": {"photos": 2.6},
    "MODEL_OUTDATED": {"model": 2.0},
}
VERDICTS = list(VERDICT_RULES)


def combine_photos(photo_estimates: list[dict]) -> dict | None:
    """photo_estimates: [{pm25, sigma}] for usable photos."""
    pts = [p for p in photo_estimates if p.get("pm25") and p.get("sigma")]
    if not pts:
        return None
    w = [1 / p["sigma"] ** 2 for p in pts]
    mu = sum(wi * math.log(max(p["pm25"], 1.0)) for wi, p in zip(w, pts)) / sum(w)
    sig = 1 / math.sqrt(sum(w))
    # photos from one place/time share calibration error -> don't let N photos shrink sigma below a floor
    sig = max(sig, 0.18)
    return {"pm25": math.exp(mu), "sigma": sig, "n": len(pts)}


def fuse(sources: dict[str, dict], verdict: str = "CONSISTENT") -> dict:
    """sources: name -> {pm25, sigma, label}. Returns fused estimate with weights."""
    mult = VERDICT_RULES.get(verdict, {})
    items = []
    for name, s in sources.items():
        if not s or s.get("pm25") is None or s["pm25"] <= 0:
            continue
        sig = s["sigma"] * mult.get(name, 1.0)
        items.append((name, s, sig))
    if not items:
        return {"pm25": None, "sigma": None, "weights": {}}
    w = {n: 1 / sig ** 2 for n, _s, sig in items}
    W = sum(w.values())
    mu = sum(w[n] * math.log(s["pm25"]) for n, s, _ in items) / W
    sig = 1 / math.sqrt(W)
    # Birge-ratio inflation when sources disagree more than their errors allow
    if len(items) > 1:
        chi2 = sum(w[n] * (math.log(s["pm25"]) - mu) ** 2 for n, s, _ in items) / (len(items) - 1)
        if chi2 > 1:
            sig *= math.sqrt(chi2)
    pm = math.exp(mu)
    return {
        "pm25": round(pm, 1),
        "sigma": round(sig, 3),
        "low": round(math.exp(mu - sig), 1),
        "high": round(math.exp(mu + sig), 1),
        "weights": {n: round(w[n] / W, 3) for n in w},
        "effective_sigma": {n: round(sig_i, 3) for n, _s, sig_i in items},
    }


def station_sigma(st: dict) -> float:
    age = st.get("age_hours") or 0.0
    return 0.22 + 0.035 * st.get("distance_km", 5) + (0.15 if age > 3 else 0) + (0.6 if age > 8 else 0)
