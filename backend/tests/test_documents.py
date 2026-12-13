from django.conf import settings
from django.db import connection

from chat.models import Message
from documents.models import Chunk, Document, DocumentVersion
from rag.retrieval import retrieve

from .conftest import ask, upload
from .pdfgen import Page, build_pdf

POLICY_V1 = "# Travel policy\n\nThe hotel limit is 150 EUR per night for all employees.\n"
POLICY_V2 = "# Travel policy\n\nThe hotel limit is 210 EUR per night for all employees.\n"


def fts_count(chunk_ids=None):
    with connection.cursor() as cur:
        cur.execute("SELECT count(*) FROM chunk_fts WHERE chunk_fts MATCH 'hotel'")
        return cur.fetchone()[0]


def test_upload_markdown_ready_with_metadata(alice):
    r = upload(alice, "policy.md", POLICY_V1)
    assert r.status_code == 201
    body = r.json()
    assert body["is_new_version"] is False
    v = body["document"]["versions"][0]
    assert v["status"] == "ready" and v["is_active"] and v["chunk_count"] >= 1
    c = Chunk.objects.get(version_id=v["id"])
    assert c.user_id == alice.user.id and c.is_active and c.section == "Travel policy" and c.chunk_index == 0


def test_rejects_bad_uploads(alice):
    assert upload(alice, "x.exe", "hello").status_code == 400
    assert upload(alice, "x.pdf", "not a pdf").status_code == 400
    assert upload(alice, "empty.txt", b"").status_code == 400
    assert alice.post("/api/documents", {}, format="multipart").status_code == 400


def test_scanned_pdf_fails_with_message(alice):
    r = upload(alice, "scan.pdf", build_pdf([Page()]))
    v = r.json()["version"]
    v = DocumentVersion.objects.get(pk=v["id"])
    assert v.status == "failed" and "OCR" in v.error and not v.is_active


def test_new_version_by_title_supersedes_old(alice):
    v1 = upload(alice, "policy.md", POLICY_V1).json()["version"]
    r = upload(alice, "policy.md", POLICY_V2)
    assert r.status_code == 201 and r.json()["is_new_version"] is True
    doc = r.json()["document"]
    assert [v["version_no"] for v in doc["versions"]] == [2, 1]
    assert doc["active_version"] == 2
    assert not DocumentVersion.objects.get(pk=v1["id"]).is_active
    assert not Chunk.objects.filter(version_id=v1["id"], is_active=True).exists()

    hits = retrieve(alice.user, "hotel limit per night")
    assert hits and all(h.chunk.version.version_no == 2 for h in hits)

    r = ask(alice, "What is the hotel limit per night?")
    msg = r.json()["assistant_message"]
    assert msg["grounded"] and "210" in msg["content"] and "150" not in msg["content"]
    assert msg["citations"][0]["version_no"] == 2


def test_explicit_new_version_and_duplicate(alice):
    doc = upload(alice, "a.md", POLICY_V1).json()["document"]
    url = f"/api/documents/{doc['id']}/versions"
    r = upload(alice, "renamed-file.md", POLICY_V2, url=url)
    assert r.status_code == 201 and r.json()["version"]["version_no"] == 2
    assert upload(alice, "again.md", POLICY_V2, url=url).status_code == 409


def test_failed_new_version_keeps_old_active(alice):
    v1 = upload(alice, "report.pdf", build_pdf([Page().text(72, 72, "Hotel limit is 99 EUR.")])).json()["version"]
    assert v1["status"] == "ready"
    r = upload(alice, "report.pdf", build_pdf([Page()]))  # image-only -> fails
    assert r.json()["version"]["status"] == "failed"
    assert DocumentVersion.objects.get(pk=v1["id"]).is_active
    assert retrieve(alice.user, "hotel limit EUR")


def test_rollback_activate(alice):
    v1 = upload(alice, "policy.md", POLICY_V1).json()["version"]
    upload(alice, "policy.md", POLICY_V2)
    assert alice.post(f"/api/versions/{v1['id']}/activate").status_code == 200
    hits = retrieve(alice.user, "hotel limit per night")
    assert hits and hits[0].chunk.version_id == v1["id"]


def test_hard_delete_document(alice):
    r = upload(alice, "policy.md", POLICY_V1)
    doc = r.json()["document"]
    upload(alice, "policy.md", POLICY_V2)
    msg = ask(alice, "What is the hotel limit per night?").json()["assistant_message"]
    assert msg["citations"]
    paths = list(DocumentVersion.objects.filter(document_id=doc["id"]).values_list("file_path", flat=True))
    assert all((settings.UPLOAD_DIR / p).exists() for p in paths)
    assert fts_count() == 2

    assert alice.delete(f"/api/documents/{doc['id']}").status_code == 204

    assert not Document.objects.filter(pk=doc["id"]).exists()
    assert not DocumentVersion.objects.filter(document_id=doc["id"]).exists()
    assert not Chunk.objects.filter(document_id=doc["id"]).exists()
    assert fts_count() == 0
    assert not any((settings.UPLOAD_DIR / p).exists() for p in paths)
    assert retrieve(alice.user, "hotel limit per night") == []
    # the old answer is redacted and its citations are gone
    m = Message.objects.get(pk=msg["id"])
    assert m.redacted and "210" not in m.content and not m.citations.exists()
    again = ask(alice, "What is the hotel limit per night?").json()["assistant_message"]
    assert not again["grounded"] and again["citations"] == []


def test_delete_active_version_promotes_previous(alice):
    v1 = upload(alice, "policy.md", POLICY_V1).json()["version"]
    v2 = upload(alice, "policy.md", POLICY_V2).json()["version"]
    assert alice.delete(f"/api/versions/{v2['id']}").status_code == 204
    assert not Chunk.objects.filter(version_id=v2["id"]).exists()
    assert DocumentVersion.objects.get(pk=v1["id"]).is_active
    hits = retrieve(alice.user, "hotel limit per night")
    assert hits and "150" in hits[0].chunk.content
    # deleting the last version removes the document
    assert alice.delete(f"/api/versions/{v1['id']}").status_code == 204
    assert not Document.objects.exists()
