"""Same-place / same-time / duplicate / age checks, from real EXIF bytes and from browser-sent JSON."""
import io, json, os, sys, time
from pathlib import Path
os.environ["SMOGLENS_OFFLINE"] = "1"; os.environ["LLM_PROVIDER"] = "mock"
os.environ["DATA_DIR"] = str(Path(__file__).parent / "_data")
sys.path.insert(0, str(Path(__file__).parents[1])); sys.path.insert(0, str(Path(__file__).parent))
from datetime import datetime, timedelta, timezone
import cv2
from PIL import Image
from fastapi.testclient import TestClient
from scene_fixture import scene, haze_gt
from app.main import app

client = TestClient(app)

def exif_jpeg(img_bgr, when: datetime, lat: float, lon: float) -> bytes:
    im = Image.fromarray(cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB))
    ex = Image.Exif()
    ex[271], ex[272] = "Google", "Pixel 9"
    sub = ex.get_ifd(0x8769); sub[36867] = when.strftime("%Y:%m:%d %H:%M:%S"); sub[36881] = "+05:30"
    def dms(v):
        v = abs(v); d = int(v); m = int((v - d) * 60); s = round(((v - d) * 60 - m) * 60, 2)
        return (float(d), float(m), float(s))
    gps = ex.get_ifd(0x8825); gps[1], gps[2], gps[3], gps[4] = "N", dms(lat), "E", dms(lon)
    buf = io.BytesIO(); im.save(buf, "JPEG", exif=ex); return buf.getvalue()

def ist_now():
    return datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(hours=5, minutes=30)

def test_server_exif_same_place_far_and_old():
    now = ist_now()
    a = exif_jpeg(haze_gt(scene(3), 2.0), now - timedelta(minutes=5), 28.6139, 77.2090)
    b = exif_jpeg(haze_gt(scene(5), 2.1), now - timedelta(minutes=12), 28.6150, 77.2101)   # ~150 m away
    c = exif_jpeg(haze_gt(scene(8), 2.0), now - timedelta(minutes=8), 28.7041, 77.1025)    # ~14 km away
    d = exif_jpeg(haze_gt(scene(4), 1.9), now - timedelta(hours=9), 28.6140, 77.2091)      # old photo
    r = client.post("/api/analyze", files=[("files", (f"{i}.jpg", x, "image/jpeg")) for i, x in enumerate((a, b, c, d))])
    assert r.status_code == 200, r.text
    j = r.json()
    st = [p["metadata"]["status"] for p in j["photos"]]
    assert st[0] == "ok" and st[1] == "ok", st
    assert "km away" in j["photos"][2]["exclusion"]
    assert "apart" in j["photos"][3]["exclusion"]   # 9 h away from the group's time
    assert j["metadata"]["same_place"] and j["metadata"]["excluded"] == 2
    assert abs(j["location"]["lat"] - 28.614) < 0.01   # location taken from photo GPS
    assert any("not used" in t for t in j["coach"]["tips"])

def test_client_meta_and_duplicates():
    img = cv2.imencode(".jpg", haze_gt(scene(3), 2.0))[1].tobytes()
    other = cv2.imencode(".jpg", haze_gt(scene(6), 2.2))[1].tobytes()
    now_ms = int(time.time() * 1000)
    meta = {"tz_offset_min": 330, "photos": [
        {"taken_ms": now_ms - 300000, "lat": 19.076, "lon": 72.8777, "make": "Apple", "software": "17.2"},
        {"taken_ms": now_ms - 240000, "lat": 19.0765, "lon": 72.878},
        {"taken_ms": now_ms - 200000, "lat": 19.0762, "lon": 72.8779, "software": "Snapseed 2.0"}]}
    r = client.post("/api/analyze", data={"meta": json.dumps(meta)},
                    files=[("files", ("a.jpg", img, "image/jpeg")), ("files", ("b.jpg", img, "image/jpeg")), ("files", ("c.jpg", other, "image/jpeg"))])
    assert r.status_code == 200, r.text
    ph = r.json()["photos"]
    assert ph[1]["exclusion"] == "duplicate of photo 1"
    assert ph[2]["scene"]["edited_or_filtered"] and any("Snapseed" in f for f in ph[2]["metadata"]["flags"])

def test_no_metadata_is_unverified():
    img = cv2.imencode(".jpg", haze_gt(scene(3), 2.0))[1].tobytes()
    r = client.post("/api/analyze", files=[("files", ("a.jpg", img, "image/jpeg"))], data={"lat": "28.6", "lon": "77.2"})
    assert r.json()["photos"][0]["metadata"]["status"] == "unverified"


def test_old_but_consistent_photos_are_accepted_as_historical():
    when = datetime(2015, 12, 20, 9, 30)
    xs = [exif_jpeg(haze_gt(scene(k), 2.0 + 0.1 * k), when + timedelta(minutes=3 * k), 28.6139 + 0.0005 * k, 77.2090) for k in range(3)]
    r = client.post("/api/analyze", files=[("files", (f"{i}.jpg", x, "image/jpeg")) for i, x in enumerate(xs)])
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["mode"] == "historical" and j["scene_time"].startswith("2015-12-20")
    assert all(p["usable"] for p in j["photos"]), [p.get("exclusion") for p in j["photos"]]
    assert j["metadata"]["excluded"] == 0 and j["metadata"]["historical"]
    assert "station" not in j["sources"] and "crowd" not in j["sources"]


def test_ask_counts_scans_without_location():
    img = cv2.imencode(".jpg", haze_gt(scene(2), 2.0))[1].tobytes()
    client.post("/api/analyze", files=[("files", ("a.jpg", img, "image/jpeg"))])   # no GPS, no location
    st = client.get("/api/stats").json()
    assert st["count"] >= 1 and st["scans_without_location"] >= 1
    a = client.post("/api/ask", json={"question": "Where is the air worst this week?"}).json()
    assert "No scans" not in a["answer"] and "µg/m³" in a["answer"]
