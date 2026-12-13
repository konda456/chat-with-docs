"""SQLite FTS5 keyword index over chunk content, kept in sync by triggers.

External-content table: text lives only in documents_chunk; the delete trigger removes
index entries when a chunk row is hard-deleted (including via ON DELETE CASCADE).
"""
from django.db import migrations

CREATE = [
    "CREATE VIRTUAL TABLE IF NOT EXISTS chunk_fts USING fts5("
    "content, section, content='documents_chunk', content_rowid='id', tokenize='porter unicode61')",
    "CREATE TRIGGER IF NOT EXISTS chunk_fts_ai AFTER INSERT ON documents_chunk BEGIN "
    "INSERT INTO chunk_fts(rowid, content, section) VALUES (new.id, new.content, new.section); END",
    "CREATE TRIGGER IF NOT EXISTS chunk_fts_ad AFTER DELETE ON documents_chunk BEGIN "
    "INSERT INTO chunk_fts(chunk_fts, rowid, content, section) VALUES ('delete', old.id, old.content, old.section); END",
    "CREATE TRIGGER IF NOT EXISTS chunk_fts_au AFTER UPDATE OF content, section ON documents_chunk BEGIN "
    "INSERT INTO chunk_fts(chunk_fts, rowid, content, section) VALUES ('delete', old.id, old.content, old.section); "
    "INSERT INTO chunk_fts(rowid, content, section) VALUES (new.id, new.content, new.section); END",
]
DROP = [
    "DROP TRIGGER IF EXISTS chunk_fts_au",
    "DROP TRIGGER IF EXISTS chunk_fts_ad",
    "DROP TRIGGER IF EXISTS chunk_fts_ai",
    "DROP TABLE IF EXISTS chunk_fts",
]


def forwards(apps, schema_editor):
    if schema_editor.connection.vendor != "sqlite":
        return
    for sql in CREATE:
        schema_editor.execute(sql)


def backwards(apps, schema_editor):
    if schema_editor.connection.vendor != "sqlite":
        return
    for sql in DROP:
        schema_editor.execute(sql)


class Migration(migrations.Migration):
    dependencies = [("documents", "0001_initial")]
    operations = [migrations.RunPython(forwards, backwards)]
