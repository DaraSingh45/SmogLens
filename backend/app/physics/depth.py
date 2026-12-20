"""Relative depth estimation.

Two back-ends:
  * ONNX Depth Anything V2 (small) if the model file and onnxruntime are present
    (run scripts/download_depth_model.py once).
  * A geometric outdoor-scene prior (horizon + sky detection) that needs nothing.

Both return relative depth r in [0, 1] (0 = near, 1 = far), a sky mask, and the
expected uncertainty of the depth back-end (used by the uncertainty model).
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

import cv2
import numpy as np

from ..config import settings

log = logging.getLogger("smoglens.depth")

_onnx_session = None
_onnx_checked = False


@dataclass
class DepthResult:
    rel: np.ndarray          # float32 HxW, 0 near .. 1 far
    sky: np.ndarray          # bool HxW
    backend: str             # "depth-anything-v2" | "geometric-prior"
    sigma: float             # log-depth uncertainty of this backend
    horizon_row: int


def detect_sky(bgr: np.ndarray) -> np.ndarray:
    """Sky = bright, smooth, low-saturation/bluish region connected to the top edge."""
    h, w = bgr.shape[:2]
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    lap = cv2.Laplacian(cv2.GaussianBlur(gray, (5, 5), 0), cv2.CV_32F)
    texture = cv2.blur(np.abs(lap), (15, 15))
    v = hsv[..., 2].astype(np.float32)
    s = hsv[..., 1].astype(np.float32)
    bright_thr = max(110.0, float(np.percentile(v, 60)))
    cand = (v >= bright_thr) & (texture < 6.0) & ((s < 90) | ((hsv[..., 0] > 85) & (hsv[..., 0] < 135)))
    cand[int(h * 0.75):, :] = False
    cand = cv2.morphologyEx(cand.astype(np.uint8), cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    n, labels = cv2.connectedComponents(cand)
    sky = np.zeros((h, w), bool)
    top_labels = set(np.unique(labels[0, :]).tolist()) - {0}
    for lab in top_labels:
        comp = labels == lab
        if comp.sum() > 0.01 * h * w:
            sky |= comp
    return sky


def _horizon_row(sky: np.ndarray) -> int:
    h = sky.shape[0]
    rows = sky.mean(axis=1)
    if rows.max() < 0.05:
        return int(h * 0.38)
    # lowest row where sky is still visible between objects
    idx = np.where(rows > 0.03)[0]
    return int(np.clip(idx.max() if len(idx) else h * 0.38, h * 0.15, h * 0.7))


def _geometric_prior(bgr: np.ndarray, sky: np.ndarray) -> DepthResult:
    h, w = bgr.shape[:2]
    hor = _horizon_row(sky)
    ys = np.arange(h, dtype=np.float32)[:, None]
    rel = 1.0 - np.clip((ys - hor) / max(1.0, (h - hor)), 0.0, 1.0)
    rel = np.repeat(rel, w, axis=1)
    # Objects standing above the horizon (buildings, trees) are roughly at horizon distance,
    # slightly nearer the more texture they show.
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    tex = cv2.blur(np.abs(cv2.Laplacian(gray, cv2.CV_32F)), (31, 31))
    tex_n = tex / (np.percentile(tex, 95) + 1e-6)
    above = ys < hor
    rel = np.where(above, 0.97 - 0.08 * np.clip(tex_n, 0, 1), rel)
    rel = cv2.GaussianBlur(rel.astype(np.float32), (0, 0), 7)
    return DepthResult(rel=np.clip(rel, 0, 1), sky=sky, backend="geometric-prior", sigma=0.45, horizon_row=hor)


def _get_onnx():
    global _onnx_session, _onnx_checked
    if _onnx_checked:
        return _onnx_session
    _onnx_checked = True
    path = settings.depth_model_path
    if not path.is_file():
        return None
    try:
        import onnxruntime as ort  # type: ignore

        _onnx_session = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
        log.info("Loaded depth model %s", path)
    except Exception as exc:  # pragma: no cover - optional path
        log.warning("Depth model unavailable (%s); using geometric prior", exc)
        _onnx_session = None
    return _onnx_session


def _onnx_depth(sess, bgr: np.ndarray, sky: np.ndarray) -> DepthResult:  # pragma: no cover - needs model
    h, w = bgr.shape[:2]
    rgb = cv2.cvtColor(cv2.resize(bgr, (518, 518), interpolation=cv2.INTER_CUBIC), cv2.COLOR_BGR2RGB)
    x = rgb.astype(np.float32) / 255.0
    x = (x - np.array([0.485, 0.456, 0.406], np.float32)) / np.array([0.229, 0.224, 0.225], np.float32)
    x = x.transpose(2, 0, 1)[None]
    inp = sess.get_inputs()[0].name
    disp = sess.run(None, {inp: x})[0].squeeze().astype(np.float32)
    disp = cv2.resize(disp, (w, h), interpolation=cv2.INTER_CUBIC)
    lo, hi = np.percentile(disp, 2), np.percentile(disp, 98)
    dn = np.clip((disp - lo) / (hi - lo + 1e-6), 0, 1)
    rel = 1.0 - dn  # disparity high = near
    model_sky = rel > 0.985
    sky2 = sky | (model_sky & (np.arange(h)[:, None] < h * 0.7))
    return DepthResult(rel=rel, sky=sky2, backend="depth-anything-v2", sigma=0.25, horizon_row=_horizon_row(sky2))


def estimate_depth(bgr: np.ndarray) -> DepthResult:
    sky = detect_sky(bgr)
    sess = _get_onnx()
    if sess is not None:
        try:
            return _onnx_depth(sess, bgr, sky)
        except Exception as exc:  # pragma: no cover
            log.warning("ONNX depth failed: %s", exc)
    return _geometric_prior(bgr, sky)


def to_metric(rel: np.ndarray, far_m: float, near_m: float = 4.0) -> np.ndarray:
    """Log-linear mapping of relative depth to metres (perspective-like)."""
    far_m = float(np.clip(far_m, 20.0, 5000.0))
    return near_m * np.power(far_m / near_m, rel)
