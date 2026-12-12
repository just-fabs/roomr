"""B-08 / B-09 (Server): Clamping für jeden Drehwinkel (E8/E9) und Raum-Lock nicht über den KI-Aufruf (E10).

Die KI ist immer ein Fake. Threads werden über Events gesteuert, nicht über Stoppuhren;
jede Wartezeit ist nach oben begrenzt, damit ein Fehler rot wird statt zu hängen.
"""
import io
import math
import threading

import pytest
from fastapi.testclient import TestClient

WARTE = 5.0  # Obergrenze in Sekunden, nur damit ein Fehler nicht endlos hängt


@pytest.fixture
def c(auth_headers):
    from app.db import init_db
    from app.main import app
    init_db()
    with TestClient(app, headers=auth_headers, raise_server_exceptions=False) as cl:
        yield cl


@pytest.fixture
def neuer_client(auth_headers):
    """Eigener Client je Thread (ein TestClient ist nicht für parallele Nutzung gedacht)."""
    from app.main import app
    return lambda: TestClient(app, headers=auth_headers, raise_server_exceptions=False)


def _raum(c, breite=None, tiefe=None, name="R"):
    rid = c.post("/api/rooms", json={"name": name}).json()["id"]
    if breite:
        c.post(f"/api/rooms/{rid}/update", json={"raum_breite_cm": breite, "raum_tiefe_cm": tiefe})
    return rid


def _objekt(c, rid, w, h):
    return c.post(f"/api/rooms/{rid}/objects", json={"name": "Brett", "breite_cm": w, "tiefe_cm": h}).json()["id"]


def _patch(c, rid, oid, **kw):
    r = c.patch(f"/api/rooms/{rid}/objects/{oid}", json=kw)
    assert r.status_code == 200, r.text
    return r.json()


# ── E8: Clamping ────────────────────────────────────────────────────────
@pytest.mark.parametrize("rot, x, y", [(0, 100, 260), (45, 129.8, 159.8), (90, 230, 130)])
def test_clamp_rechenbeispiele(c, rot, x, y):
    rid = _raum(c, 400, 300)
    oid = _objekt(c, rid, 300, 40)
    r = _patch(c, rid, oid, x=9999, y=9999, rot_deg=rot)
    assert r["x"] == pytest.approx(x, abs=0.1)
    assert r["y"] == pytest.approx(y, abs=0.1)


def _huelle(x, y, w, h, rot):
    """Unabhängige Gegenprobe: Ecken des um die Mitte gedrehten Rechtecks."""
    t = math.radians(rot)
    mx, my = x + w / 2, y + h / 2
    ecken = [(dx * w / 2, dy * h / 2) for dx in (-1, 1) for dy in (-1, 1)]
    px = [mx + ex * math.cos(t) - ey * math.sin(t) for ex, ey in ecken]
    py = [my + ex * math.sin(t) + ey * math.cos(t) for ex, ey in ecken]
    return min(px), min(py), max(px), max(py)


@pytest.mark.parametrize("rot", [15, 30, 45, 180, 270])
def test_clamp_haelt_gedrehtes_objekt_im_raum(c, rot):
    rid = _raum(c, 400, 300)
    oid = _objekt(c, rid, 300, 40)
    for ziel in [(9999, 9999), (-9999, -9999)]:
        r = _patch(c, rid, oid, x=ziel[0], y=ziel[1], rot_deg=rot)
        x0, y0, x1, y1 = _huelle(r["x"], r["y"], 300, 40, rot)
        # Hüllrechteck liegt im Raum und berührt die Wand, zu der es geschoben wurde
        assert x0 >= -0.01 and y0 >= -0.01 and x1 <= 400.01 and y1 <= 300.01
        if ziel[0] > 0:
            assert x1 == pytest.approx(400, abs=0.01) and y1 == pytest.approx(300, abs=0.01)
        else:
            assert x0 == pytest.approx(0, abs=0.01) and y0 == pytest.approx(0, abs=0.01)


def test_clamp_180_und_270_wie_0_und_90(c):
    rid = _raum(c, 400, 300)
    oid = _objekt(c, rid, 300, 40)
    r = _patch(c, rid, oid, x=9999, y=9999, rot_deg=180)
    assert (r["x"], r["y"]) == (pytest.approx(100, abs=0.1), pytest.approx(260, abs=0.1))
    r = _patch(c, rid, oid, x=9999, y=9999, rot_deg=270)
    assert (r["x"], r["y"]) == (pytest.approx(230, abs=0.1), pytest.approx(130, abs=0.1))


