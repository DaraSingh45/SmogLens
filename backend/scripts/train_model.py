"""Train SmogLens' photo -> PM2.5 ML model on real labelled photos.

Recommended data: Kaggle "Air Pollution Image Dataset from India and Nepal" (12,240 photos, each with
the PM2.5 of its location and hour). Download + unzip it, then:

    python scripts/train_model.py --data "C:/path/to/Air Pollution Image Dataset"

The script finds the CSV and images by itself, runs the SmogLens physics engine on every photo
(~8-15 min for 12k photos on a laptop; use --limit for a quick run), trains a gradient-boosting
model on log(PM2.5), and evaluates it HONESTLY: the test set uses whole LOCATIONS the model never
saw (random splits leak near-duplicate frames and look unrealistically good).

Outputs backend/models/aqi_model.joblib + aqi_model.json. Restart the API: the model is used
automatically as one more estimator ("Trained ML model") in every scan.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import random
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.estimators import LEARNED_FEATURES, feature_row  # noqa: E402

IMG_EXT = {".jpg", ".jpeg", ".png", ".webp"}


def find_csv(data: Path) -> Path:
    cands = sorted(data.rglob("*.csv"), key=lambda p: p.stat().st_size, reverse=True)
    for c in cands:
        head = c.open(encoding="utf-8-sig", errors="ignore").readline().lower()
        if "filename" in head and ("pm2.5" in head or "pm25" in head):
            return c
    sys.exit("No CSV with Filename and PM2.5 columns found under --data")


def _features(args):
    path, rh, hour = args
    import cv2

    from app.physics.haze import analyze_haze

    img = cv2.imread(str(path))
    if img is None:
        return None
    if max(img.shape[:2]) < 400:  # the dataset is 224x224: upscale so the 15px dark-channel patch behaves like on phone photos
        img = cv2.resize(img, (448, 448), interpolation=cv2.INTER_CUBIC)
    phys = analyze_haze(img, 400.0).public()
    row = feature_row(phys, rh, hour)
    return [row.get(f, 0.0) for f in LEARNED_FEATURES]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", help="dataset folder (CSV + images anywhere inside)")
    ap.add_argument("--csv")
    ap.add_argument("--images")
    ap.add_argument("--limit", type=int, default=0, help="use at most N photos (0 = all)")
    ap.add_argument("--workers", type=int, default=0)
    ap.add_argument("--out", default=str(ROOT / "models"))
    a = ap.parse_args()

    data = Path(a.data) if a.data else None
    csv_path = Path(a.csv) if a.csv else find_csv(data)
    img_root = Path(a.images) if a.images else (data or csv_path.parent)
    print("CSV:", csv_path)
    index = {}
    for p in img_root.rglob("*"):
        if p.suffix.lower() in IMG_EXT:
            index.setdefault(p.name, p)
    print(f"{len(index)} images found under {img_root}")

    rows = list(csv.DictReader(csv_path.open(newline="", encoding="utf-8-sig", errors="ignore")))
    norm = lambda d, *ks: next((d[k] for k in d if k and k.strip().lower() in ks and d[k] not in (None, "")), None)  # noqa: E731
    items = []
    for r in rows:
        fn = norm(r, "filename", "image", "file")
        pm = norm(r, "pm2.5", "pm25", "pm2_5")
        if not fn or not pm or Path(fn).name not in index:
            continue
        try:
            pm = float(pm)
        except ValueError:
            continue
        if not (1 <= pm <= 999):
            continue
        hour = norm(r, "hour")
        rh = norm(r, "rh", "humidity")
        items.append({"path": index[Path(fn).name], "pm": pm, "loc": norm(r, "location", "station", "site") or "all",
                      "hour": float(hour) if hour not in (None, "") else None, "rh": float(rh) if rh else 60.0})
    if len(items) < 100:
        sys.exit(f"Only {len(items)} labelled photos matched. Check the paths.")
    random.Random(0).shuffle(items)
    if a.limit:
        items = items[: a.limit]
    print(f"{len(items)} labelled photos, {len({i['loc'] for i in items})} locations. Extracting physics features...")

    t0 = time.time()
    feats = []
    with ProcessPoolExecutor(max_workers=a.workers or None) as ex:
        for k, f in enumerate(ex.map(_features, [(i["path"], i["rh"], i["hour"]) for i in items], chunksize=16)):
            feats.append(f)
            if k % 500 == 0:
                print(f"  {k}/{len(items)}  ({time.time() - t0:.0f}s)", flush=True)
    keep = [k for k, f in enumerate(feats) if f is not None]
    X = np.array([feats[k] for k in keep], dtype=float)
    y = np.log(np.array([items[k]["pm"] for k in keep]))
    groups = np.array([items[k]["loc"] for k in keep])

    from sklearn.ensemble import HistGradientBoostingRegressor
    from sklearn.model_selection import GroupKFold

    def model():
        return HistGradientBoostingRegressor(max_iter=400, learning_rate=0.05, max_leaf_nodes=31,
                                             min_samples_leaf=30, l2_regularization=1.0, random_state=0)

    def category(pm):
        for hi, name in ((30, "Good"), (60, "Satisfactory"), (90, "Moderate"), (120, "Poor"), (250, "Very Poor")):
            if pm <= hi:
                return name
        return "Severe"

    n_groups = len(set(groups))
    pred = np.zeros_like(y)
    if n_groups >= 3:
        cv = GroupKFold(n_splits=min(5, n_groups))
        split_desc = "held-out LOCATIONS (GroupKFold)"
        splits = cv.split(X, y, groups)
    else:
        idx = np.arange(len(y))
        cut = int(len(y) * 0.8)
        splits = [(idx[:cut], idx[cut:])]
        split_desc = "80/20 split (only 1-2 locations in data)"
    tested = np.zeros(len(y), bool)
    for tr, te in splits:
        m = model().fit(X[tr], y[tr])
        pred[te] = m.predict(X[te])
        tested[te] = True
    yt, pt = np.exp(y[tested]), np.exp(pred[tested])
    mae = float(np.mean(np.abs(pt - yt)))
    r2 = float(1 - np.sum((pred[tested] - y[tested]) ** 2) / np.sum((y[tested] - y[tested].mean()) ** 2))
    cat_acc = float(np.mean([category(a) == category(b) for a, b in zip(pt, yt)]))
    within1 = float(np.mean([abs(["Good", "Satisfactory", "Moderate", "Poor", "Very Poor", "Severe"].index(category(a)) -
                                 ["Good", "Satisfactory", "Moderate", "Poor", "Very Poor", "Severe"].index(category(b))) <= 1
                             for a, b in zip(pt, yt)]))
    resid = float(np.std(pred[tested] - y[tested]))
    print(f"\nEvaluation on {split_desc}: n={tested.sum()}")
    print(f"  MAE = {mae:.1f} ug/m3   R2(log) = {r2:.3f}   exact AQI category = {cat_acc:.1%}   within one category = {within1:.1%}")

    final = model().fit(X, y)
    import joblib

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    joblib.dump(final, out / "aqi_model.joblib")
    (out / "aqi_model.json").write_text(json.dumps({
        "features": LEARNED_FEATURES, "residual_sigma": round(max(resid, 0.3), 3), "n_train": int(len(y)),
        "metrics": {"mae": round(mae, 1), "r2_log": round(r2, 3), "category_accuracy": round(cat_acc, 3),
                    "within_one_category": round(within1, 3), "split": split_desc},
        "trained_at": time.strftime("%Y-%m-%d %H:%M"), "dataset": str(csv_path.name),
        "sklearn_version": __import__("sklearn").__version__}, indent=2))
    print("Saved", out / "aqi_model.joblib", "- restart the API to use it.")


if __name__ == "__main__":
    main()
