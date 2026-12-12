"""Tests für neue Roomr-Funktionen: Löschen, manuelle Objekte, suggest-Herleitung."""
import io

import httpx
import pytest


@pytest.fixture(autouse=True)
def _vision_zuruecksetzen():
    """Die Tests setzen vision.* per Zuweisung; ohne Rücksetzen laufen spätere Tests gegen den Fake."""
    from app.core import vision
    orig = {n: getattr(vision, n) for n in ("analyze_room", "suggest_layout", "evaluate_layout")}
    yield
    for n, f in orig.items():
        setattr(vision, n, f)


@pytest.fixture
async def client(auth_headers):
    from app.main import app
    from app.db import init_db
    init_db()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test", headers=auth_headers) as c:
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
    files = {"file": ("a.jpg", io.BytesIO(b"\xff\xd8fake"), "image/jpeg")}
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
async def isolated_client(tmp_path, monkeypatch, auth_headers):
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
    async with httpx.AsyncClient(transport=transport, base_url="http://test", headers=auth_headers) as c:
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
    files = {"file": ("a.jpg", io.BytesIO(b"\xff\xd8fake"), "image/jpeg")}
    await isolated_client.post(f"/api/rooms/{rid}/photos", files=files)
    r = await isolated_client.delete("/api/rooms")
    assert r.json()["deleted"] == 1
    assert (await isolated_client.get(f"/api/rooms/{rid}")).status_code == 404


# ── PATCH /objects/{id} (Drag-Persistenz) ─────────────────────────────
async def test_update_object_patch_persists(client):
    rid = await _mk_room(client, "PatchTest")
    r = await client.post(f"/api/rooms/{rid}/objects", json={"name": "Stuhl", "breite_cm": 50, "tiefe_cm": 50})
    oid = r.json()["id"]
    r = await client.patch(f"/api/rooms/{rid}/objects/{oid}", json={"x": 42, "y": 17, "rot_deg": 90})
    assert r.status_code == 200
    body = r.json()
    assert body["x"] == 42 and body["y"] == 17 and body["rot_deg"] == 90
    g = await client.get(f"/api/rooms/{rid}")
    obj = next(o for o in g.json()["objekte"] if o["id"] == oid)
    assert obj["x"] == 42 and obj["y"] == 17 and obj["rot_deg"] == 90


async def test_update_object_404(client):
    rid = await _mk_room(client, "Patch404")
    r = await client.patch(f"/api/rooms/{rid}/objects/999999", json={"x": 1})
    assert r.status_code == 404


async def test_update_object_clamps_to_room(client):
    from app.core import vision
    def _fake_analyze(paths, cm, besch):
        return {"raum": {"breite_cm": 200.0, "tiefe_cm": 150.0}, "objekte": [], "grundriss": {}}
    vision.analyze_room = _fake_analyze  # type: ignore

    rid = await _mk_room(client, "PatchClamp")
    files = {"file": ("a.jpg", io.BytesIO(b"\xff\xd8fake"), "image/jpeg")}
    await client.post(f"/api/rooms/{rid}/photos", files=files)
    await client.post(f"/api/rooms/{rid}/update", json={"eich_referenz_cm": 90})
    await client.post(f"/api/rooms/{rid}/analyze")

    r = await client.post(f"/api/rooms/{rid}/objects", json={"name": "Schrank", "breite_cm": 60, "tiefe_cm": 40})
    oid = r.json()["id"]
    r = await client.patch(f"/api/rooms/{rid}/objects/{oid}", json={"x": 9999, "y": -50})
    assert r.status_code == 200
    body = r.json()
    assert body["x"] == 140.0  # 200 - 60 (Breite)
    assert body["y"] == 0.0    # negativ -> geklemmt auf 0


