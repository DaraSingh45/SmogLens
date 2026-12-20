import json, os, sys
from pathlib import Path
os.environ["SMOGLENS_OFFLINE"] = "1"
os.environ["LLM_PROVIDER"] = "mock"
os.environ["DATA_DIR"] = str(Path(__file__).parent / "_data")
sys.path.insert(0, str(Path(__file__).parents[1]))
sys.path.insert(0, str(Path(__file__).parent))
import cv2
from fastapi.testclient import TestClient
from scene_fixture import scene, haze_gt
from app.main import app
from app.physics.haze import analyze_haze

client = TestClient(app)

def jpg(img):
    return cv2.imencode(".jpg", img)[1].tobytes()

def test_beta_monotonic():
    clear = scene(5)
    betas = [analyze_haze(haze_gt(clear, b), 400).beta_per_km for b in (0.0, 0.5, 1.5, 3.0, 6.0)]
    assert all(a < b for a, b in zip(betas, betas[1:])), betas

def test_health():
    r = client.get("/api/health"); assert r.status_code == 200; assert r.json()["llm"]["provider"] == "mock"

def test_analyze_end_to_end():
    clear = scene(3)
    files = [("files", (f"p{i}.jpg", jpg(haze_gt(clear, b)), "image/jpeg")) for i, b in enumerate((1.5, 1.8))]
    r = client.post("/api/analyze", files=files, data={"lat": "28.61", "lon": "77.21"})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["final"]["pm25"] > 0 and j["final"]["category"]
    assert j["final"]["low"] <= j["final"]["pm25"] <= j["final"]["high"]
    assert len(j["photos"]) == 2 and j["photos"][0]["images"]["heatmap"].startswith("data:image/jpeg")
    assert j["verdict"]["verdict"] in ("CONSISTENT", "FOG_DOMINANT", "PHOTO_UNRELIABLE", "LOCAL_SOURCE", "STATION_STALE", "MODEL_OUTDATED")
    assert j["insight"]["headline"]
    print(json.dumps({k: j[k] for k in ("final", "weights", "verdict", "coach", "insight", "timeline")}, indent=1)[:3000])

def test_readings_and_ask():
    r = client.get("/api/readings"); assert r.status_code == 200
    r = client.post("/api/ask", json={"question": "Where is the air worst?"}); assert r.status_code == 200
    assert r.json()["answer"]

def test_indoor_rejected_gracefully():
    import numpy as np
    img = (np.random.default_rng(1).integers(0, 255, (400, 400, 3))).astype("uint8")
    r = client.post("/api/analyze", files=[("files", ("x.jpg", jpg(img), "image/jpeg"))])
    assert r.status_code in (200, 422)
