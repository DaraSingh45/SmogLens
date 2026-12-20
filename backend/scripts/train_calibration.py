"""Learn the photo -> PM2.5 calibration from a labelled image dataset.

Works with the public "Air Pollution Image Dataset from India and Nepal" (Kaggle, 12,240 images
with PM2.5 labels) or any folder of photos + CSV with columns  Filename, PM2.5  (optional: RH).

    python scripts/train_calibration.py --csv path/to/IND_and_Nep_AQI_Dataset.csv --images path/to/Combined_Dataset

It runs the SmogLens physics engine on every image, fits a ridge regression on log(PM2.5) over
physics + colour features (see app/physics/calibration.py FEATURES), reports held-out accuracy and
writes models/calibration.json, which the API loads automatically.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import random
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.aqi import category_for  # noqa: E402
from app.physics.calibration import FEATURES, beta_to_pm25  # noqa: E402
from app.physics.haze import analyze_haze  # noqa: E402


def feats(path: Path, rh: float) -> list[float] | None:
    img = cv2.imread(str(path))
    if img is None:
        return None
    r = analyze_haze(img, 400.0).public()
    phys = beta_to_pm25(r["beta_per_km"], rh, None)
    x = {"log_pm_phys": math.log(phys["pm25_physics"]), "saturation": r["saturation"], "contrast": r["contrast"],
         "airlight_whiteness": r["airlight_whiteness"], "sky_fraction": r["sky_fraction"],
         "mean_transmission": r["mean_transmission"], "rh": rh / 100}
    return [x[f] for f in FEATURES]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", required=True)
    ap.add_argument("--images", required=True)
    ap.add_argument("--limit", type=int, default=4000)
    ap.add_argument("--alpha", type=float, default=1.0, help="ridge strength")
    ap.add_argument("--out", default=str(Path(__file__).resolve().parents[1] / "models" / "calibration.json"))
    a = ap.parse_args()

    index = {p.name: p for p in Path(a.images).rglob("*") if p.suffix.lower() in (".jpg", ".jpeg", ".png")}
    rows = list(csv.DictReader(open(a.csv, newline="", encoding="utf-8-sig")))
    random.Random(0).shuffle(rows)
    X, y = [], []
    for i, row in enumerate(rows[: a.limit]):
        fn = row.get("Filename") or row.get("filename") or row.get("image")
        pm = row.get("PM2.5") or row.get("pm25") or row.get("PM25")
        if not fn or not pm or fn not in index:
            continue
        try:
            pm = float(pm)
        except ValueError:
            continue
        if pm <= 0:
            continue
        rh = float(row.get("RH") or row.get("rh") or 60)
        f = feats(index[fn], rh)
        if f:
            X.append(f)
            y.append(math.log(pm))
        if i % 200 == 0:
            print(f"{i} images processed, {len(X)} usable", flush=True)
    if len(X) < 50:
        sys.exit("Not enough labelled images found. Check --csv/--images paths.")
    X, y = np.array(X), np.array(y)
    n = len(y)
    cut = int(n * 0.8)
    Xa = np.hstack([np.ones((n, 1)), X])
    mu, sd = Xa[:cut, 1:].mean(0), Xa[:cut, 1:].std(0) + 1e-9
    Z = Xa.copy()
    Z[:, 1:] = (Xa[:, 1:] - mu) / sd
    I = np.eye(Z.shape[1]); I[0, 0] = 0
    wz = np.linalg.solve(Z[:cut].T @ Z[:cut] + a.alpha * I, Z[:cut].T @ y[:cut])
    # fold standardisation back into raw-feature weights
    w = np.empty_like(wz)
    w[1:] = wz[1:] / sd
    w[0] = wz[0] - (wz[1:] * mu / sd).sum()
    pred = Xa @ w
    te = slice(cut, n)
    resid = y[te] - pred[te]
    mae = float(np.mean(np.abs(np.exp(pred[te]) - np.exp(y[te]))))
    r2 = float(1 - (resid ** 2).sum() / ((y[te] - y[te].mean()) ** 2).sum())
    cat_acc = float(np.mean([category_for(math.exp(p)) == category_for(math.exp(t)) for p, t in zip(pred[te], y[te])]))
    base = float(np.mean(np.abs(np.exp(X[te, 0]) - np.exp(y[te]))))
    print(f"\nheld-out n={n - cut}  MAE={mae:.1f} ug/m3 (physics-only {base:.1f})  R2(log)={r2:.3f}  category accuracy={cat_acc:.1%}")
    out = {"weights": [float(v) for v in w], "feature_names": FEATURES, "residual_sigma": float(resid.std()),
           "metrics": {"mae": mae, "r2_log": r2, "category_accuracy": cat_acc, "n_train": cut, "n_test": n - cut}}
    Path(a.out).write_text(json.dumps(out, indent=2))
    print("wrote", a.out)


if __name__ == "__main__":
    main()