async def test_update_object_clamps_to_room_rotated(client):
    """Bei 90°-Rotation ist die Bounding-Box gedreht -> Clamp muss Breite/Tiefe tauschen."""
    from app.core import vision
    def _fake_analyze(paths, cm, besch):
        return {"raum": {"breite_cm": 200.0, "tiefe_cm": 150.0}, "objekte": [], "grundriss": {}}
    vision.analyze_room = _fake_analyze  # type: ignore

    rid = await _mk_room(client, "PatchClampRot")
    files = {"file": ("a.jpg", io.BytesIO(b"\xff\xd8fake"), "image/jpeg")}
    await client.post(f"/api/rooms/{rid}/photos", files=files)
    await client.post(f"/api/rooms/{rid}/update", json={"eich_referenz_cm": 90})
    await client.post(f"/api/rooms/{rid}/analyze")

    r = await client.post(f"/api/rooms/{rid}/objects", json={"name": "Schrank", "breite_cm": 60, "tiefe_cm": 40})
    oid = r.json()["id"]
    # 90° gedreht: die effektive Breite ist jetzt 40 (Tiefe), nicht 60
    r = await client.patch(f"/api/rooms/{rid}/objects/{oid}", json={"x": 9999, "y": 0, "rot_deg": 90})
    assert r.status_code == 200
    assert r.json()["x"] == 150.0  # E8: Hüllrechteck 40x60 um die Mitte; x+30+20 <= 200


async def test_analyze_allowed_without_eich_when_manual_maße_set(client):
    """Eich-Pflicht entschärft: manuelle Raum-Maße reichen aus, kein hartes 400."""
    from app.core import vision
    def _fake_analyze(paths, cm, besch):
        return {"raum": {}, "objekte": [{"name": "Stuhl", "kategorie": "", "x": 0, "y": 0, "breite_cm": 50, "tiefe_cm": 50}], "grundriss": {}}
    vision.analyze_room = _fake_analyze  # type: ignore

    rid = await _mk_room(client, "OhneEich")
    files = {"file": ("a.jpg", io.BytesIO(b"\xff\xd8fake"), "image/jpeg")}
    await client.post(f"/api/rooms/{rid}/photos", files=files)
    await client.post(f"/api/rooms/{rid}/update", json={"raum_breite_cm": 300, "raum_tiefe_cm": 250})

    r = await client.post(f"/api/rooms/{rid}/analyze")
    assert r.status_code == 200


async def test_analyze_preserves_manual_maße_when_ai_returns_no_raum(client):
    """analyze darf manuell gesetzte Maße nicht auf None zurücksetzen, wenn die KI keinen raum-Block liefert."""
    from app.core import vision
    def _fake_analyze(paths, cm, besch):
        return {"raum": {}, "objekte": [], "grundriss": {}}
    vision.analyze_room = _fake_analyze  # type: ignore

    rid = await _mk_room(client, "MaßeBleiben")
    files = {"file": ("a.jpg", io.BytesIO(b"\xff\xd8fake"), "image/jpeg")}
    await client.post(f"/api/rooms/{rid}/photos", files=files)
    await client.post(f"/api/rooms/{rid}/update", json={"raum_breite_cm": 300, "raum_tiefe_cm": 250})

    r = await client.post(f"/api/rooms/{rid}/analyze")
    assert r.status_code == 200
    g = await client.get(f"/api/rooms/{rid}")
    assert g.json()["raum_breite_cm"] == 300
    assert g.json()["raum_tiefe_cm"] == 250


# ── _first_free_position (kein Stapel bei (0,0), keine Überlappung) ───
def test_first_free_position_first_object_at_origin():
    from app.routers.rooms import _first_free_position
    assert _first_free_position([], 100, 100, 400, 400) == (0.0, 0.0)


def test_first_free_position_multiple_manual_objects_no_overlap():
    from app.routers.rooms import _first_free_position, _overlaps

    class Obj:
        def __init__(self, x, y, w, h):
            self.x, self.y, self.breite_cm, self.tiefe_cm = x, y, w, h

    placed: list = []
    for _ in range(5):
        x, y = _first_free_position(placed, 80, 80, 400, 400)
        assert not _overlaps(placed, x, y, 80, 80)
        placed.append(Obj(x, y, 80, 80))
    # nicht alle Objekte am selben Punkt gestapelt
    coords = {(o.x, o.y) for o in placed}
    assert len(coords) == 5


