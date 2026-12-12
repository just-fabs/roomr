"""Fix-Runde 2, Karte A2: RV-S-01, RV-S-02/B-15, RV-K-04/B-16, RV-K-01, RV-K-03.

Die KI ist immer ein Fake. Für RV-S-01 wird nur ``httpx.post`` gefälscht, damit der echte
``vision._call``-Pfad (inkl. ``json.loads``) läuft. Threads werden über Events gesteuert;
jede Wartezeit ist nach oben begrenzt.
"""
import io
import json
import threading

import pytest
from fastapi.testclient import TestClient

WARTE = 5.0

SOFA = {"name": "Sofa", "x": 30.0, "y": 30.0, "breite_cm": 120.0, "tiefe_cm": 80.0}


@pytest.fixture
def c(auth_headers):
    from app.db import init_db
    from app.main import app
    init_db()
    with TestClient(app, headers=auth_headers, raise_server_exceptions=False) as cl:
        yield cl


@pytest.fixture
def neuer_client(auth_headers):
    from app.main import app
    return lambda: TestClient(app, headers=auth_headers, raise_server_exceptions=False)


def _raum_mit_foto(c, name="Foto"):
    rid = c.post("/api/rooms", json={"name": name}).json()["id"]
    c.post(f"/api/rooms/{rid}/photos", files={"file": ("a.jpg", io.BytesIO(b"\xff\xd8fake"), "image/jpeg")})
    c.post(f"/api/rooms/{rid}/update", json={"eich_referenz_cm": 90})
    return rid


def _fake_ki(objekte, raum=(400.0, 300.0)):
    def f(paths, cm, besch):
        return {"raum": {"breite_cm": raum[0], "tiefe_cm": raum[1]}, "objekte": objekte, "grundriss": {}}
    return f


def _raum(c, rid):
    return c.get(f"/api/rooms/{rid}")


def _namen(c, rid):
    return [o["name"] for o in _raum(c, rid).json()["objekte"]]


def _quelle(oid):
    from app import db
    s = db.SessionLocal()
    try:
        return s.get(db.Object, oid).source
    finally:
        s.close()


# ── RV-S-01: KI-Ausgabe prüfen (echter vision._call, Rohtext) ───────────
class _Antwort:
    def __init__(self, text):
        self._text = text

    def raise_for_status(self):
        pass

    def json(self):
        return {"choices": [{"message": {"content": self._text}}]}


def _roh(monkeypatch, text):
    from app.core import vision
    monkeypatch.setattr(vision.httpx, "post", lambda *a, **k: _Antwort(text))


def _roh_analyse(raum='{"breite_cm": 400, "tiefe_cm": 300}', objekte='[]'):
    return '{"raum": %s, "objekte": %s, "grundriss": {}}' % (raum, objekte)


def test_ki_raum_infinity_502_raum_bleibt_lesbar(c, monkeypatch):
    rid = _raum_mit_foto(c)
    vorher = _raum(c, rid).json()
    _roh(monkeypatch, _roh_analyse(raum='{"breite_cm": Infinity, "tiefe_cm": 300}'))
    r = c.post(f"/api/rooms/{rid}/analyze")
    assert r.status_code == 502, r.text
    assert r.json()["error"]["code"] == "ERR_VISION_RESPONSE"
    nachher = _raum(c, rid)
    assert nachher.status_code == 200
    assert nachher.json()["raum_breite_cm"] == vorher["raum_breite_cm"]
    assert nachher.json()["raum_tiefe_cm"] == vorher["raum_tiefe_cm"]


@pytest.mark.parametrize("konstante", ["NaN", "Infinity", "-Infinity"])
def test_ki_objekt_nan_502_nichts_geschrieben(c, monkeypatch, konstante):
    rid = _raum_mit_foto(c)
    obj = '[{"name": "Sofa", "x": 1, "y": 1, "breite_cm": %s, "tiefe_cm": 80}]' % konstante
    _roh(monkeypatch, _roh_analyse(objekte=obj))
    assert c.post(f"/api/rooms/{rid}/analyze").status_code == 502
    d = _raum(c, rid)
    assert d.status_code == 200
    assert d.json()["objekte"] == []
    assert d.json()["raum_breite_cm"] is None


