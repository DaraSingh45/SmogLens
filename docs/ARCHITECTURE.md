# SmogLens architecture

```mermaid
flowchart LR
  U[Next.js PWA] -- photos + EXIF + GPS --> API[FastAPI backend]
  subgraph Pipeline
    MD[Metadata check<br/>same place / time, duplicates, edits] --> SA[Scene Analyst<br/>vision LLM -> JSON]
    SA --> PH[Physics engine<br/>depth + dark channel + beta fit]
    PH --> EN[Ensemble<br/>physics, haze index, visual grade, trained model]
    EN --> AC[Self-calibration<br/>station-matched scans]
    CTX[Context<br/>Open-Meteo, CAMS, OpenAQ, FIRMS, sun] --> VER
    AC --> VER[Reasoning Verifier<br/>1 of 6 verdicts]
    VER --> FU[Bayesian fusion<br/>log-space inverse variance]
    FU --> INS[Insight agent + health pack<br/>RAG + numeric guardrail]
  end
  API --> MD
  FU --> DB[(Local store: scans, thumbnails, calibration)]
  DB --> MAP[Crowd map + Ask the Map]
```

## Verdict -> fusion weights (fixed, auditable)
| Verdict | Uncertainty multipliers |
|---|---|
| CONSISTENT | none |
| LOCAL_SOURCE | photos x0.8, station x1.7, model x1.7 |
| STATION_STALE | station x3 |
| FOG_DOMINANT | photos x1.9, model x0.85 |
| PHOTO_UNRELIABLE | photos x2.6 |
| MODEL_OUTDATED | model x2 |

## Per-photo ensemble
physics (beta vs depth), scale-free haze index (far-scene transmission + dark channel), AI visual grade
(fixed table), trained gradient-boosting model. Inverse-variance combination in log space; disagreement
widens the band. Station-matched scans add a shrunk log-ratio correction (self-calibration).