# ── Re-Analyse verwirft manuelle Objekte NICHT mehr ────────────────────
async def test_reanalyze_preserves_manual_objects(client):
    from app.core import vision
    def _fake_analyze(paths, cm, besch):
        return {
            "raum": {"breite_cm": 300.0, "tiefe_cm": 300.0},
            "objekte": [{"name": "Sofa", "kategorie": "", "x": 0, "y": 0, "breite_cm": 100, "tiefe_cm": 100}],
            "grundriss": {},
        }
    vision.analyze_room = _fake_analyze  # type: ignore

    rid = await _mk_room(client, "ManualPreserve")
    await client.post(f"/api/rooms/{rid}/objects", json={"name": "EigenerSchrank", "breite_cm": 60, "tiefe_cm": 40})
    files = {"file": ("a.jpg", io.BytesIO(b"\xff\xd8fake"), "image/jpeg")}
    await client.post(f"/api/rooms/{rid}/photos", files=files)
    await client.post(f"/api/rooms/{rid}/update", json={"eich_referenz_cm": 90})

    await client.post(f"/api/rooms/{rid}/analyze")
    g = await client.get(f"/api/rooms/{rid}")
    names = [o["name"] for o in g.json()["objekte"]]
    assert "EigenerSchrank" in names
    assert "Sofa" in names

    # Zweite Re-Analyse: KI-Objekt bleibt einmalig, manuelles Objekt bleibt erhalten
    await client.post(f"/api/rooms/{rid}/analyze")
    g = await client.get(f"/api/rooms/{rid}")
    names2 = [o["name"] for o in g.json()["objekte"]]
    assert names2.count("Sofa") == 1
    assert names2.count("EigenerSchrank") == 1


# ── Drag eines KI-Objekts markiert es als manuell (Re-Analyse löscht es nicht) ─
async def test_patch_ai_object_flips_source_to_manual(client):
    from app.core import vision
    def _fake_analyze(paths, cm, besch):
        return {
            "raum": {"breite_cm": 300.0, "tiefe_cm": 300.0},
            "objekte": [{"name": "Sofa", "kategorie": "", "x": 0, "y": 0, "breite_cm": 100, "tiefe_cm": 100}],
            "grundriss": {},
        }
    vision.analyze_room = _fake_analyze  # type: ignore

    rid = await _mk_room(client, "DragPreserve")
    files = {"file": ("a.jpg", io.BytesIO(b"\xff\xd8fake"), "image/jpeg")}
    await client.post(f"/api/rooms/{rid}/photos", files=files)
    await client.post(f"/api/rooms/{rid}/update", json={"eich_referenz_cm": 90})
    await client.post(f"/api/rooms/{rid}/analyze")

    g = await client.get(f"/api/rooms/{rid}")
    sofa_id = next(o["id"] for o in g.json()["objekte"] if o["name"] == "Sofa")

    # Nutzer verschiebt das KI-Objekt per Drag
    await client.patch(f"/api/rooms/{rid}/objects/{sofa_id}", json={"x": 50, "y": 50})

    # Re-Analyse würde 'ai'-Objekte löschen — das verschobene Sofa bleibt erhalten
    await client.post(f"/api/rooms/{rid}/analyze")
    g = await client.get(f"/api/rooms/{rid}")
    objs = g.json()["objekte"]
    assert any(o["id"] == sofa_id and o["x"] == 50 and o["y"] == 50 for o in objs)


