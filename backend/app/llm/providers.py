"""Pluggable LLM layer.

LLM_PROVIDER = groq | gemini | openai | mock | auto, or an ordered fallback chain like "groq,gemini"
  auto -> every provider whose API key is set (Groq, Gemini, OpenAI), else deterministic rules.

Every provider implements:
  generate(system, prompt, images=[jpeg bytes], json_mode=True) -> str
The agents parse/validate the output; on any failure they fall back to deterministic logic,
so SmogLens keeps working (and stays honest) even with no LLM at all.
"""
from __future__ import annotations

import base64
import json
import logging
import re
import time

import httpx

from ..config import settings

log = logging.getLogger("smoglens.llm")


class LLMError(RuntimeError):
    pass


class BaseProvider:
    name = "base"
    model = ""

    async def generate(self, system: str, prompt: str, images: list[bytes] | None = None, json_mode: bool = True,
                       max_tokens: int = 900) -> str:
        raise NotImplementedError

    def info(self) -> dict:
        return {"provider": self.name, "model": self.model}


class GeminiProvider(BaseProvider):
    name = "gemini"

    def __init__(self):
        self.model = settings.gemini_model
        self.key = settings.gemini_api_key

    async def generate(self, system, prompt, images=None, json_mode=True, max_tokens=900):
        parts = [{"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(i).decode()}} for i in images or []]
        parts.append({"text": prompt})
        body = {
            "system_instruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": {"temperature": 0.2, "maxOutputTokens": max_tokens,
                                 **({"responseMimeType": "application/json"} if json_mode else {})},
        }
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        async with httpx.AsyncClient(timeout=settings.llm_timeout_s) as c:
            r = await c.post(url, params={"key": self.key}, json=body)
        if r.status_code != 200:
            raise LLMError(f"Gemini {r.status_code}: {r.text[:200]}")
        j = r.json()
        return "".join(p.get("text", "") for p in j["candidates"][0]["content"]["parts"])


class OpenAICompatProvider(BaseProvider):
    """OpenAI and any OpenAI-compatible API (Groq, OpenRouter, Together, local vLLM...)."""

    def __init__(self, name: str, key: str, model: str, base_url: str, extra: dict | None = None):
        self.name, self.key, self.model, self.base_url = name, key, model, base_url.rstrip("/")
        self.extra = extra or {}

    async def generate(self, system, prompt, images=None, json_mode=True, max_tokens=900):
        user = [{"type": "text", "text": prompt}]
        for i in images or []:
            user.append({"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(i).decode()}})
        body = {"model": self.model, "temperature": 0.2, "max_tokens": max_tokens,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        headers = {"Authorization": f"Bearer {self.key}"}
        async with httpx.AsyncClient(timeout=settings.llm_timeout_s) as c:
            r = await c.post(f"{self.base_url}/chat/completions", json={**body, **self.extra}, headers=headers)
            if r.status_code == 400 and self.extra:
                # model doesn't accept the extra params (e.g. reasoning_effort): retry plain, and stop sending them
                log.info("%s rejected extra params %s; retrying without", self.name, list(self.extra))
                self.extra = {}
                r = await c.post(f"{self.base_url}/chat/completions", json=body, headers=headers)
        if r.status_code != 200:
            raise LLMError(f"{self.name} {r.status_code}: {r.text[:200]}")
        return r.json()["choices"][0]["message"]["content"] or ""


class MockProvider(BaseProvider):
    """No-LLM mode: agents detect this and use their deterministic fallbacks."""
    name = "mock"
    model = "deterministic-rules"

    async def generate(self, *a, **k):
        raise LLMError("mock provider")


class ChainProvider(BaseProvider):
    """Try providers in order (e.g. LLM_PROVIDER=groq,gemini): if one errors or times out, the next answers."""

    def __init__(self, providers: list[BaseProvider]):
        self.providers = providers
        self.name = "+".join(p.name for p in providers)
        self.model = " | ".join(p.model for p in providers)

    async def generate_traced(self, *args, **kwargs) -> tuple[str, str]:
        errors = []
        for p in self.providers:
            try:
                return await p.generate(*args, **kwargs), p.name
            except Exception as exc:
                errors.append(f"{p.name}: {str(exc)[:120]}")
                log.info("provider %s failed, trying next: %s", p.name, exc)
        raise LLMError("; ".join(errors))

    async def generate(self, *args, **kwargs):
        return (await self.generate_traced(*args, **kwargs))[0]


def _groq_extra(model: str) -> dict:
    """Qwen models on Groq can 'think' before answering; SmogLens wants fast, plain JSON, so use
    instruct (non-thinking) mode. Override with GROQ_EXTRA='{"reasoning_effort":"default"}'."""
    import os

    raw = os.environ.get("GROQ_EXTRA", "").strip()
    if raw:
        try:
            return json.loads(raw)
        except Exception:
            log.warning("GROQ_EXTRA is not valid JSON; ignored")
    return {"reasoning_effort": "none"} if "qwen" in model.lower() else {}


def _make(p: str) -> BaseProvider | None:
    try:
        if p == "gemini" and settings.gemini_api_key:
            return GeminiProvider()
        if p == "openai" and settings.openai_api_key:
            return OpenAICompatProvider("openai", settings.openai_api_key, settings.openai_model, settings.openai_base_url)
        if p == "groq" and settings.groq_api_key:
            return OpenAICompatProvider("groq", settings.groq_api_key, settings.groq_model, "https://api.groq.com/openai/v1",
                                        _groq_extra(settings.groq_model))
    except Exception as exc:
        log.warning("Provider %s failed to initialise: %s", p, exc)
        return None
    if p not in ("mock", ""):
        log.warning("Provider '%s' is not configured (missing key?) - skipped", p)
    return None


def build_provider() -> BaseProvider:
    """LLM_PROVIDER: one name (groq) or an ordered fallback chain (groq,gemini,openai)."""
    spec = settings.llm_provider
    if spec == "auto":
        names = [n for n, k in (
            ("groq", settings.groq_api_key), ("gemini", settings.gemini_api_key), ("openai", settings.openai_api_key)) if k]
    else:
        names = [n.strip() for n in spec.split(",") if n.strip()]
    built = [p for p in (_make(n) for n in names) if p is not None]
    if not built:
        return MockProvider()
    return built[0] if len(built) == 1 else ChainProvider(built)


_provider: BaseProvider | None = None


def get_provider() -> BaseProvider:
    global _provider
    if _provider is None:
        _provider = build_provider()
        log.info("LLM provider: %s (%s)", _provider.name, _provider.model)
    return _provider


def extract_json(text: str) -> dict:
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S).strip()  # reasoning models
    text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.M).strip()
    try:
        return json.loads(text)
    except Exception:
        m = re.search(r"\{.*\}", text, flags=re.S)
        if not m:
            raise LLMError("no JSON in response")
        return json.loads(m.group(0))


_failures = {"count": 0, "until": 0.0}


async def ask_json(system: str, prompt: str, images: list[bytes] | None = None, retries: int = 1, max_tokens: int = 900) -> tuple[dict | None, dict]:
    """Returns (parsed_json_or_None, trace). Never raises.
    Circuit breaker: after 3 consecutive failures the LLM is skipped for 60 s (deterministic mode)."""
    prov = get_provider()
    trace = {"provider": prov.name, "model": prov.model, "ok": False}
    if isinstance(prov, MockProvider):
        trace["note"] = "deterministic fallback"
        return None, trace
    if time.time() < _failures["until"]:
        trace["note"] = "circuit open: LLM temporarily skipped"
        return None, trace
    t0 = time.time()
    for attempt in range(retries + 1):
        try:
            if isinstance(prov, ChainProvider):
                raw, used = await prov.generate_traced(system, prompt, images, json_mode=True, max_tokens=max_tokens)
            else:
                raw, used = await prov.generate(system, prompt, images, json_mode=True, max_tokens=max_tokens), prov.name
            trace["answered_by"] = used
            data = extract_json(raw)
            trace.update(ok=True, latency_ms=int((time.time() - t0) * 1000), attempts=attempt + 1)
            _failures["count"] = 0
            return data, trace
        except Exception as exc:
            trace["error"] = str(exc)[:200]
            log.info("LLM call failed (attempt %s): %s", attempt + 1, exc)
    trace["latency_ms"] = int((time.time() - t0) * 1000)
    _failures["count"] += 1
    if _failures["count"] >= 3:
        _failures["until"] = time.time() + 60
        log.warning("LLM failing repeatedly; circuit open for 60 s")
    return None, trace
