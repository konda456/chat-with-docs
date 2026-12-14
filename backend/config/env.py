"""Typed access to environment configuration + a fail-fast validator.

All provider choices are resolved here so the rest of the code never reads os.environ directly.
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

DEFAULT_LLM_MODELS = {"anthropic": "claude-opus-5-5", "openai": "gpt-4.1-mini"}
DEFAULT_MIN_SIMILARITY = {"openai": 0.30, "local": 0.60, "fake": 0.20}


def _get(name: str, default: str = "") -> str:
    return (os.environ.get(name) or default).strip()


@dataclass(frozen=True)
class Settings:
    secret_key: str
    debug: bool
    llm_provider: str
    llm_model: str
    anthropic_api_key: str
    openai_api_key: str
    embedding_provider: str  # resolved: openai | local | fake
    openai_embedding_model: str
    local_embedding_model: str
    min_similarity: float
    top_k: int
    max_upload_mb: int


def load() -> Settings:
    llm_provider = "fake" if TESTING else _get("LLM_PROVIDER", "anthropic").lower()
    # Tests must not depend on the developer's real .env keys or tuning.
    openai_key = "" if TESTING else _get("OPENAI_API_KEY")

    emb = _get("EMBEDDING_PROVIDER", "auto").lower()
    if TESTING:
        emb = "fake"
    elif emb == "auto":
        emb = "openai" if openai_key else "local"

    min_sim_raw = "" if TESTING else _get("RAG_MIN_SIMILARITY")
    min_sim = float(min_sim_raw) if min_sim_raw else DEFAULT_MIN_SIMILARITY.get(emb, 0.3)

    return Settings(
        secret_key=_get("DJANGO_SECRET_KEY", "test-secret" if TESTING else ""),
        debug=_get("DJANGO_DEBUG", "true").lower() in {"1", "true", "yes"},
        llm_provider=llm_provider,
        llm_model=_get("LLM_MODEL") or DEFAULT_LLM_MODELS.get(llm_provider, ""),
        anthropic_api_key=_get("ANTHROPIC_API_KEY"),
        openai_api_key=openai_key,
        embedding_provider=emb,
        openai_embedding_model=_get("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small"),
        local_embedding_model=_get("LOCAL_EMBEDDING_MODEL", "BAAI/bge-small-en-v1.5"),
        min_similarity=min_sim,
        top_k=int(_get("RAG_TOP_K", "6")),
        max_upload_mb=int(_get("MAX_UPLOAD_MB", "25")),
    )


def problems(s: Settings) -> list[str]:
    """Return human-readable config errors (empty list = OK)."""
    errs: list[str] = []
    if not s.secret_key:
        errs.append("DJANGO_SECRET_KEY is empty. Run `npm run setup` or set any long random string.")
    if s.llm_provider not in {"anthropic", "openai", "fake"}:
        errs.append(f"LLM_PROVIDER must be 'anthropic' or 'openai' (got '{s.llm_provider}').")
    if s.llm_provider == "anthropic" and not s.anthropic_api_key:
        errs.append("LLM_PROVIDER=anthropic but ANTHROPIC_API_KEY is empty.")
    if s.llm_provider == "openai" and not s.openai_api_key:
        errs.append("LLM_PROVIDER=openai but OPENAI_API_KEY is empty.")
    if s.embedding_provider not in {"openai", "local", "fake"}:
        errs.append(f"EMBEDDING_PROVIDER must be auto, openai or local (got '{s.embedding_provider}').")
    if s.embedding_provider == "openai" and not s.openai_api_key:
        errs.append("EMBEDDING_PROVIDER=openai but OPENAI_API_KEY is empty (or use EMBEDDING_PROVIDER=auto).")
    return errs


CONFIG = load()
