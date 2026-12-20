"""Accuracy guards: hazy photos must never collapse to 'Good' because of a wrong distance guess,
clean photos must stay low, and auto-calibration must learn from station-matched scans."""
import asyncio, os, sys
from pathlib import Path
os.environ["SMOGLENS_OFFLINE"] = "1"; os.environ["LLM_PROVIDER"] = "mock"
os.environ["DATA_DIR"] = str(Path(__file__).parent / "_data")
sys.path.insert(0, str(Path(__file__).parents[1])); sys.path.insert(0, str(Path(__file__).parent))
import cv2
from scene_fixture import scene, haze_gt
from app.aqi import pm25_to_aqi
from app.estimators import estimate_photo
from app.physics.haze import analyze_haze

SCENE = {"by": "heuristic", "lighting": "daylight_clear", "obstructions": [], "edited_or_filtered": False, "depth_quality": "good"}


def test_heavy_smog_never_reads_good_even_with_wrong_distance():
    img = haze_gt(scene(5), 2.5)
    for far in (400, 1500):
        e = estimate_photo(analyze_haze(img, far).public(), SCENE, 65, 9)
        assert pm25_to_aqi(e["pm25"])["category"] in ("Poor", "Very Poor", "Severe"), (far, e["pm25"])


def test_clean_scene_stays_low():
    e = estimate_photo(analyze_haze(scene(5), 400).public(), SCENE, 50, 12)
    assert e["pm25"] < 60, e["pm25"]


def test_monotonic_ensemble():
    vals = [estimate_photo(analyze_haze(haze_gt(scene(3), b), 1500).public(), SCENE, 60, 10)["pm25"] for b in (0.0, 0.5, 1.5, 3.0)]
    assert all(a < b for a, b in zip(vals, vals[1:])), vals


def test_autocal_learns_from_stations():
    from app import autocal, pipeline
    from app.context import sources as s
    p = Path(os.environ["DATA_DIR"]) / "autocal.json"
    if p.exists():
        p.unlink()

    async def st(lat, lon):
        return [{"name": "Test station", "pm25": 600.0, "distance_km": 1.0, "age_hours": 0.5}]
    orig = s.get_stations
    s.get_stations = st
    try:
        img = cv2.imencode(".jpg", haze_gt(scene(4), 1.2))[1].tobytes()
        first = asyncio.run(pipeline.analyze([img], 28.6, 77.2))
        for _ in range(4):
            asyncio.run(pipeline.analyze([img], 28.6, 77.2))
        c = autocal.correction()
        assert c["n"] >= 4 and c["factor"] > 1.3, c
        last = asyncio.run(pipeline.analyze([img], 28.6, 77.2))
        assert last["sources"]["photos"]["pm25"] > first["sources"]["photos"]["pm25"] * 1.3
    finally:
        s.get_stations = orig
        if p.exists():
            p.unlink()
