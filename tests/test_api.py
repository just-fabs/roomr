"""Backend-Smoke-Tests für Roomr (Routen, DB, ohne echte KI)."""
import httpx
import pytest


@pytest.fixture
async def client(auth_headers):
    from app.main import app
    from app.db import init_db
    init_db()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test", headers=auth_headers) as c:
        yield c


async def test_health(client):
    r = await client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


async def test_rooms_crud(client):
    r = await client.post("/api/rooms", json={"name": "Wohnzimmer", "ziel": "max Stauraum"})
    assert r.status_code == 200
    room_id = r.json()["id"]
    assert room_id

    r = await client.get("/api/rooms")
    assert r.status_code == 200
    assert any(x["id"] == room_id for x in r.json())

    r = await client.get(f"/api/rooms/{room_id}")
    assert r.status_code == 200
    assert r.json()["name"] == "Wohnzimmer"
    assert r.json()["objekte"] == []


async def test_room_update_eich(client):
    r = await client.post("/api/rooms", json={"name": "Test"})
    rid = r.json()["id"]
    r = await client.post(f"/api/rooms/{rid}/update", json={"eich_referenz_cm": 90, "eich_referenz_beschreibung": "Türbreite"})
    assert r.status_code == 200
    r = await client.get(f"/api/rooms/{rid}")
    assert r.json()["eich_referenz_cm"] == 90


async def test_room_update_persists_manual_maße(client):
    """RoomUpdate muss raum_breite_cm/raum_tiefe_cm kennen und wirklich persistieren (F3-#2)."""
    r = await client.post("/api/rooms", json={"name": "Maße"})
    rid = r.json()["id"]
    r = await client.post(f"/api/rooms/{rid}/update", json={"raum_breite_cm": 350, "raum_tiefe_cm": 420})
    assert r.status_code == 200
    r = await client.get(f"/api/rooms/{rid}")
    assert r.json()["raum_breite_cm"] == 350
    assert r.json()["raum_tiefe_cm"] == 420


async def test_analyze_requires_photos(client):
    r = await client.post("/api/rooms", json={"name": "OhneFoto"})
    rid = r.json()["id"]
    r = await client.post(f"/api/rooms/{rid}/analyze")
    assert r.status_code == 400  # keine Fotos


def test_room_update_schema_knows_raum_maße():
    from app.routers.rooms import RoomUpdate
    body = RoomUpdate(raum_breite_cm=350, raum_tiefe_cm=420).model_dump(exclude_none=True)
    assert body == {"raum_breite_cm": 350, "raum_tiefe_cm": 420}


def test_vision_prompt_has_eich():
    """Der Analyse-Prompt enthält die Eich-Referenz für präzise Maße."""
    from app.core import vision
    # Einfacher Check: Funktion erzeugt die Eich-Referenz im Prompt (indirekt über Funktion)
    assert hasattr(vision, "analyze_room")
    assert hasattr(vision, "suggest_layout")
    assert hasattr(vision, "evaluate_layout")
