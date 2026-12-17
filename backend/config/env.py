"""Typed access to environment configuration + a fail-fast validator.

Chat uses Groq; embeddings use a local ONNX model. The rest of the code never reads os.environ directly.
"""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(REPO_ROOT / ".env")

# Tests always use deterministic fake providers and never need keys.
TESTING = "pytest" in sys.modules or os.environ.get("CWD_FAKE_PROVIDERS") == "1"

GROQ_BASE_URL = "https://api.groq.com/openai/v1"
DEFAULT_GROQ_MODEL = "openai/gpt-oss-120b"
# Cosine cutoff per embedder. 0.48 suits bge-small: on-topic questions score ~0.52+, unrelated ~0.43.
DEFAULT_MIN_SIMILARITY = {"local": 0.48, "fake": 0.20}


def _get(name: str, default: str = "") -> str:
    return (os.environ.get(name) or default).strip()


@dataclass(frozen=True)
class Settings:
    secret_key: str
    debug: bool
    app_url: str  # public URL in production, e.g. http://13.1.2.3 or https://docs.example.com
    llm_provider: str  # groq | fake
    llm_model: str
    groq_api_key: str
    embedding_provider: str  # local | fake
    local_embedding_model: str
    min_similarity: float
    top_k: int
    max_upload_mb: int
    crawl_max_pages: int  # limit for one website


def load() -> Settings:
    # Tests must not depend on the developer's real .env keys or tuning.
    llm_provider = "fake" if TESTING else "groq"
    emb = "fake" if TESTING else "local"
    min_sim_raw = "" if TESTING else _get("RAG_MIN_SIMILARITY")
    min_sim = float(min_sim_raw) if min_sim_raw else DEFAULT_MIN_SIMILARITY[emb]

    return Settings(
        secret_key=_get("DJANGO_SECRET_KEY", "test-secret" if TESTING else ""),
        debug=_get("DJANGO_DEBUG", "true").lower() in {"1", "true", "yes"},
        app_url="" if TESTING else _get("APP_URL").rstrip("/"),
        llm_provider=llm_provider,
        llm_model=_get("GROQ_MODEL", DEFAULT_GROQ_MODEL),
        groq_api_key="" if TESTING else _get("GROQ_API_KEY"),
        embedding_provider=emb,
        local_embedding_model=_get("LOCAL_EMBEDDING_MODEL", "BAAI/bge-small-en-v1.5"),
        min_similarity=min_sim,
        top_k=int(_get("RAG_TOP_K", "6")),
        max_upload_mb=int(_get("MAX_UPLOAD_MB", "25")),
        crawl_max_pages=int(_get("CRAWL_MAX_PAGES", "50")),
    )


def problems(s: Settings) -> list[str]:
    """Return human-readable config errors (empty list = OK)."""
    errs: list[str] = []
    if not s.secret_key:
        errs.append("DJANGO_SECRET_KEY is empty. Run `npm run setup` or set any long random string.")
    if not s.debug and not s.app_url:
        errs.append("DJANGO_DEBUG=false needs APP_URL, the public address (e.g. http://13.1.2.3).")
    if s.app_url and not s.app_url.startswith(("http://", "https://")):
        errs.append(f"APP_URL must start with http:// or https:// (got '{s.app_url}').")
    if s.llm_provider == "groq" and not s.groq_api_key:
        errs.append("GROQ_API_KEY is empty. Get one at https://console.groq.com/keys.")
    return errs


CONFIG = load()
