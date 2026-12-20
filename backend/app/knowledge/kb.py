"""Tiny local knowledge base with keyword retrieval (RAG grounding for the Insight agent)."""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

DIR = Path(__file__).parent


@lru_cache(maxsize=1)
def _chunks() -> list[tuple[str, str]]:
    out = []
    for p in sorted(DIR.glob("*.md")):
        title = p.read_text().splitlines()[0].lstrip("# ").strip()
        for para in re.split(r"\n(?=- )|\n\n", p.read_text()):
            para = para.strip()
            if para and not para.startswith("#"):
                out.append((title, para))
    return out


def _tokens(s: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", s.lower()) if len(w) > 2}


def retrieve(query: str, k: int = 6) -> list[dict]:
    q = _tokens(query)
    scored = []
    for title, text in _chunks():
        t = _tokens(text) | _tokens(title)
        score = len(q & t) / (1 + len(t) ** 0.5)
        if score > 0:
            scored.append((score, title, text))
    scored.sort(reverse=True)
    return [{"source": t, "text": x} for _s, t, x in scored[:k]]
