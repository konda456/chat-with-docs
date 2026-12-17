"""Documents, versions and chunks.

Invariants (see CLAUDE.md):
- Every row carries `user`. Views must go through `.for_user(user)`; never query by id alone.
- At most one version per document is active. Chunk.is_active mirrors its version's flag
  and retrieval filters on it.
- Deletion is hard: rows, embeddings (stored on Chunk), FTS rows (trigger) and files.
"""
from django.conf import settings
from django.db import models


class OwnedQuerySet(models.QuerySet):
    def for_user(self, user):
        return self.filter(user=user)


class Document(models.Model):
    """A logical document. Its content lives in versions."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="documents")
    title = models.CharField(max_length=255)
    # Web documents only: the address the user gave. Each refresh that finds changes is a new version.
    source_url = models.CharField(max_length=1500, blank=True, default="")
    whole_site = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = OwnedQuerySet.as_manager()

    class Meta:
        indexes = [models.Index(fields=["user", "title"])]

    def __str__(self):
        return f"{self.title} (user={self.user_id})"


class DocumentVersion(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending"
        PROCESSING = "processing"
        READY = "ready"
        FAILED = "failed"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    document = models.ForeignKey(Document, on_delete=models.CASCADE, related_name="versions")
    version_no = models.PositiveIntegerField()
    filename = models.CharField(max_length=255)
    file_path = models.CharField(max_length=500)  # relative to settings.UPLOAD_DIR
    file_size = models.PositiveBigIntegerField(default=0)
    file_type = models.CharField(max_length=10)  # pdf | md | txt | csv | web (JSON of the pages read)
    sha256 = models.CharField(max_length=64)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    error = models.TextField(blank=True, default="")
    is_active = models.BooleanField(default=False)
    page_count = models.PositiveIntegerField(null=True, blank=True)
    chunk_count = models.PositiveIntegerField(default=0)
    table_count = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    processed_at = models.DateTimeField(null=True, blank=True)

    objects = OwnedQuerySet.as_manager()

    class Meta:
        ordering = ["-version_no"]
        constraints = [
            models.UniqueConstraint(fields=["document", "version_no"], name="uniq_doc_version"),
        ]


class Chunk(models.Model):
    class Kind(models.TextChoices):
        TEXT = "text"
        TABLE = "table"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    document = models.ForeignKey(Document, on_delete=models.CASCADE, related_name="+")
    version = models.ForeignKey(DocumentVersion, on_delete=models.CASCADE, related_name="chunks")
    chunk_index = models.PositiveIntegerField()
    kind = models.CharField(max_length=8, choices=Kind.choices, default=Kind.TEXT)
    page_start = models.PositiveIntegerField(null=True, blank=True)
    page_end = models.PositiveIntegerField(null=True, blank=True)
    section = models.CharField(max_length=500, blank=True, default="")
    # Web pages only. Nullable on purpose: SQLite then adds the column in place. A non-null column makes
    # Django rebuild the table, which silently drops the chunk_fts triggers.
    source_url = models.CharField(max_length=1500, null=True, blank=True)
    content = models.TextField()
    embedding = models.BinaryField()  # float32, L2-normalized
    embedding_model = models.CharField(max_length=120)
    is_active = models.BooleanField(default=False)

    objects = OwnedQuerySet.as_manager()

    class Meta:
        ordering = ["chunk_index"]
        indexes = [models.Index(fields=["user", "is_active", "embedding_model"])]