async def test_patch_rotation_only_keeps_ai_source(client):
    """Reine Rotation (ohne x/y) löst KEINEN source-Wechsel aus — Re-Analyse ersetzt weiter."""
    from app.core import vision
    def _fake_analyze(paths, cm, besch):
        return {
            "raum": {"breite_cm": 300.0, "tiefe_cm": 300.0},
            "objekte": [{"name": "Sofa", "kategorie": "", "x": 0, "y": 0, "breite_cm": 100, "tiefe_cm": 100}],
            "grundriss": {},
        }
    vision.analyze_room = _fake_analyze  # type: ignore

    rid = await _mk_room(client, "RotOnly")
    files = {"file": ("a.jpg", io.BytesIO(b"\xff\xd8fake"), "image/jpeg")}
    await client.post(f"/api/rooms/{rid}/photos", files=files)
    await client.post(f"/api/rooms/{rid}/update", json={"eich_referenz_cm": 90})
    await client.post(f"/api/rooms/{rid}/analyze")

    g = await client.get(f"/api/rooms/{rid}")
    sofa_id = next(o["id"] for o in g.json()["objekte"] if o["name"] == "Sofa")
    await client.patch(f"/api/rooms/{rid}/objects/{sofa_id}", json={"rot_deg": 90})

    await client.post(f"/api/rooms/{rid}/analyze")
    g = await client.get(f"/api/rooms/{rid}")
    objs = g.json()["objekte"]
    # Objekt wurde durch die Re-Analyse ersetzt -> alte id existiert nicht mehr,
    # aber ein neues 'Sofa' mit Standard-Rotation (0) ist da.
    assert not any(o["id"] == sofa_id for o in objs)
    assert any(o["name"] == "Sofa" for o in objs)


# ── /uploads: nur Bilddateien ausgeliefert ─────────────────────────────
async def test_uploads_serves_uploaded_image(client):
    rid = await _mk_room(client, "UploadServe")
    files = {"file": ("a.jpg", io.BytesIO(b"\xff\xd8fakejpegbytes"), "image/jpeg")}
    r = await client.post(f"/api/rooms/{rid}/photos", files=files)
    url = r.json()["url"]
    resp = await client.get(url)
    assert resp.status_code == 200
    assert resp.content == b"\xff\xd8fakejpegbytes"


async def test_uploads_rejects_disallowed_extension(client):
    resp = await client.get("/uploads/../app/main.py")
    assert resp.status_code == 404
    resp = await client.get("/uploads/irgendwas.exe")
    assert resp.status_code == 404


# ── S1: /uploads verlangt ein gültiges JWT (Header ODER Query-Param) ──
async def test_uploads_rejects_without_token(client):
    rid = await _mk_room(client, "UploadNoToken")
    files = {"file": ("a.jpg", io.BytesIO(b"\xff\xd8fake"), "image/jpeg")}
    r = await client.post(f"/api/rooms/{rid}/photos", files=files)
    url = r.json()["url"]

    from app.main import app
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as raw:
        resp = await raw.get(url)  # kein Authorization-Header
        assert resp.status_code == 401


async def test_uploads_accepts_token_as_query_param(client, auth_headers):
    """<Image>/React Native kann keinen Authorization-Header mitschicken -> Token per Query-Param."""
    rid = await _mk_room(client, "UploadQueryToken")
    files = {"file": ("a.jpg", io.BytesIO(b"\xff\xd8fake"), "image/jpeg")}
    r = await client.post(f"/api/rooms/{rid}/photos", files=files)
    url = r.json()["url"]
    token = auth_headers["Authorization"].removeprefix("Bearer ")

    from app.main import app
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as raw:
        resp = await raw.get(f"{url}?token={token}")
        assert resp.status_code == 200


# ── S4: Upload-Validierung (Magic-Bytes + Größenlimit) ─────────────────
async def test_upload_rejects_non_image_content(client):
    rid = await _mk_room(client, "UploadBadMagic")
    files = {"file": ("evil.jpg", io.BytesIO(b"#!/bin/sh\necho pwned"), "image/jpeg")}
    r = await client.post(f"/api/rooms/{rid}/photos", files=files)
    assert r.status_code == 400


async def test_upload_rejects_oversized_file(client):
    from app.core.uploads import MAX_UPLOAD_BYTES
    rid = await _mk_room(client, "UploadTooBig")
    too_big = b"\xff\xd8" + b"0" * MAX_UPLOAD_BYTES
    files = {"file": ("big.jpg", io.BytesIO(too_big), "image/jpeg")}
    r = await client.post(f"/api/rooms/{rid}/photos", files=files)
    assert r.status_code == 400


