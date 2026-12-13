"""Tenant isolation: another user's ids are 404 everywhere, and retrieval never crosses users."""
from documents.models import Chunk
from rag.retrieval import retrieve

from .conftest import ask, upload

SECRET = "# Merger\n\nProject Falcon acquisition price is 812 million dollars.\n"


def test_other_user_gets_404_everywhere(alice, bob):
    doc = upload(alice, "secret.md", SECRET).json()["document"]
    vid = doc["versions"][0]["id"]
    cid = Chunk.objects.filter(version_id=vid).first().id
    tid = alice.post("/api/threads").json()["id"]

    assert bob.get("/api/documents").json()["documents"] == []
    for url in [f"/api/documents/{doc['id']}", f"/api/versions/{vid}/file", f"/api/chunks/{cid}", f"/api/threads/{tid}"]:
        assert bob.get(url).status_code == 404, url
    assert bob.delete(f"/api/documents/{doc['id']}").status_code == 404
    assert bob.delete(f"/api/versions/{vid}").status_code == 404
    assert bob.post(f"/api/versions/{vid}/activate").status_code == 404
    assert bob.post(f"/api/threads/{tid}/messages", {"content": "hi"}, format="json").status_code == 404
    r = upload(bob, "evil.md", "x", url=f"/api/documents/{doc['id']}/versions")
    assert r.status_code == 404
    # alice's data is untouched
    assert alice.get(f"/api/documents/{doc['id']}").status_code == 200


def test_retrieval_and_chat_never_cross_users(alice, bob):
    upload(alice, "secret.md", SECRET)
    assert retrieve(bob.user, "Project Falcon acquisition price") == []
    msg = ask(bob, "What is the Project Falcon acquisition price?").json()["assistant_message"]
    assert "812" not in msg["content"] and msg["citations"] == []
    # filtering by someone else's document id is rejected, not honored
    alice_doc = alice.get("/api/documents").json()["documents"][0]["id"]
    r = ask(bob, "Project Falcon price?", document_ids=[alice_doc])
    assert r.status_code == 400


def test_same_title_different_users_are_separate_documents(alice, bob):
    a = upload(alice, "secret.md", SECRET).json()
    b = upload(bob, "secret.md", "# Merger\n\nNothing here.\n").json()
    assert a["document"]["id"] != b["document"]["id"] and b["is_new_version"] is False
