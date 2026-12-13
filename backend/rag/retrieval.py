"""Hybrid retrieval over the user's ACTIVE chunks only.

1. Vector search: cosine similarity (dot product of normalized vectors) in numpy.
2. Keyword search: SQLite FTS5 / BM25. Catches exact codes, names and numbers that embeddings blur.
3. Gate: a chunk is evidence only if its cosine similarity clears `min_similarity`
   (keyword hits get a small allowance). Nothing passes -> caller answers "not found"
   without calling the LLM.
4. Rank survivors with reciprocal-rank fusion and keep top_k.

Every query is filtered by user_id + is_active + embedding_model. This is the tenant boundary.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

import numpy as np
from django.db import connection

from config.env import CONFIG
from documents.models import Chunk

from .embeddings import EmbeddingError, from_blobs, get_embedder

KEYWORD_ALLOWANCE = 0.75  # keyword hits need only 75% of the similarity threshold
RRF_K = 60
_STOP = set(
    "a an and are as at be by can could did do does for from had has have how i if in into is it its me my "
    "of on or our please show tell that the their them there these this those to us was we were what when "
    "where which who why will with would you your about give list".split()
)


@dataclass
class Hit:
    chunk: Chunk
    score: float  # cosine similarity
    keyword: bool


def _vector_scores(user, query_vec: np.ndarray, model_id: str, document_ids):
    qs = Chunk.objects.for_user(user).filter(is_active=True, embedding_model=model_id)
    if document_ids:
        qs = qs.filter(document_id__in=document_ids)
    rows = list(qs.values_list("id", "embedding"))
    if not rows:
        return {}
    ids = [r[0] for r in rows]
    mat = from_blobs([bytes(r[1]) for r in rows])
    if mat.shape[1] != query_vec.shape[0]:
        return {}
    sims = mat @ query_vec
    return dict(zip(ids, sims.tolist()))


def fts_query(question: str) -> str:
    tokens = [t for t in re.findall(r"[A-Za-z0-9][A-Za-z0-9_.\-]*", question.lower()) if t not in _STOP]
    tokens = [t.strip(".-") for t in tokens if len(t.strip(".-")) > 1][:16]
    return " OR ".join(f'"{t}"' for t in dict.fromkeys(tokens))


def _keyword_ranks(user, question: str, model_id: str, document_ids, limit: int = 30) -> dict[int, int]:
    match = fts_query(question)
    if not match or connection.vendor != "sqlite":
        return {}
    sql = (
        "SELECT c.id FROM chunk_fts f JOIN documents_chunk c ON c.id = f.rowid "
        "WHERE chunk_fts MATCH %s AND c.user_id = %s AND c.is_active = 1 AND c.embedding_model = %s"
    )
    params: list = [match, user.id, model_id]
    if document_ids:
        sql += f" AND c.document_id IN ({','.join(['%s'] * len(document_ids))})"
        params += list(document_ids)
    sql += " ORDER BY bm25(chunk_fts) LIMIT %s"
    params.append(limit)
    with connection.cursor() as cur:
        cur.execute(sql, params)
        return {row[0]: rank for rank, row in enumerate(cur.fetchall())}


def retrieve(user, question: str, document_ids=None, top_k: int | None = None, min_similarity: float | None = None) -> list[Hit]:
    top_k = top_k or CONFIG.top_k
    threshold = CONFIG.min_similarity if min_similarity is None else min_similarity
    question = question.strip()
    if not question:
        return []
    embedder = get_embedder()
    try:
        qvec = embedder.embed_query(question)
    except Exception as e:  # noqa: BLE001
        raise EmbeddingError(f"Embedding the question failed: {e}") from e
    sims = _vector_scores(user, qvec, embedder.model_id, document_ids)
    if not sims:
        return []
    kw = _keyword_ranks(user, question, embedder.model_id, document_ids)

    passed = {
        cid: s for cid, s in sims.items() if s >= threshold or (cid in kw and s >= threshold * KEYWORD_ALLOWANCE)
    }
    if not passed:
        return []
    vec_rank = {cid: r for r, cid in enumerate(sorted(passed, key=passed.get, reverse=True))}

    def rrf(cid):
        score = 1 / (RRF_K + vec_rank[cid])
        if cid in kw:
            score += 1 / (RRF_K + kw[cid])
        return score

    best = sorted(passed, key=rrf, reverse=True)[:top_k]
    chunks = Chunk.objects.for_user(user).filter(id__in=best).select_related("version", "document")
    by_id = {c.id: c for c in chunks}
    return [Hit(by_id[cid], passed[cid], cid in kw) for cid in best if cid in by_id]
