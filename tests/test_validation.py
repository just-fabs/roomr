"""B-04/B-06/B-07: Eingabeprüfung über echtes HTTP (Rohkörper, da json= kein NaN sendet)."""
import json

import pytest
from fastapi.testclient import TestClient

HDR = {"Content-Type": "application/json"}


@pytest.fixture
def c(auth_headers):
    from app.db import init_db
    from app.main import app
    init_db()
    with TestClient(app, headers=auth_headers) as cl:
        yield cl


def _room(c, name="Val"):
    return c.post("/api/rooms", json={"name": name}).json()["id"]


def _obj(c, rid):
    return c.post(f"/api/rooms/{rid}/objects", json={"name": "Regal", "breite_cm": 50, "tiefe_cm": 30}).json()["id"]


@pytest.mark.parametrize("wert", ["NaN", "Infinity", "-Infinity", "1e400"])
def test_patch_rot_deg_nicht_endlich_422(c, wert):
    rid = _room(c)
    oid = _obj(c, rid)
    r = c.patch(f"/api/rooms/{rid}/objects/{oid}", content=b'{"rot_deg": %s}' % wert.encode(), headers=HDR)
    assert r.status_code == 422
    assert "detail" in json.loads(r.text)


@pytest.mark.parametrize("feld", ["x", "y"])
def test_patch_xy_nan_422(c, feld):
    rid = _room(c)
    oid = _obj(c, rid)
    r = c.patch(f"/api/rooms/{rid}/objects/{oid}", content=b'{"%s": NaN}' % feld.encode(), headers=HDR)
    assert r.status_code == 422
    assert "detail" in r.json()


@pytest.mark.parametrize("wert", ["Infinity", "NaN"])
@pytest.mark.parametrize("feld", ["breite_cm", "tiefe_cm"])
def test_objekt_anlegen_nicht_endlich_422_raum_bleibt_lesbar(c, feld, wert):
    rid = _room(c)
    body = {"name": "X", "breite_cm": "50", "tiefe_cm": "30"}
    raw = json.dumps(body).replace('"%s": "%s"' % (feld, body[feld]), '"%s": %s' % (feld, wert)).encode()
    assert wert.encode() in raw
    r = c.post(f"/api/rooms/{rid}/objects", content=raw, headers=HDR)
    assert r.status_code == 422
    assert c.get(f"/api/rooms/{rid}").status_code == 200


def test_objekt_zu_gross_oder_name_leer_422(c):
    rid = _room(c)
    assert c.post(f"/api/rooms/{rid}/objects", json={"name": "X", "breite_cm": 10001, "tiefe_cm": 1}).status_code == 422
    assert c.post(f"/api/rooms/{rid}/objects", json={"name": "  ", "breite_cm": 1, "tiefe_cm": 1}).status_code == 422
    assert c.post(f"/api/rooms/{rid}/objects", json={"name": "X", "breite_cm": 1, "tiefe_cm": 1, "hoehe_cm": 0}).status_code == 422
    assert c.post(f"/api/rooms/{rid}/objects", json={"name": "X", "kategorie": "k" * 101, "breite_cm": 1, "tiefe_cm": 1}).status_code == 422
    assert c.post(f"/api/rooms/{rid}/objects", json={"name": "X", "breite_cm": 10000, "tiefe_cm": 1, "hoehe_cm": None}).status_code == 200


@pytest.mark.parametrize("body", [
    b'{"raum_breite_cm": -100}',
    b'{"eich_referenz_cm": -50}',
    b'{"eich_referenz_cm": NaN}',
    b'{"raum_tiefe_cm": 10001}',
    b'{"ziel": "%s"}' % (b"z" * 2001),
    b'{"eich_referenz_beschreibung": "%s"}' % (b"b" * 201),
])
def test_update_ungueltig_422(c, body):
    rid = _room(c)
    assert c.post(f"/api/rooms/{rid}/update", content=body, headers=HDR).status_code == 422


def test_update_eich_null_loescht(c):
    rid = _room(c)
    assert c.post(f"/api/rooms/{rid}/update", json={"eich_referenz_cm": 90}).status_code == 200
    assert c.get(f"/api/rooms/{rid}").json()["eich_referenz_cm"] == 90
    assert c.post(f"/api/rooms/{rid}/update", content=b'{"eich_referenz_cm": null}', headers=HDR).status_code == 200
    assert c.get(f"/api/rooms/{rid}").json()["eich_referenz_cm"] is None


def test_update_ziel_leer_ok(c):
    rid = _room(c)
    assert c.post(f"/api/rooms/{rid}/update", json={"ziel": ""}).status_code == 200


@pytest.mark.parametrize("name,status", [("", 422), ("   ", 422), ("a" * 101, 422), ("a" * 100, 200), ("  a  ", 200)])
def test_raumname_laenge(c, name, status):
    assert c.post("/api/rooms", json={"name": name}).status_code == status


def test_422_form_unveraendert(c):
    r = c.post("/api/rooms", json={"name": ""})
    d = r.json()["detail"]
    assert isinstance(d, list) and d[0]["loc"] == ["body", "name"] and "msg" in d[0] and "type" in d[0]
