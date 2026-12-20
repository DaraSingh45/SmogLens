"""Exercise every agent's LLM path with a fake provider (validation + numeric guardrail)."""
import asyncio, json, os, sys
from pathlib import Path
os.environ["SMOGLENS_OFFLINE"] = "1"
os.environ["DATA_DIR"] = str(Path(__file__).parent / "_data")
os.environ["LLM_PROVIDER"] = "mock"
sys.path.insert(0, str(Path(__file__).parents[1])); sys.path.insert(0, str(Path(__file__).parent))
import cv2
from scene_fixture import scene, haze_gt
from app.llm import providers
from app import pipeline

class Fake(providers.BaseProvider):
    name, model = "fake", "fake-1"
    async def generate(self, system, prompt, images=None, json_mode=True, max_tokens=900):
        if "Scene Analyst" in system:
            return '```json\n{"outdoor": true, "depth_quality": "good", "est_far_distance_m": 450, "lighting": "overcast", "obstructions": [], "local_sources": ["bonfire_smoke"], "fog_cues": "yellow_brown_haze", "haze_grade": "heavy", "edited_or_filtered": false, "usable": true, "retake_hint": null, "scene_summary": "Street with distant buildings"}\n```'
        if "Reasoning Verifier" in system:
            return json.dumps({"verdict": "LOCAL_SOURCE", "reasons": ["Bonfire smoke visible"], "confidence": "high"})
        if "Capture Coach" in system:
            return json.dumps({"message": "Great shots! You're done."})
        if "Insight" in system:
            return json.dumps({"headline": "Very poor air", "why": ["Calm winds trap smoke", "Invented stat: 9876 cars"], "guidance": ["Wear an N95 mask"], "best_window": None, "confidence_note": "Range is wide"})
        return "{}"

def test_llm_agents():
    providers._provider = Fake()
    clear = scene(3)
    blobs = [cv2.imencode('.jpg', haze_gt(clear, 2.0))[1].tobytes()]
    out = asyncio.run(pipeline.analyze(blobs, 28.6, 77.2))
    assert out["photos"][0]["scene"]["by"] == "llm"
    assert out["verdict"]["verdict"] == "LOCAL_SOURCE" and out["verdict"]["by"] == "llm"
    assert out["coach"]["message"].startswith("Great")
    assert all("9876" not in w for w in out["insight"]["why"]), "guardrail must drop invented numbers"
    assert out["insight"]["dropped_claims"] >= 1
    providers._provider = None