def test_ki_suggest_nan_im_layout_502(c, monkeypatch):
    rid = _raum_mit_foto(c)
    c.post(f"/api/rooms/{rid}/update", json={"raum_breite_cm": 400, "raum_tiefe_cm": 300})
    _roh(monkeypatch, '{"layout": [{"name": "Sofa", "x": NaN, "y": 1}], "begruendung": "", "neue_moebel": []}')
    r = c.post(f"/api/rooms/{rid}/layout/suggest", json={"ziel": "x"})
    assert r.status_code == 502, r.text
    assert _raum(c, rid).json()["layouts"] == []


def test_ki_evaluate_nan_502(c, monkeypatch):
    rid = _raum_mit_foto(c)
    c.post(f"/api/rooms/{rid}/update", json={"raum_breite_cm": 400, "raum_tiefe_cm": 300})
    _roh(monkeypatch, '{"layout": [], "begruendung": "ok", "neue_moebel": []}')
    lid = c.post(f"/api/rooms/{rid}/layout/suggest", json={"ziel": "x"}).json()["layout_id"]
    _roh(monkeypatch, '{"funktionalitaet": NaN, "aesthetik": 50, "gesamt": 50}')
    assert c.post(f"/api/layouts/{lid}/evaluate", json={"ziel": "x"}).status_code == 502


@pytest.mark.parametrize("breite", ["-5", "20000", "0"])
def test_ki_raummass_ausserhalb_502(c, monkeypatch, breite):
    rid = _raum_mit_foto(c)
    _roh(monkeypatch, _roh_analyse(raum='{"breite_cm": %s, "tiefe_cm": 300}' % breite))
    assert c.post(f"/api/rooms/{rid}/analyze").status_code == 502
    d = _raum(c, rid).json()
    assert d["raum_breite_cm"] is None and d["objekte"] == []


def test_ki_gueltige_antwort_wird_gespeichert(c, monkeypatch):
    """Positivfall (war auch vorher grün)."""
    rid = _raum_mit_foto(c)
    objekt = '[{"name": "Sofa", "x": 30, "y": 30, "breite_cm": 120, "tiefe_cm": 80}]'
    _roh(monkeypatch, _roh_analyse(objekte=objekt))
    assert c.post(f"/api/rooms/{rid}/analyze").status_code == 200
    d = _raum(c, rid).json()
    assert d["raum_breite_cm"] == 400 and d["raum_tiefe_cm"] == 300
    assert [o["name"] for o in d["objekte"]] == ["Sofa"]


# ── RV-S-02 / B-15: Undo einer Drehung ──────────────────────────────────
def _analysiert(c, monkeypatch):
    from app.core import vision
    monkeypatch.setattr(vision, "analyze_room", _fake_ki([dict(SOFA)]))
    rid = _raum_mit_foto(c)
    assert c.post(f"/api/rooms/{rid}/analyze").status_code == 200
    oid = _raum(c, rid).json()["objekte"][0]["id"]
    assert _quelle(oid) == "ai"
    return rid, oid


def _patch(c, rid, oid, **kw):
    r = c.patch(f"/api/rooms/{rid}/objects/{oid}", json=kw)
    assert r.status_code == 200, r.text


def test_drehung_und_undo_lassen_ai_und_kein_doppelobjekt(c, monkeypatch):
    rid, oid = _analysiert(c, monkeypatch)
    _patch(c, rid, oid, rot_deg=15)
    assert _quelle(oid) == "ai"
    _patch(c, rid, oid, x=30, y=30, rot_deg=0)  # Undo: Position und Winkel in einem PATCH
    assert _quelle(oid) == "ai"
    assert c.post(f"/api/rooms/{rid}/analyze").status_code == 200
    assert _namen(c, rid) == ["Sofa"]


