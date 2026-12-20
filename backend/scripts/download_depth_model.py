"""Download Depth Anything V2 (small, ONNX, Apache-2.0) for better depth maps.

Usage:  python scripts/download_depth_model.py [--out models/depth_anything_v2_small.onnx]
Then:   pip install onnxruntime    (SmogLens picks the model up automatically)
"""
import argparse
import sys
import urllib.request
from pathlib import Path

URL = "https://huggingface.co/onnx-community/depth-anything-v2-small/resolve/main/onnx/model.onnx"

ap = argparse.ArgumentParser()
ap.add_argument("--out", default=str(Path(__file__).resolve().parents[1] / "models" / "depth_anything_v2_small.onnx"))
ap.add_argument("--url", default=URL)
a = ap.parse_args()
out = Path(a.out)
out.parent.mkdir(parents=True, exist_ok=True)
if out.exists() and out.stat().st_size > 10_000_000:
    print("already present:", out); sys.exit(0)
print("downloading", a.url)
urllib.request.urlretrieve(a.url, out)
print("saved", out, f"{out.stat().st_size / 1e6:.1f} MB")
