"""Central configuration, read from environment variables (see .env.example)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def _load_dotenv() -> None:
    """Tiny .env loader so local runs need no extra dependency."""
    for candidate in (Path.cwd() / ".env", Path(__file__).resolve().parents[2] / ".env"):
        if candidate.is_file():
            for line in candidate.read_text().splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                value = value.strip()
                if value[:1] in ('"', "'") and value[1:].find(value[0]) >= 0:
                    value = value[1:1 + value[1:].find(value[0])]      # quoted: keep everything inside quotes
                else:
                    value = value.split(" #", 1)[0].split("\t#", 1)[0].strip()  # strip inline comment
                os.environ.setdefault(key.strip(), value)
            break


_load_dotenv()

BASE_DIR = Path(__file__).resolve().parents[1]


@dataclass
class Settings:
    # LLM provider: groq | gemini | openai | mock | auto, or a fallback chain like "groq,gemini"
    llm_provider: str = field(default_factory=lambda: _env("LLM_PROVIDER", "auto").lower())
    gemini_api_key: str = field(default_factory=lambda: _env("GEMINI_API_KEY"))
    gemini_model: str = field(default_factory=lambda: _env("GEMINI_MODEL", "gemini-2.5-flash"))
    openai_api_key: str = field(default_factory=lambda: _env("OPENAI_API_KEY"))
    openai_model: str = field(default_factory=lambda: _env("OPENAI_MODEL", "gpt-4o-mini"))
    openai_base_url: str = field(default_factory=lambda: _env("OPENAI_BASE_URL", "https://api.openai.com/v1"))
    groq_api_key: str = field(default_factory=lambda: _env("GROQ_API_KEY"))
    groq_model: str = field(default_factory=lambda: _env("GROQ_MODEL", "qwen/qwen3.8-27b"))
    llm_timeout_s: float = field(default_factory=lambda: float(_env("LLM_TIMEOUT_S", "25")))

    # Context data
    openaq_api_key: str = field(default_factory=lambda: _env("OPENAQ_API_KEY"))
    firms_map_key: str = field(default_factory=lambda: _env("FIRMS_MAP_KEY"))
    context_timeout_s: float = field(default_factory=lambda: float(_env("CONTEXT_TIMEOUT_S", "8")))
    offline: bool = field(default_factory=lambda: _env("SMOGLENS_OFFLINE", "0") == "1")

    # Storage: local JSON + images under DATA_DIR
    storage: str = "local"
    data_dir: Path = field(default_factory=lambda: Path(_env("DATA_DIR", str(BASE_DIR / "data"))))

    # Models
    depth_model_path: Path = field(default_factory=lambda: Path(_env("DEPTH_MODEL_PATH", str(BASE_DIR / "models" / "depth_anything_v2_small.onnx"))))
    calibration_path: Path = field(default_factory=lambda: Path(_env("CALIBRATION_PATH", str(BASE_DIR / "models" / "calibration.json"))))

    cors_origins: str = field(default_factory=lambda: _env("CORS_ORIGINS", "*"))
    max_photos: int = field(default_factory=lambda: int(_env("MAX_PHOTOS", "6")))


settings = Settings()
