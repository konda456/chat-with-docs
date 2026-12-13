import os

from django.apps import AppConfig
from django.db.backends.signals import connection_created


def _sqlite_pragmas(sender, connection, **kwargs):
    if connection.vendor != "sqlite":
        return
    with connection.cursor() as cur:
        # Overwrite deleted rows with zeros so hard-deleted text does not linger in free pages.
        cur.execute("PRAGMA secure_delete=ON;")
        cur.execute("PRAGMA journal_mode=WAL;")
        cur.execute("PRAGMA foreign_keys=ON;")


class DocumentsConfig(AppConfig):
    name = "documents"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self):
        connection_created.connect(_sqlite_pragmas)
        # In the runserver child process, resume ingestion that a restart interrupted.
        if os.environ.get("RUN_MAIN") == "true":
            from ingestion.pipeline import resume_unfinished

            resume_unfinished()
