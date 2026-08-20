"""Tests für JWT-Auth: /api ist ohne Token gesperrt, Login liefert ein gültiges Token."""
import httpx
import pytest


@pytest.fixture
async def raw_client():
    """Client OHNE Auth-Header — zum Testen der Sperre selbst."""
    from app.main import app
    from app.db import init_db
    init_db()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def test_api_rejects_without_token(raw_client):
    r = await raw_client.get("/api/rooms")
    assert r.status_code == 401


async def test_api_rejects_bad_token(raw_client):
    r = await raw_client.get("/api/rooms", headers={"Authorization": "Bearer garbage"})
    assert r.status_code == 401


async def test_health_stays_open_without_token(raw_client):
    r = await raw_client.get("/health")
    assert r.status_code == 200


async def test_login_with_correct_credentials(raw_client, monkeypatch):
    from app.core.auth import hash_password
    from app.settings import settings

    salt, h = hash_password("testpass123")
    monkeypatch.setattr(settings, "admin_user", "testuser")
    monkeypatch.setattr(settings, "admin_password_salt", salt)
    monkeypatch.setattr(settings, "admin_password_hash", h)

    r = await raw_client.post("/api/auth/token", json={"username": "testuser", "password": "testpass123"})
    assert r.status_code == 200
    token = r.json()["access_token"]

    r = await raw_client.get("/api/rooms", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200


async def test_login_with_wrong_password(raw_client, monkeypatch):
    from app.core.auth import hash_password
    from app.settings import settings

    salt, h = hash_password("testpass123")
    monkeypatch.setattr(settings, "admin_user", "testuser")
    monkeypatch.setattr(settings, "admin_password_salt", salt)
    monkeypatch.setattr(settings, "admin_password_hash", h)

    r = await raw_client.post("/api/auth/token", json={"username": "testuser", "password": "wrong"})
    assert r.status_code == 401


# ── S2: Geräte-Token als Passwort-Ersatz fürs Mobile-App-Bundle ────────
async def test_login_with_device_token(raw_client, monkeypatch):
    from app.settings import settings

    monkeypatch.setattr(settings, "device_token", "supersecret-device-token")
    r = await raw_client.post("/api/auth/token", json={"device_token": "supersecret-device-token"})
    assert r.status_code == 200
    token = r.json()["access_token"]
    r = await raw_client.get("/api/rooms", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200


async def test_login_with_wrong_device_token(raw_client, monkeypatch):
    from app.settings import settings

    monkeypatch.setattr(settings, "device_token", "supersecret-device-token")
    r = await raw_client.post("/api/auth/token", json={"device_token": "falsch"})
    assert r.status_code == 401


# ── S3: In-Memory-Rate-Limit gegen Login-Brute-Force ───────────────────
async def test_login_rate_limited_after_too_many_attempts(raw_client, monkeypatch):
    from collections import defaultdict
    from app.routers import auth as auth_router

    monkeypatch.setattr(auth_router, "_login_attempts", defaultdict(list))  # sauberer Start
    for _ in range(5):
        r = await raw_client.post("/api/auth/token", json={"username": "x", "password": "wrong"})
        assert r.status_code == 401
    r = await raw_client.post("/api/auth/token", json={"username": "x", "password": "wrong"})
    assert r.status_code == 429
