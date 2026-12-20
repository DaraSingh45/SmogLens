"""SmogLens API (FastAPI). Run locally:  uvicorn app.main:app --reload --port 8000"""
from __future__ import annotations

import logging

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel

from . import pipeline
from .agents.agents import ask_map
from .config import settings
from .llm.providers import get_provider
from .physics.depth import _get_onnx
from .storage import LocalStore, get_store, stats

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")

app = FastAPI(title="SmogLens API", version="1.0.0",
              description="Estimate PM2.5 / AQI from outdoor photos with haze physics + LLM agents.")
app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in settings.cors_origins.split(",")],
                   allow_methods=["*"], allow_headers=["*"])

MAX_BYTES = 8 * 1024 * 1024


@app.get("/api/health")
async def health():
    return {"status": "ok", "llm": get_provider().info(), "storage": settings.storage,
            "depth_backend": "depth-anything-v2" if _get_onnx() else "geometric-prior",
            "offline": settings.offline, "openaq": bool(settings.openaq_api_key), "firms": bool(settings.firms_map_key)}


@app.post("/api/analyze")
async def analyze(files: list[UploadFile] = File(...), lat: float | None = Form(None), lon: float | None = Form(None),
                  language: str = Form("en"), meta: str | None = Form(None)):
    if not files:
        raise HTTPException(400, "Upload at least one photo")
    if len(files) > settings.max_photos:
        raise HTTPException(400, f"Up to {settings.max_photos} photos per scan")
    blobs = []
    for f in files:
        b = await f.read()
        if len(b) > MAX_BYTES:
            raise HTTPException(413, f"{f.filename} is larger than 8 MB")
        blobs.append(b)
    try:
        return await pipeline.analyze(blobs, lat, lon, language if language in ("en", "hi") else "en", meta)
    except ValueError as exc:
        raise HTTPException(422, str(exc))


@app.get("/api/readings")
async def readings(hours: float = 72):
    rows = get_store().recent(min(hours, 24 * 365 * 100))
    rows.sort(key=lambda r: r.get("ts", 0))
    return {"readings": rows[-2000:]}


@app.get("/api/stats")
async def get_stats():
    return stats()


class AskBody(BaseModel):
    question: str


@app.post("/api/ask")
async def ask(body: AskBody):
    q = body.question.strip()[:400]
    if not q:
        raise HTTPException(400, "Ask a question")
    return await ask_map(q, stats())


@app.get("/media/{key}")
async def media(key: str):
    store = get_store()
    if not isinstance(store, LocalStore) or "/" in key or ".." in key:
        raise HTTPException(404)
    p = store.media_path(key)
    if not p.is_file():
        raise HTTPException(404)
    return FileResponse(p, media_type="image/jpeg")
