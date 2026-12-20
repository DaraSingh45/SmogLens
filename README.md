# SmogLens · See the air

**Estimate PM2.5 / AQI from any outdoor photo**, using atmospheric-scattering physics, a machine-learning ensemble and AI agents that check and explain the result.

Winter smog is hyper-local. The nearest monitoring station may be kilometres away, while fog, a bonfire or a construction site changes the air on *your* street. SmogLens turns a phone camera into an air-quality sensor.

![Result](docs/screenshots/result.png)

---

## Features
- **Photo → PM2.5:** a physics-based haze measurement that works on any outdoor scene, not just the sky
- **Ensemble estimator:** physics, a distance-free haze index, an AI visual grade, and a trained gradient-boosting model
- **Fog vs smog:** a humidity (hygroscopic growth) correction plus fog detection, so a foggy morning isn't read as "AQI 500"
- **Same place, same time:** EXIF time/GPS checks, duplicate detection (perceptual hash) and flags for edited photos. Old but consistent photos run in **historical mode** with archived weather for that hour
- **Evidence fusion:** Bayesian inverse-variance fusion with live weather, the CAMS forecast, nearby ground stations (OpenAQ) and fire hotspots (NASA FIRMS)
- **AI agents:** Scene Analyst, Capture Coach, Reasoning Verifier, Insight agent and Ask the Map, with a rule-based fallback for every agent
- **Self-calibration:** scans near a ground station teach the photo estimator a local correction
- **Insights:** AQI with an uncertainty range, WHO-limit multiple, cigarette equivalent, mask advice, an activity guide, a forecast trend and comparisons
- **Crowd map + Ask the Map:** every scan is stored, mapped, and queryable in natural language
- **Futuristic, animated PWA UI:** haze heat-map, a clean-air before/after slider, the estimator breakdown

## How it works
```
photos ─► Metadata check (EXIF time + GPS, duplicates, edits) ─► Scene Analyst (vision LLM → JSON)
       ─► Depth (Depth Anything V2 ONNX / geometric prior)
       ─► Physics: dark-channel transmission t(x), robust fit of −ln t vs depth → extinction β
       ─► Ensemble: physics + scale-free haze index + AI visual grade + trained model → PM2.5 ± σ
       ─► Self-calibration from station-matched scans
context ─► Open-Meteo weather + CAMS forecast, OpenAQ stations, NASA FIRMS fires, sun position
       ─► Reasoning Verifier (1 of 6 verdicts → fixed fusion weights)
       ─► Bayesian fusion (log-space inverse variance) → PM2.5 with a likely range
       ─► Insight agent (RAG over CPCB/GRAP/health notes + numeric guardrail) + health pack
```
**Design rule:** physics and ML produce the number; the LLM checks, explains and improves the inputs. It never outputs the PM2.5 value. A guardrail drops any generated claim whose numbers aren't in the evidence.

### The physics
Haze follows `I = J·t + A(1−t)` with `t = e^(−βd)`. A far object looks faint either because it's far away or because the air is dirty. SmogLens estimates per-pixel depth, then fits β from the upper envelope of dark-channel transmission across depth bins. This separates distance from haze. β is proportional to particle concentration, and is converted to PM2.5 with a humidity correction `f(RH) = (1−RH)^−γ`.

---

## Quick start
**Requirements:** Python 3.11+, Node 20+.

```bash
cp .env.example .env                # Windows: copy .env.example .env  -> add an LLM key (optional)

# backend
cd backend
python -m venv .venv
source .venv/bin/activate           # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000

# frontend (new terminal)
cd frontend
npm install
npm run dev                         # http://localhost:3000
```
Or with Docker: `docker compose up --build`

Optional, better depth model (~100 MB):
```bash
pip install -r requirements-depth.txt && python scripts/download_depth_model.py
```

### LLM providers
| `LLM_PROVIDER` | Needs | Notes |
|---|---|---|
| `groq` | `GROQ_API_KEY` | fast; `GROQ_MODEL` must accept images |
| `gemini` | `GEMINI_API_KEY` | free tier |
| `openai` | `OPENAI_API_KEY` | `OPENAI_BASE_URL` works with any OpenAI-compatible host |
| `groq,gemini` | both | **fallback chain**: the next provider answers if one fails |
| `mock` / no key | nothing | deterministic rules for every agent |

A circuit breaker skips the LLM for 60 s after 3 consecutive failures, so a scan never hangs.

### Optional data keys (free)
- `OPENAQ_API_KEY`: nearest ground stations, and enables self-calibration
- `FIRMS_MAP_KEY`: NASA fire hotspots

## Train the ML model (recommended)
1. Download the Kaggle dataset **"Air Pollution Image Dataset from India and Nepal"** and unzip it.
2. Run:
   ```bash
   cd backend
   python scripts/train_model.py --data "/path/to/dataset"      # add --limit 2000 for a quick run
   ```
3. It reports MAE, exact AQI category and within-one-category accuracy on **locations it never saw**, then writes `backend/models/aqi_model.joblib`. Restart the API, and the model joins the ensemble automatically.

## Tests
```bash
cd backend && pip install pytest && python -m pytest -q
```
Covers physics monotonicity, end-to-end API, every agent's LLM path, the numeric guardrail, metadata checks, historical mode, the accuracy guards and self-calibration.

## Configuration
See `.env.example`. Key settings:
- metadata limits: `MAX_SPREAD_KM`, `MAX_TIME_SPREAD_MIN`
- `LIVE_WINDOW_H`: older photos run in historical mode
- `STRICT_METADATA`: reject photos without camera metadata
- `SMOGLENS_OFFLINE`: never call external APIs

## Honest limits
- Needs an outdoor scene with depth. Close-ups, indoor and night photos are rejected, and the Capture Coach asks for a retake.
- Estimates PM2.5 only. Gases (NO₂, O₃…) aren't visible in photos.
- Accuracy depends on calibration. Train the model on labelled photos and add an OpenAQ key for station-anchored results.
- SmogLens is not a certified monitor, and its guidance is general, not medical.

## Tech stack
Python · FastAPI · OpenCV · NumPy · scikit-learn · ONNX Runtime · Next.js · React · TypeScript · Tailwind CSS · Framer Motion · Leaflet

## Credits
- Weather and CAMS air-quality data: [Open-Meteo](https://open-meteo.com) (CC BY 4.0)
- Ground stations: [OpenAQ](https://openaq.org) · Fire hotspots: [NASA FIRMS](https://firms.modaps.eosdis.nasa.gov)
- Map tiles: © [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors, © [CARTO](https://carto.com)
- Depth model: Depth Anything V2 (small)
- Reverse geocoding: Nominatim / OpenStreetMap
- Training data (if used): "Air Pollution Image Dataset from India and Nepal" (Kaggle)
- Health references: WHO Air Quality Guidelines 2021; Berkeley Earth cigarette-equivalence estimate
- AI tools used during development: Claude (Anthropic)

## License
MIT
