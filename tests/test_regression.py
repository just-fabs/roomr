"""Regressiontests für die ox-alpha-Code-Review-Fixes (Bug 1-6).

Deckt ab:
- Bug1: Upload-DoS — Riesen-Body wird per Content-Length/Chunking abgewiesen, kein 500.
- Bug2: KI-Ausgabe-Validierung — String-Maße koerzieren, kaputte Objekte -> 502 statt 500.
- Bug2/4: evaluate mit orphaned Layout -> 404 statt 500, Scores validiert.
- Bug6: list_rooms mit selectinload liefert layout_count korrekt.

Nutzt gemockte Vision (kein echter Cloud-Key), gleiches Muster wie test_flow.py.
"""
import io
import json

import httpx
import pytest
from pydantic import ValidationError


def _fake_analyze(image_paths, eich_cm, eich_besch):
    return {
        "raum": {"breite_cm": 450.0, "tiefe_cm": 300.0},
        "objekte": [
            {"name": "Sofa", "kategorie": "Sitzmöbel", "x": 30.0, "y": 30.0, "breite_cm": 120.0, "tiefe_cm": 120.0, "hoehe_cm": 90.0},
        ],
        "grundriss": {"waende": [], "tueren": [], "fenster": []},
    }


def _fake_suggest(bw, th, objekte, ziel):
    return {
        "layout": [{"name": "Sofa", "x": 0.0, "y": 0.0, "breite_cm": 120.0, "tiefe_cm": 120.0, "rot_deg": 0.0}],
        "begruendung": "OK", "neue_moebel": [],
    }


def _fake_evaluate(bw, th, layout, ziel):
    return {"funktionalitaet": 85, "aesthetik": 78, "gesamt": 82, "kommentar": "gut", "tipps": []}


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


async def _make_ready_room(client):
    """Raum + Foto + Eich, bereit für analyze (Bug2-Tests)."""
    r = await client.post("/api/rooms", json={"name": "Regression"})
    rid = r.json()["id"]
    files = {"file": ("a.jpg", io.BytesIO(b"\xff\xd8fake"), "image/jpeg")}
    await client.post(f"/api/rooms/{rid}/photos", files=files)
    await client.post(f"/api/rooms/{rid}/update", json={"eich_referenz_cm": 90})
    return rid


# ── Bug1: Upload-DoS ───────────────────────────────────────────────
async def test_upload_huge_file_rejected(client):
    """Multi-MB-Body über dem Limit -> 400 (kein komplettes Einlesen in RAM)."""
    r = await client.post("/api/rooms", json={"name": "BigUpload"})
    rid = r.json()["id"]
    big = b"\xff\xd8" + b"\x00" * (11 * 1024 * 1024)  # 11 MB
    files = {"file": ("big.jpg", io.BytesIO(big), "image/jpeg")}
    r = await client.post(f"/api/rooms/{rid}/photos", files=files)
    assert r.status_code == 400
    assert "zu groß" in r.json()["error"]["message"]


async def test_upload_valid_still_works(client):
    """Kleines valides Bild weiterhin akzeptiert (Regression-Gegenprobe)."""
    r = await client.post("/api/rooms", json={"name": "KleinUpload"})
    rid = r.json()["id"]
    files = {"file": ("a.jpg", io.BytesIO(b"\xff\xd8fake"), "image/jpeg")}
    r = await client.post(f"/api/rooms/{rid}/photos", files=files)
    assert r.status_code == 200


# ── Bug2: KI-Ausgabe-Validierung ───────────────────────────────────
async def test_ai_string_dims_coerced_to_float(client, monkeypatch):
    """KI liefert x/breite_cm als String -> wird zu float koerziert, kein 500."""
    from app.core import vision
    monkeypatch.setattr(vision, "analyze_room",
                        lambda *a, **k: {"raum": {}, "objekte": [
                            {"name": "Tisch", "x": "180", "y": "10", "breite_cm": "90", "tiefe_cm": "90", "hoehe_cm": None}
                        ], "grundriss": {}})
    rid = await _make_ready_room(client)
    r = await client.post(f"/api/rooms/{rid}/analyze")
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True
    assert body["objekte"][0]["x"] == 180.0  # koerziert


async def test_ai_garbage_objects_returns_502(client, monkeypatch):
    """KI liefert Objektliste mit Nicht-Dict-Element -> 502 statt 500."""
    from app.core import vision
    monkeypatch.setattr(vision, "analyze_room",
                        lambda *a, **k: {"raum": {}, "objekte": ["sofa"], "grundriss": {}})
    rid = await _make_ready_room(client)
    r = await client.post(f"/api/rooms/{rid}/analyze")
    assert r.status_code == 502
    assert "ungültige Objekte" in r.json()["error"]["message"]


async def test_ai_bad_layout_returns_502(client, monkeypatch):
    """suggest: Layout mit kaputten Einträgen -> 502 statt 500."""
    from app.core import vision
    monkeypatch.setattr(vision, "suggest_layout",
                        lambda *a, **k: {"layout": [{"name": "x", "x": "abc", "y": 0, "breite_cm": 5, "tiefe_cm": 5}],
                                         "begruendung": "", "neue_moebel": []})
    rid = await _make_ready_room(client)
    await client.post(f"/api/rooms/{rid}/analyze")
    r = await client.post(f"/api/rooms/{rid}/layout/suggest", json={"ziel": "x"})
    assert r.status_code == 502
    assert "ungültiges Layout" in r.json()["error"]["message"]


