"""Upload, activation and hard delete. Views stay thin; all writes go through here."""
from __future__ import annotations

import hashlib
import logging
import uuid
from pathlib import Path

from django.conf import settings
from django.db import connection, transaction
from django.utils import timezone

from config.env import CONFIG, TESTING
from ingestion.parsers import SUPPORTED_TYPES, detect_type

from .models import Chunk, Document, DocumentVersion

log = logging.getLogger("cwd")


class UploadError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def default_title(filename: str) -> str:
    return Path(filename).stem.strip() or filename


def _validate(upload) -> tuple[str, bytes]:
    name = Path(upload.name or "").name
    file_type = detect_type(name)
    if file_type not in SUPPORTED_TYPES:
        raise UploadError("Unsupported file type. Upload a PDF, Markdown (.md), text (.txt) or CSV file.")
    if upload.size > CONFIG.max_upload_mb * 1024 * 1024:
        raise UploadError(f"File is larger than {CONFIG.max_upload_mb} MB.", 413)
    data = upload.read()
    if not data:
        raise UploadError("The file is empty.")
    if file_type == "pdf" and not data[:1024].lstrip().startswith(b"%PDF"):
        raise UploadError("This file has a .pdf extension but is not a PDF.")
    if file_type != "pdf" and b"\x00" in data[:4096]:
        raise UploadError("This looks like a binary file, not text.")
    return file_type, data


def _store(user_id: int, file_type: str, data: bytes) -> str:
    rel = Path(str(user_id)) / f"{uuid.uuid4().hex}.{file_type}"
    full = settings.UPLOAD_DIR / rel
    full.parent.mkdir(parents=True, exist_ok=True)
    full.write_bytes(data)
    return rel.as_posix()


def _remove_file(rel: str) -> None:
    try:
        (settings.UPLOAD_DIR / rel).unlink(missing_ok=True)
    except OSError:
        log.exception("Could not delete file %s", rel)


def create_version(user, upload, document: Document | None = None, title: str = "") -> tuple[DocumentVersion, bool]:
    """Store the file and create a pending version.

    With no `document`, a document with the same title (case-insensitive) gets a new version;
    otherwise a new document is created. Returns (version, is_new_version).
    """
    file_type, data = _validate(upload)
    filename = Path(upload.name).name
    sha = hashlib.sha256(data).hexdigest()

    if document is None:
        title = (title or default_title(filename)).strip()[:255]
        document = Document.objects.for_user(user).filter(title__iexact=title).first()
        if document is None:
            document = Document(user=user, title=title)

    if document.pk:
        live = document.versions.exclude(status=DocumentVersion.Status.FAILED).filter(sha256=sha).first()
        if live:
            raise UploadError(f"This exact file is already uploaded as version {live.version_no} of “{document.title}”.", 409)

    rel = _store(user.id, file_type, data)
    try:
        with transaction.atomic():
            is_new_version = document.pk is not None
            if not is_new_version:
                document.save()
            last = document.versions.order_by("-version_no").first()
            version = DocumentVersion.objects.create(
                user=user,
                document=document,
                version_no=(last.version_no + 1) if last else 1,
                filename=filename[:255],
                file_path=rel,
                file_size=len(data),
                file_type=file_type,
                sha256=sha,
            )
            document.save(update_fields=["updated_at"])
    except Exception:
        _remove_file(rel)
        raise

    from ingestion.pipeline import enqueue

    if TESTING:  # tests wrap each case in a transaction that never commits
        enqueue(version.id)
    else:
        transaction.on_commit(lambda: enqueue(version.id))
    return version, is_new_version


def activate(version: DocumentVersion) -> None:
    """Make `version` the only active version of its document (and flip its chunks)."""
    with transaction.atomic():
        others = DocumentVersion.objects.filter(document_id=version.document_id).exclude(pk=version.pk)
        others.update(is_active=False)
        Chunk.objects.filter(document_id=version.document_id).exclude(version_id=version.pk).update(is_active=False)
        DocumentVersion.objects.filter(pk=version.pk).update(is_active=True)
        Chunk.objects.filter(version_id=version.pk).update(is_active=True)
        Document.objects.filter(pk=version.document_id).update(updated_at=timezone.now())


def _redact_answers_citing(version_ids: list[int]) -> None:
    """Chat answers built from deleted content are redacted, so it never shows up in chat again."""
    from chat.models import Citation, Message

    msg_ids = list(Citation.objects.filter(version_id__in=version_ids).values_list("message_id", flat=True).distinct())
    if msg_ids:
        Message.objects.filter(pk__in=msg_ids).update(
            content="This answer was removed because a document it was based on has been deleted.", redacted=True
        )
        Citation.objects.filter(message_id__in=msg_ids).delete()


def _optimize_fts() -> None:
    # Merge FTS segments so tokens from deleted rows are physically dropped from the index.
    if connection.vendor == "sqlite":
        with connection.cursor() as cur:
            cur.execute("INSERT INTO chunk_fts(chunk_fts) VALUES('optimize')")


def delete_document(document: Document) -> None:
    files = list(document.versions.values_list("file_path", flat=True))
    with transaction.atomic():
        _redact_answers_citing(list(document.versions.values_list("id", flat=True)))
        document.delete()  # cascades: versions -> chunks (embeddings) -> FTS rows via trigger
        _optimize_fts()
    for f in files:
        _remove_file(f)


def delete_version(version: DocumentVersion) -> None:
    """Delete one version. If it was active, the newest remaining ready version takes over.
    Deleting the last version deletes the document."""
    document = version.document
    if not document.versions.exclude(pk=version.pk).exists():
        delete_document(document)
        return
    rel = version.file_path
    with transaction.atomic():
        was_active = version.is_active
        _redact_answers_citing([version.id])
        version.delete()
        _optimize_fts()
        if was_active:
            successor = document.versions.filter(status=DocumentVersion.Status.READY).order_by("-version_no").first()
            if successor:
                activate(successor)
    _remove_file(rel)