def test_clamp_objekt_groesser_als_raum_untere_grenze(c):
    rid = _raum(c, 400, 300)
    oid = _objekt(c, rid, 700, 40)
    # 0°: 700 breit passt nicht in 400 -> untere Grenze (ox = 0)
    r = _patch(c, rid, oid, x=50, y=50, rot_deg=0)
    assert r["x"] == 0
    # 90°: Hülle 40x700 passt nicht in Höhe 300 -> untere Grenze oy = (700-40)/2 = 330
    r = _patch(c, rid, oid, x=50, y=9999, rot_deg=90)
    assert r["y"] == pytest.approx(330, abs=0.1)


def test_clamp_ohne_raummasse_nur_untere_grenze(c):
    rid = _raum(c)
    oid = _objekt(c, rid, 300, 40)
    r = _patch(c, rid, oid, x=-500, y=-500, rot_deg=0)
    assert (r["x"], r["y"]) == (0, 0)
    r = _patch(c, rid, oid, x=9999, y=9999, rot_deg=0)
    assert (r["x"], r["y"]) == (9999, 9999)
    r = _patch(c, rid, oid, x=-500, y=-500, rot_deg=90)  # ox = -130, oy = 130
    assert (r["x"], r["y"]) == (pytest.approx(-130, abs=0.1), pytest.approx(130, abs=0.1))


# ── E9: reine Drehung ───────────────────────────────────────────────────
def _fake_ki(objekte, raum=(400.0, 300.0)):
    def f(paths, cm, besch):
        return {"raum": {"breite_cm": raum[0], "tiefe_cm": raum[1]}, "objekte": objekte, "grundriss": {}}
    return f


def _raum_mit_foto(c, name="Foto"):
    rid = _raum(c, name=name)
    c.post(f"/api/rooms/{rid}/photos", files={"file": ("a.jpg", io.BytesIO(b"\xff\xd8fake"), "image/jpeg")})
    c.post(f"/api/rooms/{rid}/update", json={"eich_referenz_cm": 90})
    return rid


def _quelle(oid):
    from app import db
    s = db.SessionLocal()
    try:
        obj = s.get(db.Object, oid)
        assert obj is not None
        return obj.source
    finally:
        s.close()


def _objekt_id(c, rid, name="Brett"):
    return next(o["id"] for o in c.get(f"/api/rooms/{rid}").json()["objekte"] if o["name"] == name)


def test_nur_drehung_clampt_und_setzt_source_nicht_manual(c, monkeypatch):
    from app.core import vision
    brett = {"name": "Brett", "x": 100.0, "y": 260.0, "breite_cm": 300.0, "tiefe_cm": 40.0}
    monkeypatch.setattr(vision, "analyze_room", _fake_ki([brett]))
    rid = _raum_mit_foto(c)
    assert c.post(f"/api/rooms/{rid}/analyze").status_code == 200
    oid = _objekt_id(c, rid)
    r = _patch(c, rid, oid, rot_deg=45)
    assert r["rot_deg"] == 45
    assert r["x"] == pytest.approx(100, abs=0.1)
    assert r["y"] == pytest.approx(159.8, abs=0.1)  # vorher: blieb bei 260
    assert _quelle(oid) == "ai"
    # Positionsänderung markiert weiterhin als manuell
    _patch(c, rid, oid, x=90)
    assert _quelle(oid) == "manual"


# ── E10: Lock und Analyse ───────────────────────────────────────────────
class _BlockierendeKI:
    """Fake-Analyse, die an einem Event wartet (begrenzt, damit nichts endlos hängt)."""

    def __init__(self, objekte, fehler=None):
        self.objekte, self.fehler = objekte, fehler
        self.gestartet = threading.Event()
        self.freigabe = threading.Event()

    def __call__(self, paths, cm, besch):
        self.gestartet.set()
        self.freigabe.wait(WARTE * 4)
        if self.fehler:
            raise self.fehler
        return {"raum": {"breite_cm": 400.0, "tiefe_cm": 300.0}, "objekte": self.objekte, "grundriss": {}}


def _in_thread(fn):
    erg = {}

    def lauf():
        erg["r"] = fn()
    t = threading.Thread(target=lauf, daemon=True)
    t.start()
    return t, erg


SOFA = {"name": "Sofa", "x": 30.0, "y": 30.0, "breite_cm": 120.0, "tiefe_cm": 80.0}


def _erst_analyse(c, monkeypatch, objekte=(SOFA,)):
    from app.core import vision
    monkeypatch.setattr(vision, "analyze_room", _fake_ki(list(objekte)))
    rid = _raum_mit_foto(c)
    assert c.post(f"/api/rooms/{rid}/analyze").status_code == 200
    return rid