# ── Bug4: evaluate orphaned Layout -> 404 ──────────────────────────
async def test_evaluate_missing_room_returns_404(client):
    """Layout, dessen Raum fehlt -> 404 statt AttributeError/500."""
    from app.db import SessionLocal
    rid = await _make_ready_room(client)
    await client.post(f"/api/rooms/{rid}/analyze")
    s = await client.post(f"/api/rooms/{rid}/layout/suggest", json={"ziel": "x"})
    layout_id = s.json()["layout_id"]

    # Raum hart löschen (macht Layout zum Orphan — FK-Enforcement umgehen wie Altbestand)
    db = SessionLocal()
    try:
        from sqlalchemy import text
        db.execute(text("PRAGMA foreign_keys=OFF"))
        db.execute(text("DELETE FROM rooms WHERE id = :rid"), {"rid": rid})
        db.commit()
    finally:
        db.close()

    r = await client.post(f"/api/layouts/{layout_id}/evaluate", json={"ziel": "x"})
    assert r.status_code == 404
    assert "Raum des Layouts" in r.json()["error"]["message"]


# ── Bug6: list_rooms layout_count ──────────────────────────────────
async def test_list_rooms_layout_count(client):
    """list_rooms (selectinload) liefert layout_count korrekt ohne Lazy-Load-Fehler."""
    rid = await _make_ready_room(client)
    await client.post(f"/api/rooms/{rid}/analyze")
    s = await client.post(f"/api/rooms/{rid}/layout/suggest", json={"ziel": "x"})
    assert s.status_code == 200
    r = await client.get("/api/rooms")
    assert r.status_code == 200
    mine = [x for x in r.json() if x["id"] == rid][0]
    assert mine["layout_count"] >= 1


# ── Fable-Audit-Fixes (Pre-APK-09 Bug-Hunt) ───────────────────────


async def test_negative_object_dims_rejected(client):
    """Negative Objektmaße -> 422 (S7-Filter), stapeln nicht mehr aufeinander."""
    r = await client.post("/api/rooms", json={"name": "NegMaße"})
    rid = r.json()["id"]
    r = await client.post(f"/api/rooms/{rid}/objects", json={"name": "Regal", "breite_cm": -50, "tiefe_cm": 30})
    assert r.status_code == 422


def test_nan_rot_deg_rejected_by_pydantic():
    """NaN/Infinity rot_deg: Pydantic `allow_inf_nan=False` (Fix #15) lehnt Non-Finite ab.

    Ohne den Guard würde object in _clamp_to_room round(NaN) -> ValueError -> 500. Der Guard
    stellt sicher, dass der 500-Pfad nie erreicht wird. (FastAPI-Roundtrip mit NaN crasht in
    Starlettes nativen ValidationError-Handler selbst — Framework-Edge, nicht Roomr-Code. Die
    App sendet nie NaN, da JSON.stringify(NaN)===null.)"""
    from app.routers.rooms import ObjectUpdate
    with pytest.raises(ValidationError):
        ObjectUpdate(rot_deg=float("nan"))


async def test_eich_referenz_can_be_cleared(client):
    """Eich-Referenz explizit auf null löscbar (exclude_unset) statt ignoriert zu bleiben."""
    rid = await _make_ready_room(client)
    g = await client.get(f"/api/rooms/{rid}")
    assert g.json()["eich_referenz_cm"] == 90.0
    r = await client.post(f"/api/rooms/{rid}/update", json={"eich_referenz_cm": None})
    assert r.status_code == 200
    g = await client.get(f"/api/rooms/{rid}")
    assert g.json()["eich_referenz_cm"] is None


async def test_call_empty_content_raises(monkeypatch):
    """KI liefert content=null (reines Reasoning) -> JSONDecodeError (-> Handler macht 502), kein TypeError/500."""
    from app.core import vision
    def _fake_post(*a, **k):
        class _R:
            def raise_for_status(self):
                pass
            def json(self):
                return {"choices": [{"message": {"content": None}}]}
        return _R()
    monkeypatch.setattr(vision.httpx, "post", _fake_post)
    with pytest.raises(json.JSONDecodeError):
        vision._call([{"role": "user", "content": "x"}], vision._TEXT_MODEL)


async def test_call_top_level_array_raises(monkeypatch):
    """KI liefert JSON-Array (nicht dict) -> JSONDecodeError statt AttributeError/500."""
    from app.core import vision
    def _fake_post(*a, **k):
        class _R:
            def raise_for_status(self):
                pass
            def json(self):
                return {"choices": [{"message": {"content": '[]'}}]}
        return _R()
    monkeypatch.setattr(vision.httpx, "post", _fake_post)
    with pytest.raises(json.JSONDecodeError):
        vision._call([{"role": "user", "content": "x"}], vision._TEXT_MODEL)


async def test_call_missing_choices_raises(monkeypatch):
    """200er-Fehlerbody ohne choices -> JSONDecodeError (502), nicht KeyError/500."""
    from app.core import vision
    def _fake_post(*a, **k):
        class _R:
            def raise_for_status(self):
                pass
            def json(self):
                return {"error": {"message": "overloaded"}}
        return _R()
    monkeypatch.setattr(vision.httpx, "post", _fake_post)
    with pytest.raises(json.JSONDecodeError):
        vision._call([{"role": "user", "content": "x"}], vision._TEXT_MODEL)