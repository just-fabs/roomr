"""Tests für neue Roomr-Funktionen: Löschen, manuelle Objekte, suggest-Herleitung."""
import io

import httpx
import pytest


@pytest.fixture
async def client():
    from app.main import app
    from app.db import init_db
    init_db()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def _mk_room(client, name="Löschtest"):
    r = await client.post("/api/rooms", json={"name": name})
    return r.json()["id"]


async def test_delete_room(client):
    rid = await _mk_room(client, "ZuLöschen")
    r = await client.delete(f"/api/rooms/{rid}")
    assert r.status_code == 200
    assert r.json()["ok"] is True
    # Nach Löschen: 404
    r = await client.get(f"/api/rooms/{rid}")
    assert r.status_code == 404

async def test_delete_room_with_relations(client):
    """Löschen entfernt auch Fotos/Objekte (Cascade)."""
    rid = await _mk_room(client, "MitDaten")
    # Foto + Objekt anlegen
    files = {"file": ("a.jpg", io.BytesIO(b"fake"), "image/jpeg")}
    await client.post(f"/api/rooms/{rid}/photos", files=files)
    await client.post(f"/api/rooms/{rid}/objects", json={"name": "Sofa", "breite_cm": 200, "tiefe_cm": 90})
    await client.delete(f"/api/rooms/{rid}")
    r = await client.get(f"/api/rooms/{rid}")
    assert r.status_code == 404


async def test_add_object_with_dimensions(client):
    rid = await _mk_room(client, "ObjektTest")
    r = await client.post(f"/api/rooms/{rid}/objects", json={"name": "Sofa", "breite_cm": 220, "tiefe_cm": 100, "hoehe_cm": 80})
    assert r.status_code == 200
    assert r.json()["name"] == "Sofa"
    assert r.json()["breite_cm"] == 220
    # Im Raum-Detail sichtbar
    g = await client.get(f"/api/rooms/{rid}")
    assert any(o["name"] == "Sofa" and o["breite_cm"] == 220 for o in g.json()["objekte"])


async def test_delete_object(client):
    rid = await _mk_room(client, "ObjektLöschen")
    r = await client.post(f"/api/rooms/{rid}/objects", json={"name": "Tisch", "breite_cm": 100, "tiefe_cm": 100})
    oid = r.json()["id"]
    r = await client.delete(f"/api/rooms/{rid}/objects/{oid}")
    assert r.status_code == 200
    g = await client.get(f"/api/rooms/{rid}")
    assert len(g.json()["objekte"]) == 0


async def test_suggest_derives_dimensions_from_objects(client):
    """suggest funktioniert auch OHNE Analyse, wenn Objekte existieren (Herleitung)."""
    # Vision suggest mocken (kein Netz)
    from app.core import vision
    def _fake(bw, th, objekte, ziel):
        return {"layout": [{"name": "Sofa", "x": 0, "y": 0, "breite_cm": 100, "tiefe_cm": 50, "rot_deg": 0}],
                "begruendung": "ok", "neue_moebel": []}
    vision.suggest_layout = _fake  # type: ignore

    rid = await _mk_room(client, "Herleiten")
    await client.post(f"/api/rooms/{rid}/objects", json={"name": "Sofa", "breite_cm": 200, "tiefe_cm": 100})
    r = await client.post(f"/api/rooms/{rid}/layout/suggest", json={"ziel": "test"})
    assert r.status_code == 200
    assert r.json()["layout_id"]


async def test_suggest_error_without_dims_or_objects(client):
    rid = await _mk_room(client, "Nichts")
    r = await client.post(f"/api/rooms/{rid}/layout/suggest", json={"ziel": "x"})
    assert r.status_code == 400


@pytest.fixture
async def isolated_client(tmp_path, monkeypatch):
    # eigene SQLite-Datei: app/db.py zeigt normalerweise auf die geteilte Prod-DB
    # (Pfad-Bug, siehe Befund) — DELETE /api/rooms darf die NICHT treffen.
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from app import db
    from app.main import app

    engine = create_engine(f"sqlite:///{tmp_path}/isolated.db", connect_args={"check_same_thread": False})
    db.Base.metadata.create_all(engine)
    TestSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    monkeypatch.setattr(db, "SessionLocal", TestSession)

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def test_delete_all_rooms(isolated_client):
    await _mk_room(isolated_client, "Raum1")
    await _mk_room(isolated_client, "Raum2")
    r = await isolated_client.delete("/api/rooms")
    assert r.status_code == 200
    assert r.json()["deleted"] == 2
    g = await isolated_client.get("/api/rooms")
    assert g.json() == []


async def test_delete_all_rooms_removes_relations(isolated_client):
    rid = await _mk_room(isolated_client, "MitFoto")
    files = {"file": ("a.jpg", io.BytesIO(b"fake"), "image/jpeg")}
    await isolated_client.post(f"/api/rooms/{rid}/photos", files=files)
    r = await isolated_client.delete("/api/rooms")
    assert r.json()["deleted"] == 1
    assert (await isolated_client.get(f"/api/rooms/{rid}")).status_code == 404