def test_ziehen_markiert_manual_und_bleibt_nach_analyse(c, monkeypatch):
    """Rückschritt-Schutz (war auch vorher grün)."""
    rid, oid = _analysiert(c, monkeypatch)
    _patch(c, rid, oid, x=50, y=60)
    assert _quelle(oid) == "manual"
    assert c.post(f"/api/rooms/{rid}/analyze").status_code == 200
    ids = [o["id"] for o in _raum(c, rid).json()["objekte"]]
    assert oid in ids


# ── RV-K-04 / B-16: Surrogate ───────────────────────────────────────────
SURROGAT = b'{"name": "\\ud800"}'
JSON_KOPF = {"Content-Type": "application/json"}


def _ist_422_mit_json(r):
    assert r.status_code == 422, r.text
    assert isinstance(r.json()["detail"], list)


def test_surrogat_raumname_422(c):
    _ist_422_mit_json(c.post("/api/rooms", content=SURROGAT, headers=JSON_KOPF))


def test_surrogat_raum_update_422(c):
    rid = c.post("/api/rooms", json={"name": "R"}).json()["id"]
    _ist_422_mit_json(c.post(f"/api/rooms/{rid}/update", content=SURROGAT, headers=JSON_KOPF))
    assert _raum(c, rid).json()["name"] == "R"


def test_surrogat_objektname_422(c):
    rid = c.post("/api/rooms", json={"name": "R"}).json()["id"]
    body = b'{"name": "\\ud800", "breite_cm": 10, "tiefe_cm": 10}'
    _ist_422_mit_json(c.post(f"/api/rooms/{rid}/objects", content=body, headers=JSON_KOPF))


def test_surrogat_in_ziel_und_kategorie_422(c):
    rid = c.post("/api/rooms", json={"name": "R"}).json()["id"]
    _ist_422_mit_json(c.post("/api/rooms", content=b'{"name": "R", "ziel": "a\\udc00"}', headers=JSON_KOPF))
    body = b'{"name": "S", "kategorie": "\\ud800", "breite_cm": 10, "tiefe_cm": 10}'
    _ist_422_mit_json(c.post(f"/api/rooms/{rid}/objects", content=body, headers=JSON_KOPF))


def test_surrogat_in_fremdem_eingabewert_gibt_422_nie_500(c):
    """Auch ein Surrogat in einem Wert, der aus anderem Grund ungültig ist, darf nicht 500 ergeben."""
    r = c.post("/api/rooms", content=b'{"name": 5, "x": "\\ud800"}', headers=JSON_KOPF)
    _ist_422_mit_json(r)
    r = c.post("/api/rooms", content=b'{"name": "\\ud800\\ud800\\ud800", "ziel": 7}', headers=JSON_KOPF)
    _ist_422_mit_json(r)


def test_umlaute_und_emoji_im_namen_200(c):
    """Positivfall (war auch vorher grün)."""
    name = "Wohnzimmer äöü ß 🛋️ 😀"
    r = c.post("/api/rooms", json={"name": name})
    assert r.status_code == 200, r.text
    assert _raum(c, r.json()["id"]).json()["name"] == name
    # Emoji als JSON-Surrogatpaar ist KEIN einzelnes Surrogat
    r = c.post("/api/rooms", content=b'{"name": "\\ud83d\\ude00"}', headers=JSON_KOPF)
    assert r.status_code == 200 and r.json()["name"] == "😀"