async def test_upload_accepts_heic(client):
    """HEIC/HEIF (modernes Android-Kameraformat) wird akzeptiert statt 400 'Ungültiges Bildformat'."""
    from app.core.uploads import sniff_image_ext
    # syntaktisch gültiges HEIC-File-Format: size + 'ftyp' + 'heic'/'mif1'-Brand
    heic = b"\x00\x00\x00\x18ftypheic\x00\x00\x00\x00heicmif1" + b"\x00" * 64
    assert sniff_image_ext(heic) == ".heic"
    # AVIF/primär mif1 -> .heif
    avif = b"\x00\x00\x00\x18ftypmif1\x00\x00\x00\x00miaf" + b"\x00" * 64
    assert sniff_image_ext(avif) == ".heif"

    # Header stimmt, Bilddaten sind Müll -> klares 400 statt 500 aus dem Decoder
    rid = await _mk_room(client, "UploadHeic")
    files = {"file": ("photo.heic", io.BytesIO(heic), "image/heic")}
    r = await client.post(f"/api/rooms/{rid}/photos", files=files)
    assert r.status_code == 400
    assert "konvertiert" in r.json()["error"]["message"]


def _real_heic(size=(64, 48)) -> bytes:
    import pillow_heif
    from PIL import Image
    pillow_heif.register_heif_opener()
    buf = io.BytesIO()
    Image.new("RGB", size, (200, 30, 30)).save(buf, format="HEIF", quality=50)
    return buf.getvalue()


async def test_upload_converts_heic_to_jpeg(client):
    """Echtes HEIC wird serverseitig zu JPEG konvertiert — sonst zeigt das mobile <Image> nichts an."""
    from app.core.uploads import sniff_image_ext
    heic = _real_heic()
    assert sniff_image_ext(heic) == ".heic"

    rid = await _mk_room(client, "UploadHeicKonvert")
    files = {"file": ("photo.heic", io.BytesIO(heic), "image/heic")}
    r = await client.post(f"/api/rooms/{rid}/photos", files=files)
    assert r.status_code == 200
    url = r.json()["url"]
    assert url.endswith(".jpg")
    # ausgeliefert wird echtes JPEG (SOI-Marker), keine HEIC-Bytes
    served = await client.get(url)
    assert served.status_code == 200
    assert served.content.startswith(b"\xff\xd8")


# ── F1: analyze() darf manuell gesetzte Maße nicht mit KI-Werten überschreiben ─
async def test_analyze_does_not_overwrite_manual_maße_with_ai_values(client):
    from app.core import vision
    def _fake_analyze(paths, cm, besch):
        return {"raum": {"breite_cm": 999.0, "tiefe_cm": 888.0}, "objekte": [], "grundriss": {}}
    vision.analyze_room = _fake_analyze  # type: ignore

    rid = await _mk_room(client, "ManuelleMaßeGeschützt")
    files = {"file": ("a.jpg", io.BytesIO(b"\xff\xd8fake"), "image/jpeg")}
    await client.post(f"/api/rooms/{rid}/photos", files=files)
    await client.post(f"/api/rooms/{rid}/update", json={"raum_breite_cm": 300, "raum_tiefe_cm": 250})

    r = await client.post(f"/api/rooms/{rid}/analyze")
    assert r.status_code == 200
    g = await client.get(f"/api/rooms/{rid}")
    assert g.json()["raum_breite_cm"] == 300
    assert g.json()["raum_tiefe_cm"] == 250


# ── F2: Raum-Lock serialisiert analyze() und update_object() ──────────
def test_room_lock_serializes_concurrent_access():
    import threading
    import time as _time
    from app.routers.rooms import _room_lock

    events: list[str] = []

    def worker():
        with _room_lock(424242):
            events.append("in")
            _time.sleep(0.05)
            events.append("out")

    t1 = threading.Thread(target=worker)
    t2 = threading.Thread(target=worker)
    t1.start()
    _time.sleep(0.01)
    t2.start()
    t1.join()
    t2.join()
    assert events == ["in", "out", "in", "out"]