def test_patch_waehrend_analyse_wartet_nicht(c, neuer_client, monkeypatch):
    from app.core import vision
    rid = _erst_analyse(c, monkeypatch)
    oid = _objekt_id(c, rid, "Sofa")
    ki = _BlockierendeKI([SOFA])
    monkeypatch.setattr(vision, "analyze_room", ki)
    try:
        ta, ra = _in_thread(lambda: neuer_client().post(f"/api/rooms/{rid}/analyze"))
        assert ki.gestartet.wait(WARTE)
        tp, rp = _in_thread(lambda: neuer_client().patch(f"/api/rooms/{rid}/objects/{oid}", json={"x": 200, "y": 150}))
        tp.join(WARTE)
        # Kern: der PATCH ist zurück, BEVOR die KI freigegeben wird
        assert not tp.is_alive(), "PATCH hängt am Raum-Lock der laufenden Analyse"
        assert rp["r"].status_code == 200
    finally:
        ki.freigabe.set()
    ta.join(WARTE)
    assert ra["r"].status_code == 200
    objs = {o["id"]: o for o in c.get(f"/api/rooms/{rid}").json()["objekte"]}
    # das während der Analyse verschobene (jetzt manuelle) Objekt ist noch da, unverändert
    assert oid in objs and objs[oid]["x"] == 200 and objs[oid]["y"] == 150
    assert _quelle(oid) == "manual"


def test_zweite_analyse_409_danach_wieder_moeglich(c, neuer_client, monkeypatch):
    from app.core import vision
    rid = _erst_analyse(c, monkeypatch)
    ki = _BlockierendeKI([SOFA])
    monkeypatch.setattr(vision, "analyze_room", ki)
    try:
        ta, ra = _in_thread(lambda: neuer_client().post(f"/api/rooms/{rid}/analyze"))
        assert ki.gestartet.wait(WARTE)
        t2, r2 = _in_thread(lambda: neuer_client().post(f"/api/rooms/{rid}/analyze"))
        t2.join(WARTE)
        assert not t2.is_alive(), "zweite Analyse wartet statt sofort 409 zu liefern"
        assert r2["r"].status_code == 409
        assert "läuft bereits" in r2["r"].json()["error"]["message"]
        # eine andere Raum-Analyse ist nicht betroffen
        rid_b = _raum_mit_foto(c, "Zweiter")
        monkeypatch.setattr(vision, "analyze_room", _fake_ki([]))
    finally:
        ki.freigabe.set()
    ta.join(WARTE)
    assert ra["r"].status_code == 200
    assert c.post(f"/api/rooms/{rid}/analyze").status_code == 200
    assert c.post(f"/api/rooms/{rid_b}/analyze").status_code == 200


def test_nach_ki_ausnahme_wieder_moeglich(c, neuer_client, monkeypatch):
    from app.core import vision
    rid = _erst_analyse(c, monkeypatch)

    def kaputt(paths, cm, besch):
        raise ValueError("KI kaputt")
    monkeypatch.setattr(vision, "analyze_room", kaputt)
    assert c.post(f"/api/rooms/{rid}/analyze").status_code == 500
    # Markierung „läuft" ist weg: eine neue Analyse startet, eine zweite daneben bekommt 409
    ki = _BlockierendeKI([SOFA])
    monkeypatch.setattr(vision, "analyze_room", ki)
    try:
        ta, ra = _in_thread(lambda: neuer_client().post(f"/api/rooms/{rid}/analyze"))
        assert ki.gestartet.wait(WARTE)
        assert c.post(f"/api/rooms/{rid}/analyze").status_code == 409
    finally:
        ki.freigabe.set()
    ta.join(WARTE)
    assert ra["r"].status_code == 200


def test_raum_waehrend_analyse_geloescht_404(c, neuer_client, monkeypatch):
    from app.core import vision
    rid = _erst_analyse(c, monkeypatch)
    ki = _BlockierendeKI([SOFA])
    monkeypatch.setattr(vision, "analyze_room", ki)
    try:
        ta, ra = _in_thread(lambda: neuer_client().post(f"/api/rooms/{rid}/analyze"))
        assert ki.gestartet.wait(WARTE)
        assert c.delete(f"/api/rooms/{rid}").status_code == 200
    finally:
        ki.freigabe.set()
    ta.join(WARTE)
    assert ra["r"].status_code == 404
    from app import db
    s = db.SessionLocal()
    try:
        assert s.query(db.Object).filter(db.Object.room_id == rid).count() == 0
    finally:
        s.close()
    # Markierung ist auch hier entfernt
    from app.routers import rooms
    assert rid not in rooms._analyzing
