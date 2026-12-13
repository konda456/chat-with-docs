import shutil

import pytest
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient


@pytest.fixture(autouse=True)
def _isolated_uploads(settings, tmp_path):
    settings.UPLOAD_DIR = tmp_path / "uploads"
    settings.UPLOAD_DIR.mkdir()
    yield
    shutil.rmtree(tmp_path, ignore_errors=True)


def _client(email):
    user = get_user_model().objects.create_user(username=email, email=email, password="pw-123456789")
    c = APIClient()
    c.force_login(user)
    c.user = user
    return c


@pytest.fixture
def alice(db):
    return _client("alice@example.com")


@pytest.fixture
def bob(db):
    return _client("bob@example.com")


def upload(client, name, content, title=None, url="/api/documents"):
    data = content if isinstance(content, bytes) else content.encode()
    payload = {"file": SimpleUploadedFile(name, data)}
    if title:
        payload["title"] = title
    return client.post(url, payload, format="multipart")


def ask(client, question, thread_id=None, **extra):
    if thread_id is None:
        thread_id = client.post("/api/threads").json()["id"]
    r = client.post(f"/api/threads/{thread_id}/messages", {"content": question, **extra}, format="json")
    return r