# ── RV-K-01: ID-Wiederverwendung ────────────────────────────────────────
class _Blockierend:
    def __init__(self, objekte, vorher=None):
        self.objekte, self.vorher = objekte, vorher
        self.gestartet = threading.Event()
        self.freigabe = threading.Event()

    def __call__(self, paths, cm, besch):
        self.gestartet.set()
        assert self.freigabe.wait(WARTE * 4)
        if self.vorher:
            self.vorher()
        return {"raum": {"breite_cm": 400.0, "tiefe_cm": 300.0}, "objekte": self.objekte, "grundriss": {}}


def _in_thread(fn):
    erg = {}

    def lauf():
        erg["r"] = fn()
    t = threading.Thread(target=lauf, daemon=True)
    t.start()
    return t, erg


def test_analyse_schreibt_nicht_in_raum_mit_wiederverwendeter_id(c, neuer_client, monkeypatch):
    from app.core import vision
    rid = _raum_mit_foto(c)
    ki = _Blockierend([{"name": "FremdesSofa", "x": 1.0, "y": 1.0, "breite_cm": 50.0, "tiefe_cm": 50.0}])
    monkeypatch.setattr(vision, "analyze_room", ki)
    try:
        ta, ra = _in_thread(lambda: neuer_client().post(f"/api/rooms/{rid}/analyze"))
        assert ki.gestartet.wait(WARTE)
        assert c.delete(f"/api/rooms/{rid}").status_code == 200
        neu = c.post("/api/rooms", json={"name": "Neu"}).json()["id"]
        if neu != rid:
            pytest.skip("SQLite hat die ID nicht wiederverwendet; Szenario nicht herstellbar")
    finally:
        ki.freigabe.set()
    ta.join(WARTE)
    assert not ta.is_alive()
    assert ra["r"].status_code == 404
    d = _raum(c, neu).json()
    assert d["objekte"] == [] and d["raum_breite_cm"] is None and d["raum_tiefe_cm"] is None
    from app.routers import rooms
    assert rid not in rooms._analyzing


# ── RV-K-03: rollback() und expire_all() ────────────────────────────────
def test_phase2_keine_verbindung_ausgecheckt(c, monkeypatch):
    """(a) Während der KI-Phase hält die Analyse keine DB-Verbindung und keine Lese-Transaktion."""
    from app import db
    from app.core import vision
    gesehen = {}
    rid = _raum_mit_foto(c)

    def ki(paths, cm, besch):
        gesehen["ausgecheckt"] = db.engine.pool.checkedout()
        # Schreiben aus einer zweiten Session gelingt (kein offener Lesesnapshot blockiert)
        s = db.SessionLocal()
        try:
            s.get(db.Room, rid).ziel = "von außen"
            s.commit()
            gesehen["schreiben"] = True
        finally:
            s.close()
        return {"raum": {"breite_cm": 400.0, "tiefe_cm": 300.0}, "objekte": [], "grundriss": {}}

    monkeypatch.setattr(vision, "analyze_room", ki)
    assert c.post(f"/api/rooms/{rid}/analyze").status_code == 200
    assert gesehen == {"ausgecheckt": 0, "schreiben": True}


def test_aenderung_waehrend_phase2_wird_in_phase3_gesehen(c, monkeypatch):
    """(b) Maße, die während der KI-Phase manuell gesetzt werden, überschreibt Phase 3 nicht."""
    from app import db
    from app.core import vision
    rid = _raum_mit_foto(c)

    def ki(paths, cm, besch):
        s = db.SessionLocal()
        try:
            r = s.get(db.Room, rid)
            r.raum_breite_cm, r.raum_tiefe_cm, r.raum_maße_manuell = 111.0, 222.0, True
            s.commit()
        finally:
            s.close()
        return {"raum": {"breite_cm": 400.0, "tiefe_cm": 300.0}, "objekte": [], "grundriss": {}}

    monkeypatch.setattr(vision, "analyze_room", ki)
    assert c.post(f"/api/rooms/{rid}/analyze").status_code == 200
    d = _raum(c, rid).json()
    assert (d["raum_breite_cm"], d["raum_tiefe_cm"]) == (111.0, 222.0)
