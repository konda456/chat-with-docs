"""Background ingestion: parse -> chunk -> embed -> store -> activate.

A new version becomes active only once it is READY, so the previous version keeps answering
questions while the new one processes, and a failed upload never knocks out a working one.
Tests run ingestion synchronously.
"""
from __future__ import annotations

import logging
import threading
from concurrent.futures import ThreadPoolExecutor

from django.conf import settings
from django.db import close_old_connections, transaction
from django.utils import timezone

from config.env import TESTING
from documents.models import Chunk, DocumentVersion
from rag.embeddings import get_embedder, to_blob

from .blocks import ParseError, TableBlock
from .chunker import chunk_blocks
from .parsers import parse_file

log = logging.getLogger("cwd")
_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="ingest")


def enqueue(version_id: int) -> None:
    if TESTING:
        process_version(version_id)
    else:
        _pool.submit(_run_in_thread, version_id)


def _run_in_thread(version_id: int) -> None:
    close_old_connections()
    try:
        process_version(version_id)
    finally:
        close_old_connections()


def embed_text(title: str, section: str, content: str) -> str:
    """What gets embedded: document title + heading path give a chunk its context."""
    head = " > ".join(p for p in (title, section) if p)
    return f"{head}\n{content}" if head else content


def process_version(version_id: int) -> None:
    v = DocumentVersion.objects.select_related("document").filter(pk=version_id).first()
    if v is None:
        return
    was_ready = v.status == DocumentVersion.Status.READY
    DocumentVersion.objects.filter(pk=v.pk).update(status=DocumentVersion.Status.PROCESSING, error="")
    try:
        blocks, page_count = parse_file(settings.UPLOAD_DIR / v.file_path, v.file_type, display_name=v.filename)
        drafts = chunk_blocks(blocks)
        if not drafts:
            raise ParseError("No text could be extracted from this file.")
        embedder = get_embedder()
        vectors = embedder.embed_documents([embed_text(v.document.title, d.section, d.content) for d in drafts])
        chunks = [
            Chunk(
                user_id=v.user_id,
                document_id=v.document_id,
                version_id=v.pk,
                chunk_index=i,
                kind=d.kind,
                page_start=d.page_start,
                page_end=d.page_end,
                section=d.section[:500],
                content=d.content,
                embedding=to_blob(vec),
                embedding_model=embedder.model_id,
                is_active=False,
            )
            for i, (d, vec) in enumerate(zip(drafts, vectors))
        ]
        with transaction.atomic():
            # The version may have been deleted while we were working.
            if not DocumentVersion.objects.select_for_update().filter(pk=v.pk).exists():
                return
            Chunk.objects.filter(version_id=v.pk).delete()  # idempotent re-runs
            Chunk.objects.bulk_create(chunks, batch_size=500)
            DocumentVersion.objects.filter(pk=v.pk).update(
                status=DocumentVersion.Status.READY,
                page_count=page_count,
                chunk_count=len(chunks),
                table_count=sum(isinstance(b, TableBlock) for b in blocks),
                processed_at=timezone.now(),
            )
            # A fresh upload becomes active unless a newer version already is (uploads may finish
            # out of order). A reindex keeps whatever was active before.
            newer_active = DocumentVersion.objects.filter(
                document_id=v.document_id, is_active=True, version_no__gt=v.version_no
            ).exists()
            if v.is_active or (not was_ready and not newer_active):
                from documents.services import activate

                activate(v)
        log.info("Ingested version %s: %s chunks", v.pk, len(chunks))
    except ParseError as e:
        _fail(v.pk, str(e))
    except Exception as e:  # noqa: BLE001 - report any failure to the user instead of hanging in "processing"
        log.exception("Ingestion failed for version %s", v.pk)
        _fail(v.pk, f"Processing failed: {type(e).__name__}: {e}"[:500])


def _fail(version_id: int, message: str) -> None:
    DocumentVersion.objects.filter(pk=version_id).update(
        status=DocumentVersion.Status.FAILED, error=message, processed_at=timezone.now()
    )


def resume_unfinished() -> None:
    """Re-queue versions a server restart left pending/processing."""

    def _go():
        close_old_connections()
        try:
            ids = list(
                DocumentVersion.objects.filter(
                    status__in=[DocumentVersion.Status.PENDING, DocumentVersion.Status.PROCESSING]
                ).values_list("id", flat=True)
            )
        except Exception:  # table may not exist before the first migrate
            return
        finally:
            close_old_connections()
        for vid in ids:
            enqueue(vid)

    threading.Timer(2.0, _go).start()
