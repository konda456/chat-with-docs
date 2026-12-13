"""Embedding providers. All return L2-normalized float32 vectors, so dot product == cosine.

`model_id` is stored on every chunk. Retrieval only compares vectors from the same model,
so switching providers never mixes incompatible vector spaces (run `manage.py reindex`).
"""
from __future__ import annotations

import hashlib
import re
import threading
from functools import lru_cache

import numpy as np
from django.conf import settings

from config.env import CONFIG


class EmbeddingError(Exception):
    """The embedding provider could not be loaded or called. Shown to the user as a 502."""


class Embedder:
    model_id: str

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        raise NotImplementedError

    def embed_query(self, text: str) -> np.ndarray:
        raise NotImplementedError


def _normalize(m: np.ndarray) -> np.ndarray:
    m = np.asarray(m, dtype=np.float32)
    norms = np.linalg.norm(m, axis=-1, keepdims=True)
    norms[norms == 0] = 1.0
    return m / norms


class OpenAIEmbedder(Embedder):
    BATCH = 96

    def __init__(self, model: str, api_key: str):
        from openai import OpenAI

        self.client = OpenAI(api_key=api_key)
        self.model = model
        self.model_id = f"openai:{model}"

    def _embed(self, texts: list[str]) -> np.ndarray:
        out = []
        for i in range(0, len(texts), self.BATCH):
            resp = self.client.embeddings.create(model=self.model, input=texts[i : i + self.BATCH])
            out.extend(d.embedding for d in resp.data)
        return _normalize(np.array(out))

    def embed_documents(self, texts):
        return self._embed(texts)

    def embed_query(self, text):
        return self._embed([text])[0]


class LocalEmbedder(Embedder):
    """fastembed (ONNX). Model is downloaded once into backend/data/models."""

    _lock = threading.Lock()

    def __init__(self, model: str):
        from fastembed import TextEmbedding

        with self._lock:
            self.model = TextEmbedding(model_name=model, cache_dir=str(settings.MODEL_CACHE_DIR))
        self.model_id = f"local:{model}"

    def embed_documents(self, texts):
        return _normalize(np.array(list(self.model.passage_embed(texts))))

    def embed_query(self, text):
        return _normalize(np.array(list(self.model.query_embed(text))))[0]


class FakeEmbedder(Embedder):
    """Deterministic hashed bag-of-words. Used by tests: no network, and similar text -> similar vector."""

    DIM = 512
    model_id = "fake:bow-512"
    _STOP = {"the", "a", "an", "of", "and", "or", "to", "in", "is", "are", "was", "what", "which", "for", "on", "by", "with", "how", "does", "do"}

    def _vec(self, text: str) -> np.ndarray:
        v = np.zeros(self.DIM, dtype=np.float32)
        for tok in re.findall(r"[a-z0-9]+", text.lower()):
            if tok in self._STOP:
                continue
            h = int(hashlib.md5(tok.encode()).hexdigest(), 16)
            v[h % self.DIM] += 1.0
        return v

    def embed_documents(self, texts):
        return _normalize(np.stack([self._vec(t) for t in texts]))

    def embed_query(self, text):
        return _normalize(self._vec(text)[None, :])[0]


@lru_cache(maxsize=1)
def _load_embedder() -> Embedder:
    p = CONFIG.embedding_provider
    if p == "openai":
        return OpenAIEmbedder(CONFIG.openai_embedding_model, CONFIG.openai_api_key)
    if p == "local":
        return LocalEmbedder(CONFIG.local_embedding_model)
    return FakeEmbedder()


def get_embedder() -> Embedder:
    try:
        return _load_embedder()  # failures are not cached, so a fixed setup works without restart
    except Exception as e:  # noqa: BLE001
        raise EmbeddingError(f"Could not load the {CONFIG.embedding_provider} embedding model: {e}") from e


def to_blob(v: np.ndarray) -> bytes:
    return np.asarray(v, dtype=np.float32).tobytes()


def from_blobs(blobs: list[bytes]) -> np.ndarray:
    return np.frombuffer(b"".join(blobs), dtype=np.float32).reshape(len(blobs), -1)
