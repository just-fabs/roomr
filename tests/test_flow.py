"""Vollständiger Flow-Smoke-Test für Roomr — alle Funktionen durchexerziert.

Nutzt gemockte Vision (kein echter Cloud-Key nötig), testet aber die komplette
API-Kette: Raum anlegen → Foto hochladen → Eich-Referenz → Analyse (mocked KI)
→ Layout-Vorschlag (mocked KI) → Bewertung (mocked KI).
"""
import io

import httpx
import pytest

# Mock für die Cloud-KI
def _fake_analyze(image_paths, eich_cm, eich_besch):
    return {
        "raum": {"breite_cm": 450.0, "tiefe_cm": 300.0},
        "objekte": [
            {"name": "Sofa", "kategorie": "Sitzmöbel", "x": 30.0, "y": 30.0, "breite_cm": 120.0, "tiefe_cm": 120.0, "hoehe_cm": 90.0},
            {"name": "Tisch", "kategorie": "Möbel", "x": 180.0, "y": 180.0, "breite_cm": 90.0, "tiefe_cm": 90.0, "hoehe_cm": 75.0},
        ],
        "grundriss": {"waende": [], "tueren": [], "fenster": []},
    }


def _fake_suggest(bw, th, objekte, ziel):
    return {
        "layout": [{"name": "Sofa", "x": 0.0, "y": 0.0, "breite_cm": 120.0, "tiefe_cm": 120.0, "rot_deg": 0.0}],
        "begruendung": "Sofa ans Fenster für Tageslicht.",
        "neue_moebel": [{"name": "Couchtisch", "breite_cm": 80.0, "tiefe_cm": 80.0, "kauf_hinweis": "IKEA"}],
    }


def _fake_evaluate(bw, th, layout, ziel):
    return {"funktionalitaet": 85.0, "aesthetik": 78.0, "gesamt": 82.0, "kommentar": "Gutes Layout", "tipps": ["Mehr Stauraum"]}


@pytest.fixture(autouse=True)
def _mock_vision(monkeypatch):
    from app.core import vision
    monkeypatch.setattr(vision, "analyze_room", _fake_analyze)
    monkeypatch.setattr(vision, "suggest_layout", _fake_suggest)
    monkeypatch.setattr(vision, "evaluate_layout", _fake_evaluate)


@pytest.fixture
async def client(auth_headers):
    from app.main import app
    from app.db import init_db
    init_db()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test", headers=auth_headers) as c:
        yield c


# ── Einzelne Funktionen ──────────────────────────────────────────────
async def test_health(client):
    r = await client.get("/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"


async def test_create_and_list_room(client):
    r = await client.post("/api/rooms", json={"name": "Wohnzimmer", "ziel": "max Stauraum"})
    assert r.status_code == 200
    rid = r.json()["id"]
    r = await client.get("/api/rooms")
    assert any(x["id"] == rid for x in r.json())


async def test_upload_photo(client):
    r = await client.post("/api/rooms", json={"name": "MitFoto"})
    rid = r.json()["id"]
    files = {"file": ("test.jpg", io.BytesIO(b"\xff\xd8\xff\xe0fakejpeg"), "image/jpeg")}
    r = await client.post(f"/api/rooms/{rid}/photos?richtung=Wand+1", files=files)
    assert r.status_code == 200
    assert r.json()["ok"] is True
    g = await client.get(f"/api/rooms/{rid}")
    assert len(g.json()["photos"]) == 1


async def test_analyze_full_flow(client):
    # Raum + Foto + Eich
    r = await client.post("/api/rooms", json={"name": "Analyse", "ziel": "Home-Office"})
    rid = r.json()["id"]
    files = {"file": ("a.jpg", io.BytesIO(b"\xff\xd8fake"), "image/jpeg")}
    await client.post(f"/api/rooms/{rid}/photos", files=files)
    await client.post(f"/api/rooms/{rid}/update", json={"eich_referenz_cm": 90, "eich_referenz_beschreibung": "Türbreite"})

    # Analyse
    r = await client.post(f"/api/rooms/{rid}/analyze")
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True
    assert body["raum"]["breite_cm"] == 450.0
    assert len(body["objekte"]) == 2

    # Grundriss-Daten im Raum-Detail
    g = await client.get(f"/api/rooms/{rid}")
    assert g.json()["raum_breite_cm"] == 450.0
    assert len(g.json()["objekte"]) == 2


async def test_analyze_twice_no_duplicates(client):
    """Re-Analyse darf Objekte NICHT duplizieren (kein doppeltes Digitalisieren)."""
    r = await client.post("/api/rooms", json={"name": "Dedup"})
    rid = r.json()["id"]
    files = {"file": ("a.jpg", io.BytesIO(b"\xff\xd8fake"), "image/jpeg")}
    await client.post(f"/api/rooms/{rid}/photos", files=files)
    await client.post(f"/api/rooms/{rid}/update", json={"eich_referenz_cm": 90})

    # Volle Analyse zweimal → Objekte müssen gleich bleiben statt sich zu verdoppeln
    for _ in range(2):
        r = await client.post(f"/api/rooms/{rid}/analyze")
        assert r.status_code == 200
    g = await client.get(f"/api/rooms/{rid}")
    assert len(g.json()["objekte"]) == 2  # nicht 2x2=4


async def test_suggest_layout_and_evaluate(client):
    # Setup: Raum + Foto + Eich + Analyse
    r = await client.post("/api/rooms", json={"name": "Layout", "ziel": "Stauraum"})
    rid = r.json()["id"]
    files = {"file": ("a.jpg", io.BytesIO(b"\xff\xd8fake"), "image/jpeg")}
    await client.post(f"/api/rooms/{rid}/photos", files=files)
    await client.post(f"/api/rooms/{rid}/update", json={"eich_referenz_cm": 90})
    await client.post(f"/api/rooms/{rid}/analyze")

    # KI-Layout-Vorschlag
    r = await client.post(f"/api/rooms/{rid}/layout/suggest", json={"ziel": "max Stauraum"})
    assert r.status_code == 200
    s = r.json()
    assert s["layout_id"]
    assert len(s["layout"]) >= 1
    assert s["neue_moebel"]  # neues Möbel vorgeschlagen

    # Bewertung
    r = await client.post(f"/api/layouts/{s['layout_id']}/evaluate", json={"ziel": "max Stauraum"})
    assert r.status_code == 200
    b = r.json()["bewertung"]
    assert 0 <= b["funktionalitaet"] <= 100
    assert 0 <= b["gesamt"] <= 100
    assert b["gesamt"] == 82.0


async def test_analyze_requires_photo(client):
    r = await client.post("/api/rooms", json={"name": "OhneFoto"})
    rid = r.json()["id"]
    r = await client.post(f"/api/rooms/{rid}/analyze")
    assert r.status_code == 400  # keine Fotos
    # Klare Meldung muss im Client-erwarteten error.message-Format ankommen
    assert "Fotos" in r.json()["error"]["message"]


async def test_analyze_requires_eich(client):
    r = await client.post("/api/rooms", json={"name": "OhneEich"})
    rid = r.json()["id"]
    files = {"file": ("a.jpg", io.BytesIO(b"\xff\xd8fake"), "image/jpeg")}
    await client.post(f"/api/rooms/{rid}/photos", files=files)
    r = await client.post(f"/api/rooms/{rid}/analyze")
    assert r.status_code == 400  # Eich-Referenz fehlt
    assert "Eich-Referenz" in r.json()["error"]["message"]
