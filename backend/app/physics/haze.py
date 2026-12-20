"""Physics-based haze measurement from a single photo.

Atmospheric scattering model:
    I(x) = J(x) t(x) + A (1 - t(x)),   t(x) = exp(-beta * d(x))

1. Airlight A and transmission t(x) via the dark-channel prior (He et al.), refined
   with a guided filter.
2. Depth d(x) from depth.py (Depth Anything V2 or a geometric prior), scaled to metres.
3. beta (extinction coefficient, 1/km) by robust regression of -ln t against d.
   The intercept absorbs the constant dark-channel bias, so the slope isolates haze
   from scene distance: this is why non-sky photos work.
4. Outputs: beta +- uncertainty, visibility, colour cues for fog vs smog,
   a haze heat-map and a dehazed "clean air" rendering.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np

from .depth import DepthResult, estimate_depth, to_metric

PROC_MAX = 640


@dataclass
class HazeResult:
    beta_per_km: float
    sigma_log: float
    visibility_km: float
    airlight: list
    airlight_whiteness: float      # 1 = neutral grey/white, lower = tinted
    airlight_warmth: float         # R/B of airlight, >1 = yellow/brown
    mean_transmission: float
    contrast: float
    saturation: float
    sky_fraction: float
    valid_fraction: float
    depth_range_m: list
    depth_backend: str
    fit_r2: float
    far_transmission: float = 1.0   # transmission of the farthest visible scene (scale-free haze signal)
    dark_channel_mean: float = 0.0
    sky_brightness: float = 0.0
    horizon_contrast: float = 0.0
    heatmap_jpeg: bytes = field(repr=False, default=b"")
    dehazed_jpeg: bytes = field(repr=False, default=b"")
    preview_jpeg: bytes = field(repr=False, default=b"")

    def public(self) -> dict:
        d = {k: v for k, v in self.__dict__.items() if not k.endswith("_jpeg")}
        return d


def decode_image(data: bytes) -> np.ndarray:
    arr = np.frombuffer(data, np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("Could not decode image")
    return img


def resize_max(img: np.ndarray, max_side: int = PROC_MAX) -> np.ndarray:
    h, w = img.shape[:2]
    s = max_side / max(h, w)
    if s < 1:
        img = cv2.resize(img, (int(w * s), int(h * s)), interpolation=cv2.INTER_AREA)
    return img


def _dark_channel(img_f: np.ndarray, size: int = 15) -> np.ndarray:
    mn = img_f.min(axis=2)
    return cv2.erode(mn, cv2.getStructuringElement(cv2.MORPH_RECT, (size, size)))


def _airlight(img_f: np.ndarray, dark: np.ndarray, sky: np.ndarray) -> np.ndarray:
    flat = dark.reshape(-1)
    n = max(10, int(flat.size * 0.001))
    idx = np.argpartition(flat, -n)[-n:]
    cand = img_f.reshape(-1, 3)[idx]
    A = np.median(cand, axis=0)
    if sky.mean() > 0.03:  # blend with sky colour, which is a good airlight estimate
        A = 0.5 * A + 0.5 * np.median(img_f[sky], axis=0)
    return np.clip(A, 0.35, 1.0)


def _guided(guide: np.ndarray, src: np.ndarray, r: int = 32, eps: float = 1e-3) -> np.ndarray:
    try:
        return cv2.ximgproc.guidedFilter(guide.astype(np.float32), src.astype(np.float32), r, eps)
    except Exception:  # opencv without contrib
        return cv2.GaussianBlur(src, (0, 0), r / 3)


def _robust_slope(x: np.ndarray, y: np.ndarray, w: np.ndarray) -> tuple[float, float, float, float]:
    """Iteratively re-weighted (Huber) weighted least squares of y = b*x + c.
    Returns slope, intercept, standard error of slope, r2."""
    b, c = 0.0, 0.0
    ww = w.copy()
    for _ in range(6):
        W = ww.sum()
        xm, ym = (ww * x).sum() / W, (ww * y).sum() / W
        sxx = (ww * (x - xm) ** 2).sum()
        if sxx <= 1e-12:
            return 0.0, float(ym), 1e9, 0.0
        b = (ww * (x - xm) * (y - ym)).sum() / sxx
        c = ym - b * xm
        res = y - (b * x + c)
        s = 1.4826 * np.median(np.abs(res)) + 1e-6
        k = 1.345 * s
        ww = w * np.where(np.abs(res) <= k, 1.0, k / (np.abs(res) + 1e-9))
    res = y - (b * x + c)
    W = ww.sum()
    n_eff = W ** 2 / (ww ** 2).sum()
    sigma2 = (ww * res ** 2).sum() / max(W, 1e-9)
    se = float(np.sqrt(sigma2 / max(sxx, 1e-12)) * np.sqrt(W / max(n_eff - 2, 1.0)))
    ss_tot = (ww * (y - ym) ** 2).sum() + 1e-12
    r2 = float(max(0.0, 1 - (ww * res ** 2).sum() / ss_tot))
    return float(b), float(c), se, r2


def _encode(img: np.ndarray, q: int = 84) -> bytes:
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, q])
    return buf.tobytes() if ok else b""


def _heatmap(bgr: np.ndarray, haze: np.ndarray) -> np.ndarray:
    h8 = np.clip(haze * 255, 0, 255).astype(np.uint8)
    cmap = cv2.applyColorMap(h8, cv2.COLORMAP_INFERNO)
    gray = cv2.cvtColor(cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR)
    return cv2.addWeighted(gray, 0.35, cmap, 0.65, 0)


def _dehaze(img_f: np.ndarray, t: np.ndarray, A: np.ndarray) -> np.ndarray:
    tt = np.maximum(t, 0.18)[..., None]
    J = (img_f - A) / tt + A
    J = np.clip(J, 0, 1)
    # gentle local-contrast boost so the "clean air" view reads well
    J8 = (J * 255).astype(np.uint8)
    lab = cv2.cvtColor(J8, cv2.COLOR_BGR2LAB)
    clahe = cv2.createCLAHE(clipLimit=1.6, tileGridSize=(8, 8))
    lab[..., 0] = clahe.apply(lab[..., 0])
    return cv2.cvtColor(lab, cv2.COLOR_LAB2BGR)


def analyze_haze(bgr_full: np.ndarray, far_distance_m: float = 400.0, depth: DepthResult | None = None) -> HazeResult:
    bgr = resize_max(bgr_full)
    img_f = bgr.astype(np.float32) / 255.0
    depth = depth or estimate_depth(bgr)
    sky = depth.sky

    dark = _dark_channel(img_f)
    A = _airlight(img_f, dark, sky)
    norm = img_f / A[None, None, :]
    t_raw = 1.0 - 0.95 * _dark_channel(norm)
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255.0
    t = np.clip(_guided(gray, t_raw.astype(np.float32)), 0.02, 1.0)

    d_m = to_metric(depth.rel, far_distance_m)
    d_km = d_m / 1000.0

    valid = (~sky) & (t > 0.04) & (t < 0.985) & (depth.rel > 0.12)
    # ignore saturated highlights and very dark pixels
    valid &= (gray > 0.04) & (gray < 0.97)
    valid_fraction = float(valid.mean())

    beta, se, r2 = 0.0, 1e9, 0.0
    if valid.sum() > 200:
        # Upper-envelope regression: the dark-channel estimate only ever UNDER-estimates t
        # (bright scene colours look like haze), so in each depth bin the least-hazy pixels
        # (high percentile of t) are the ones closest to the true transmission.
        dv = d_km[valid].astype(np.float64)
        tv = t_raw[valid].astype(np.float64)
        edges = np.unique(np.quantile(dv, np.linspace(0, 1, 15)))
        xs_, ys_, ws_ = [], [], []
        for lo, hi in zip(edges[:-1], edges[1:]):
            m = (dv >= lo) & (dv <= hi)
            if m.sum() < 40:
                continue
            t_env = float(np.percentile(tv[m], 90))
            xs_.append(float(np.median(dv[m])))
            ys_.append(-np.log(max(t_env, 0.03)))
            ws_.append(np.sqrt(m.sum()))
        if len(xs_) >= 3:
            X, Y, Wt = np.array(xs_), np.array(ys_), np.array(ws_)
            # Through-origin fit on the far half of the depth range: near pixels carry almost
            # no haze signal but a lot of scene-colour bias.
            far_m = X >= np.percentile(X, 45)
            Xf, Yf, Wf = X[far_m], Y[far_m], Wt[far_m] * X[far_m]
            beta = float((Wf * Xf * Yf).sum() / max((Wf * Xf * Xf).sum(), 1e-12))
            res = Yf - beta * Xf
            se = float(np.sqrt((Wf * res ** 2).sum() / max(Wf.sum(), 1e-9)) / max(np.sqrt((Wf * Xf * Xf).sum() / max(Wf.sum(), 1e-9)), 1e-6))
            _b, _c, _se, r2 = _robust_slope(X, Y, Wt)
    if beta <= 0.01:
        # Fallback: median of -ln t / d over far pixels
        far = valid & (depth.rel > 0.6)
        if far.sum() > 50:
            beta = float(np.median(-np.log(t[far]) / d_km[far]))
            se = beta * 0.8
        else:
            beta, se = 0.05, 0.5
    beta = float(np.clip(beta, 0.02, 40.0))

    # uncertainty in log space: fit error + depth backend + metric scale + coverage
    d_valid = d_m[valid] if valid.any() else np.array([1.0, 2.0])
    span = float(np.log(np.percentile(d_valid, 95) / max(np.percentile(d_valid, 5), 1.0)))
    sigma = np.sqrt(
        (se / beta) ** 2 * 0.25
        + depth.sigma ** 2
        + 0.30 ** 2  # metric-scale uncertainty (far-distance estimate)
        + (0.6 / max(span, 0.3)) ** 2 * 0.15
        + (0.4 if valid_fraction < 0.15 else 0.0) ** 2
    )
    sigma = float(np.clip(sigma, 0.22, 1.4))

    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    sat = float(hsv[..., 1].mean() / 255.0)
    contrast = float(gray.std())
    whiteness = float(1.0 - (A.max() - A.min()) / (A.max() + 1e-6))
    warmth = float(A[2] / (A[0] + 1e-6))  # BGR order: R/B

    haze_density = np.clip(1.0 - t, 0, 1)
    preview = bgr
    far_mask = (~sky) & (depth.rel > 0.55) & (gray > 0.04) & (gray < 0.97)
    if far_mask.sum() < 200:
        far_mask = (~sky) & (depth.rel > 0.35)
    t_far = float(np.percentile(t_raw[far_mask], 75)) if far_mask.sum() > 50 else float(t.mean())
    band = slice(max(0, depth.horizon_row - 25), min(bgr.shape[0], depth.horizon_row + 25))
    hc = float(gray[band].std()) if gray[band].size else contrast
    sky_b = float(gray[sky].mean()) if sky.any() else float(np.percentile(gray, 95))
    return HazeResult(
        beta_per_km=round(beta, 4),
        sigma_log=round(sigma, 3),
        visibility_km=round(3.912 / beta, 2),
        airlight=[round(float(v), 3) for v in A[::-1]],  # RGB
        airlight_whiteness=round(whiteness, 3),
        airlight_warmth=round(warmth, 3),
        mean_transmission=round(float(t[~sky].mean() if (~sky).any() else t.mean()), 3),
        contrast=round(contrast, 4),
        saturation=round(sat, 4),
        sky_fraction=round(float(sky.mean()), 3),
        valid_fraction=round(valid_fraction, 3),
        depth_range_m=[round(float(np.percentile(d_valid, 5)), 1), round(float(np.percentile(d_valid, 95)), 1)],
        depth_backend=depth.backend,
        fit_r2=round(r2, 3),
        far_transmission=round(t_far, 3),
        dark_channel_mean=round(float(dark.mean()), 4),
        sky_brightness=round(sky_b, 3),
        horizon_contrast=round(hc, 4),
        heatmap_jpeg=_encode(_heatmap(bgr, haze_density)),
        dehazed_jpeg=_encode(_dehaze(img_f, t, A)),
        preview_jpeg=_encode(preview),
    )


def synthesize_haze(clear_bgr: np.ndarray, beta_per_km: float, far_m: float = 400.0, A=(0.82, 0.80, 0.78)) -> np.ndarray:
    """Render physically correct haze onto a clear image (used by tests & data augmentation)."""
    img = resize_max(clear_bgr).astype(np.float32) / 255.0
    dep = estimate_depth(resize_max(clear_bgr))
    d_km = to_metric(dep.rel, far_m) / 1000.0
    d_km = np.where(dep.sky, 50.0, d_km)
    t = np.exp(-beta_per_km * d_km)[..., None]
    Aa = np.array(A, np.float32)[::-1]
    out = img * t + Aa * (1 - t)
    return (np.clip(out, 0, 1) * 255).astype(np.uint8)
