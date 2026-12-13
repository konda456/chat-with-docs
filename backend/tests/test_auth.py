from rest_framework.test import APIClient


def test_signup_login_logout_flow(db):
    c = APIClient(enforce_csrf_checks=False)
    r = c.post("/api/auth/signup", {"email": "New@Example.com ", "password": "correct-horse-9"}, format="json")
    assert r.status_code == 201 and r.json()["email"] == "new@example.com"
    assert c.get("/api/auth/me").json()["email"] == "new@example.com"

    assert c.post("/api/auth/logout").status_code == 200
    assert c.get("/api/auth/me").status_code == 401

    assert c.post("/api/auth/login", {"email": "new@example.com", "password": "wrong-pass-1"}, format="json").status_code == 400
    assert c.post("/api/auth/login", {"email": "NEW@example.com", "password": "correct-horse-9"}, format="json").status_code == 200
    assert c.get("/api/auth/me").status_code == 200


def test_signup_validation(db):
    c = APIClient()
    assert c.post("/api/auth/signup", {"email": "nope", "password": "correct-horse-9"}, format="json").status_code == 400
    assert c.post("/api/auth/signup", {"email": "a@b.co", "password": "short"}, format="json").status_code == 400
    assert c.post("/api/auth/signup", {"email": "a@b.co", "password": "correct-horse-9"}, format="json").status_code == 201
    c2 = APIClient()
    assert c2.post("/api/auth/signup", {"email": "a@b.co", "password": "correct-horse-9"}, format="json").status_code == 409


def test_api_requires_login(db):
    c = APIClient()
    for url in ["/api/documents", "/api/threads", "/api/auth/me"]:
        assert c.get(url).status_code == 401


def test_csrf_enforced_for_session_writes(db, alice):
    c = APIClient(enforce_csrf_checks=True)
    c.force_login(alice.user)
    assert c.post("/api/threads").status_code == 403
