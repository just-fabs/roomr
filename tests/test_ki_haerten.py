"""Karte „KI-Antwort härten": B-18/RV2-K-01, Surrogat, RV2-K-03, E22 (Raummaß 0), RV3-S-01/-02, RV3-K-01/-02.

Die KI ist immer ein Fake: nur ``httpx.post`` wird ersetzt, der echte ``vision._call`` läuft.
"""
import io
import json

import pytest
from fastapi.testclient import TestClient

BASIS = {"raum": {"breite_cm": 400, "tiefe_cm": 300}, "objekte": [], "grundriss": {}}


@pytest.fixture
def c(auth_headers):
    from app.db import init_db
    from app.main import app
    init_db()
    with TestClient(app, headers=auth_headers, raise_server_exceptions=False) as cl:
        yield cl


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


def _raum_mit_foto(c):
    rid = c.post("/api/rooms", json={"name": "Foto"}).json()["id"]
    c.post(f"/api/rooms/{rid}/photos", files={"file": ("a.jpg", io.BytesIO(b"\xff\xd8fake"), "image/jpeg")})
    c.post(f"/api/rooms/{rid}/update", json={"eich_referenz_cm": 90})
    return rid


def _raum_mit_maßen(c):
    rid = _raum_mit_foto(c)
    c.post(f"/api/rooms/{rid}/update", json={"raum_breite_cm": 400, "raum_tiefe_cm": 300})
    return rid


def _unveraendert(c, rid, vorher):
    nachher = c.get(f"/api/rooms/{rid}")
    assert nachher.status_code == 200
    assert nachher.json() == vorher


# ── B-18 / RV2-K-01: 1e400 an einer Stelle in _call ─────────────────────
@pytest.mark.parametrize("zahl", ["1e400", "-1e400", "1E999"])
def test_analyze_unendlich_in_grundriss_502_nichts_geschrieben(c, monkeypatch, zahl):
    rid = _raum_mit_foto(c)
    vorher = c.get(f"/api/rooms/{rid}").json()
    obj = '[{"name": "Sofa", "x": 1, "y": 1, "breite_cm": 100, "tiefe_cm": 80}]'
    _roh(monkeypatch, '{"raum": {"breite_cm": 400, "tiefe_cm": 300}, "objekte": %s, '
                      '"grundriss": {"waende": [{"x1": %s}]}}' % (obj, zahl))
    r = c.post(f"/api/rooms/{rid}/analyze")
    assert r.status_code == 502, r.text
    assert r.json()["error"]["code"] == "ERR_VISION_RESPONSE"
    _unveraendert(c, rid, vorher)


def test_analyze_unendlich_im_objekt_502(c, monkeypatch):
    rid = _raum_mit_foto(c)
    vorher = c.get(f"/api/rooms/{rid}").json()
    _roh(monkeypatch, '{"raum": {}, "objekte": [{"name": "S", "breite_cm": 1e400}], "grundriss": {}}')
    assert c.post(f"/api/rooms/{rid}/analyze").status_code == 502
    _unveraendert(c, rid, vorher)


def test_suggest_unendlich_in_begruendung_502_kein_layout(c, monkeypatch):
    rid = _raum_mit_maßen(c)
    vorher = c.get(f"/api/rooms/{rid}").json()
    _roh(monkeypatch, '{"layout": [], "begruendung": {"wert": 1e400}, "neue_moebel": []}')
    r = c.post(f"/api/rooms/{rid}/layout/suggest", json={"ziel": "x"})
    assert r.status_code == 502, r.text
    _unveraendert(c, rid, vorher)


def test_evaluate_unendlich_502(c, monkeypatch):
    rid = _raum_mit_maßen(c)
    _roh(monkeypatch, '{"layout": [], "begruendung": "ok", "neue_moebel": []}')
    lid = c.post(f"/api/rooms/{rid}/layout/suggest", json={"ziel": "x"}).json()["layout_id"]
    vorher = c.get(f"/api/rooms/{rid}").json()
    _roh(monkeypatch, '{"funktionalitaet": 1e400, "aesthetik": 50, "gesamt": 50}')
    assert c.post(f"/api/layouts/{lid}/evaluate", json={"ziel": "x"}).status_code == 502
    _unveraendert(c, rid, vorher)


def test_riesige_ganzzahl_502_statt_500(c, monkeypatch):
    rid = _raum_mit_foto(c)
    vorher = c.get(f"/api/rooms/{rid}").json()
    _roh(monkeypatch, '{"raum": {}, "objekte": [], "grundriss": {"x": %s}}' % ("9" * 5000))
    assert c.post(f"/api/rooms/{rid}/analyze").status_code == 502
    _unveraendert(c, rid, vorher)


def test_endliche_zahlen_bleiben_gueltig(c, monkeypatch):
    rid = _raum_mit_foto(c)
    _roh(monkeypatch, '{"raum": {"breite_cm": 4e2, "tiefe_cm": 300.5}, "objekte": '
                      '[{"name": "Sofa", "x": 1.5, "y": 1, "breite_cm": 1e2, "tiefe_cm": 80}], "grundriss": {"a": 2.5e-3}}')
    r = c.post(f"/api/rooms/{rid}/analyze")
    assert r.status_code == 200, r.text
    d = c.get(f"/api/rooms/{rid}").json()
    assert d["raum_breite_cm"] == 400 and d["raum_tiefe_cm"] == 300.5
    assert [o["name"] for o in d["objekte"]] == ["Sofa"]


# ── Surrogat im KI-Objektnamen ──────────────────────────────────────────
@pytest.mark.parametrize("name", ["\\ud800", "Sofa\\udfff"])
def test_surrogat_im_ki_objektnamen_502_nichts_geschrieben(c, monkeypatch, name):
    rid = _raum_mit_foto(c)
    vorher = c.get(f"/api/rooms/{rid}").json()
    _roh(monkeypatch, '{"raum": {"breite_cm": 400, "tiefe_cm": 300}, "objekte": '
                      '[{"name": "%s", "breite_cm": 100, "tiefe_cm": 80}], "grundriss": {}}' % name)
    r = c.post(f"/api/rooms/{rid}/analyze")
    assert r.status_code == 502, r.text
    _unveraendert(c, rid, vorher)


def test_surrogat_in_begruendung_502(c, monkeypatch):
    rid = _raum_mit_maßen(c)
    vorher = c.get(f"/api/rooms/{rid}").json()
    _roh(monkeypatch, '{"layout": [], "begruendung": "x\\ud800", "neue_moebel": []}')
    assert c.post(f"/api/rooms/{rid}/layout/suggest", json={"ziel": "x"}).status_code == 502
    _unveraendert(c, rid, vorher)


def test_gueltiger_umlaut_und_emoji_bleiben(c, monkeypatch):
    rid = _raum_mit_foto(c)
    _roh(monkeypatch, '{"raum": {}, "objekte": [{"name": "Sofa Ünï 😀 \\ud83d\\ude00", "breite_cm": 100, "tiefe_cm": 80}], "grundriss": {}}')
    assert c.post(f"/api/rooms/{rid}/analyze").status_code == 200
    assert c.get(f"/api/rooms/{rid}").json()["objekte"][0]["name"] == "Sofa Ünï 😀 😀"


# ── RV2-K-03: allow_inf_nan an den Ai*-Modellen ─────────────────────────
@pytest.mark.parametrize("modell,feld", [
    ("AiObject", "x"), ("AiObject", "breite_cm"), ("AiObject", "hoehe_cm"),
    ("AiLayoutItem", "rot_deg"), ("AiLayoutItem", "x"), ("AiNeuesMoebel", "tiefe_cm"),
    ("AiEval", "gesamt"), ("AiRaum", "breite_cm"),
])
@pytest.mark.parametrize("wert", [float("nan"), float("inf"), float("-inf")])
def test_ai_modelle_lehnen_nicht_endliche_zahlen_ab(modell, feld, wert):
    from pydantic import ValidationError
    from app.routers import rooms
    with pytest.raises(ValidationError):
        getattr(rooms, modell)(**{feld: wert})


@pytest.mark.parametrize("modell", ["AiObject", "AiLayoutItem", "AiNeuesMoebel", "AiEval", "AiRaum"])
def test_ai_modelle_haben_allow_inf_nan_false(modell):
    from app.routers import rooms
    assert getattr(rooms, modell).model_config.get("allow_inf_nan") is False


# ── E22: Raummaß 0 = nicht erkannt ──────────────────────────────────────
@pytest.mark.parametrize("raum", [
    '{"breite_cm": 0, "tiefe_cm": 300}', '{"breite_cm": 0.0, "tiefe_cm": 0}',
    '{"breite_cm": null, "tiefe_cm": 0}', '{"breite_cm": 400}',
])
def test_raummass_null_wird_nicht_erkannt_objekte_gespeichert(c, monkeypatch, raum):
    rid = _raum_mit_foto(c)
    _roh(monkeypatch, '{"raum": %s, "objekte": [{"name": "Sofa", "breite_cm": 100, "tiefe_cm": 80}], "grundriss": {}}' % raum)
    r = c.post(f"/api/rooms/{rid}/analyze")
    assert r.status_code == 200, r.text
    d = c.get(f"/api/rooms/{rid}").json()
    assert [o["name"] for o in d["objekte"]] == ["Sofa"]
    erwartet = json.loads(raum)
    assert d["raum_breite_cm"] == (erwartet.get("breite_cm") or None)
    assert d["raum_tiefe_cm"] == (erwartet.get("tiefe_cm") or None)


def test_raummass_null_ueberschreibt_vorhandenes_nicht(c, monkeypatch):
    rid = _raum_mit_foto(c)
    _roh(monkeypatch, '{"raum": {"breite_cm": 500, "tiefe_cm": 350}, "objekte": [], "grundriss": {}}')
    assert c.post(f"/api/rooms/{rid}/analyze").status_code == 200
    _roh(monkeypatch, '{"raum": {"breite_cm": 0, "tiefe_cm": 0}, "objekte": [], "grundriss": {}}')
    assert c.post(f"/api/rooms/{rid}/analyze").status_code == 200
    d = c.get(f"/api/rooms/{rid}").json()
    assert d["raum_breite_cm"] == 500 and d["raum_tiefe_cm"] == 350


@pytest.mark.parametrize("breite", ["-1", "-0.5", "10000.5", "20000", "1e400", "NaN", "false", "true", '"abc"', '"-1"', '"NaN"', '"1e400"', '"20000"', '[400]', '{}'])
def test_raummass_ungueltig_bleibt_502(c, monkeypatch, breite):
    rid = _raum_mit_foto(c)
    vorher = c.get(f"/api/rooms/{rid}").json()
    _roh(monkeypatch, '{"raum": {"breite_cm": %s, "tiefe_cm": 300}, "objekte": '
                      '[{"name": "Sofa", "breite_cm": 100, "tiefe_cm": 80}], "grundriss": {}}' % breite)
    r = c.post(f"/api/rooms/{rid}/analyze")
    assert r.status_code == 502, r.text
    _unveraendert(c, rid, vorher)


# ── RV3-K-02: Raummaß als Text und Wahrheitswert ────────────────────────
@pytest.mark.parametrize("breite", ['"0"', '"0.0"', '" 0 "', '"-0"'])
def test_raummass_null_als_text_ist_nicht_erkannt(c, monkeypatch, breite):
    rid = _raum_mit_foto(c)
    _roh(monkeypatch, '{"raum": {"breite_cm": %s, "tiefe_cm": 300}, "objekte": '
                      '[{"name": "Sofa", "breite_cm": 100, "tiefe_cm": 80}], "grundriss": {}}' % breite)
    r = c.post(f"/api/rooms/{rid}/analyze")
    assert r.status_code == 200, r.text
    d = c.get(f"/api/rooms/{rid}").json()
    assert d["raum_breite_cm"] is None and d["raum_tiefe_cm"] == 300
    assert [o["name"] for o in d["objekte"]] == ["Sofa"]


def test_raummass_zahl_als_text_gilt_wie_die_zahl(c, monkeypatch):
    rid = _raum_mit_foto(c)
    _roh(monkeypatch, '{"raum": {"breite_cm": "400", "tiefe_cm": "300.5"}, "objekte": [], "grundriss": {}}')
    assert c.post(f"/api/rooms/{rid}/analyze").status_code == 200
    d = c.get(f"/api/rooms/{rid}").json()
    assert d["raum_breite_cm"] == 400 and d["raum_tiefe_cm"] == 300.5


@pytest.mark.parametrize("modell,feld", [
    ("AiObject", "x"), ("AiObject", "breite_cm"), ("AiObject", "hoehe_cm"), ("AiLayoutItem", "rot_deg"),
    ("AiLayoutItem", "tiefe_cm"), ("AiNeuesMoebel", "breite_cm"), ("AiEval", "gesamt"), ("AiRaum", "tiefe_cm"),
])
def test_ai_modelle_lehnen_wahrheitswerte_ab(modell, feld):
    from pydantic import ValidationError
    from app.routers import rooms
    for wert in (True, False):
        with pytest.raises(ValidationError):
            getattr(rooms, modell)(**{feld: wert})


# ── RV3-S-01: begruendung/kommentar der KI ──────────────────────────────
def _suggest_roh(begruendung_json):
    return '{"layout": [], "begruendung": %s, "neue_moebel": []}' % begruendung_json


def test_suggest_begruendung_text_und_textliste_werden_uebernommen(c, monkeypatch):
    rid = _raum_mit_maßen(c)
    _roh(monkeypatch, _suggest_roh('"Sofa an die Wand"'))
    r = c.post(f"/api/rooms/{rid}/layout/suggest", json={"ziel": "x"})
    assert r.status_code == 200 and r.json()["begruendung"] == "Sofa an die Wand"
    _roh(monkeypatch, _suggest_roh('["Sofa an die Wand", "Tisch in die Mitte"]'))
    r = c.post(f"/api/rooms/{rid}/layout/suggest", json={"ziel": "x"})
    assert r.status_code == 200 and r.json()["begruendung"] == "Sofa an die Wand\nTisch in die Mitte"
    lay = [l for l in c.get(f"/api/rooms/{rid}").json()["layouts"] if l["id"] == r.json()["layout_id"]][0]
    assert lay["kommentar"] == "Sofa an die Wand\nTisch in die Mitte"


@pytest.mark.parametrize("wert", ['{"a": 1}', "5", "true", '[["a"]]', '["a", 1]', '["a", null]',
                                  '[{"a": 1}]', "1" + "0" * 30, '"' + "x" * 10001 + '"', '["' + "x" * 6000 + '", "' + "y" * 6000 + '"]'])
def test_suggest_begruendung_ungueltig_502_nichts_geschrieben(c, monkeypatch, wert):
    rid = _raum_mit_maßen(c)
    vorher = c.get(f"/api/rooms/{rid}").json()
    _roh(monkeypatch, _suggest_roh(wert))
    r = c.post(f"/api/rooms/{rid}/layout/suggest", json={"ziel": "x"})
    assert r.status_code == 502, r.text
    _unveraendert(c, rid, vorher)


def test_suggest_begruendung_genau_an_der_grenze_wird_uebernommen(c, monkeypatch):
    rid = _raum_mit_maßen(c)
    _roh(monkeypatch, _suggest_roh('"' + "x" * 10000 + '"'))
    assert c.post(f"/api/rooms/{rid}/layout/suggest", json={"ziel": "x"}).status_code == 200


def test_suggest_ohne_begruendung_oder_null_wird_leerer_text(c, monkeypatch):
    rid = _raum_mit_maßen(c)
    for roh in ('{"layout": [], "neue_moebel": []}', _suggest_roh("null")):
        _roh(monkeypatch, roh)
        r = c.post(f"/api/rooms/{rid}/layout/suggest", json={"ziel": "x"})
        assert r.status_code == 200 and r.json()["begruendung"] == ""


def _layout_fuer_evaluate(c, monkeypatch):
    rid = _raum_mit_maßen(c)
    _roh(monkeypatch, _suggest_roh('"ok"'))
    lid = c.post(f"/api/rooms/{rid}/layout/suggest", json={"ziel": "x"}).json()["layout_id"]
    return rid, lid


def _eval_roh(kommentar_json):
    return '{"funktionalitaet": 70, "aesthetik": 60, "gesamt": 65, "kommentar": %s}' % kommentar_json


def test_evaluate_kommentar_text_und_textliste_werden_uebernommen(c, monkeypatch):
    rid, lid = _layout_fuer_evaluate(c, monkeypatch)
    _roh(monkeypatch, _eval_roh('["Gut", "Mehr Licht"]'))
    r = c.post(f"/api/layouts/{lid}/evaluate", json={"ziel": "x"})
    assert r.status_code == 200 and r.json()["bewertung"]["kommentar"] == "Gut\nMehr Licht"
    lay = [l for l in c.get(f"/api/rooms/{rid}").json()["layouts"] if l["id"] == lid][0]
    assert lay["kommentar"] == "Gut\nMehr Licht" and lay["score_gesamt"] == 65


def test_evaluate_ohne_kommentar_behaelt_den_alten(c, monkeypatch):
    rid, lid = _layout_fuer_evaluate(c, monkeypatch)
    _roh(monkeypatch, '{"funktionalitaet": 70, "aesthetik": 60, "gesamt": 65}')
    r = c.post(f"/api/layouts/{lid}/evaluate", json={"ziel": "x"})
    assert r.status_code == 200 and r.json()["bewertung"]["kommentar"] == "ok"


@pytest.mark.parametrize("wert", ['{"a": 1}', "5", "false", '[["a"]]', '["a", 1]', "1" + "0" * 30,
                                  '"' + "x" * 10001 + '"'])
def test_evaluate_kommentar_ungueltig_502_nichts_geschrieben(c, monkeypatch, wert):
    rid, lid = _layout_fuer_evaluate(c, monkeypatch)
    vorher = c.get(f"/api/rooms/{rid}").json()
    _roh(monkeypatch, _eval_roh(wert))
    r = c.post(f"/api/layouts/{lid}/evaluate", json={"ziel": "x"})
    assert r.status_code == 502, r.text
    _unveraendert(c, rid, vorher)  # Scores und Kommentar unverändert (kein halber Schreibvorgang)


# ── RV3-S-02: Grenzen der KI-Maße wie bei einer Eingabe ─────────────────
@pytest.mark.parametrize("objekt", [
    '{"name": "S", "breite_cm": 20000, "tiefe_cm": 80}', '{"name": "S", "breite_cm": 100, "tiefe_cm": 10000.5}',
    '{"name": "S", "breite_cm": 100, "tiefe_cm": 80, "hoehe_cm": 20000}', '{"name": "S", "breite_cm": -1, "tiefe_cm": 80}',
    '{"name": "S", "breite_cm": 1.5e308, "tiefe_cm": 1.5e308}', '{"name": "S", "breite_cm": true, "tiefe_cm": 80}',
    '{"name": "S", "x": true, "breite_cm": 100, "tiefe_cm": 80}', '{"name": "S", "x": 1e400, "breite_cm": 100}',
])
def test_analyze_objektmasse_ausserhalb_der_grenzen_502_nichts_geschrieben(c, monkeypatch, objekt):
    rid = _raum_mit_foto(c)
    vorher = c.get(f"/api/rooms/{rid}").json()
    _roh(monkeypatch, '{"raum": {"breite_cm": 400, "tiefe_cm": 300}, "objekte": [%s], "grundriss": {}}' % objekt)
    r = c.post(f"/api/rooms/{rid}/analyze")
    assert r.status_code == 502, r.text
    _unveraendert(c, rid, vorher)


def test_analyze_objektmasse_an_der_grenze_und_null_bleiben_gueltig(c, monkeypatch):
    rid = _raum_mit_foto(c)
    _roh(monkeypatch, '{"raum": {}, "objekte": [{"name": "Gross", "breite_cm": 10000, "tiefe_cm": 10000, "hoehe_cm": 10000}, '
                      '{"name": "OhneMass"}, {"name": "Neg", "x": -5, "y": -5, "breite_cm": 10, "tiefe_cm": 10}], "grundriss": {}}')
    assert c.post(f"/api/rooms/{rid}/analyze").status_code == 200
    assert len(c.get(f"/api/rooms/{rid}").json()["objekte"]) == 3


def test_review_probe_riesiges_mass_dann_drehung_dann_get_bleibt_lesbar(c, monkeypatch):
    """Probe aus RV3-S-02: 1.5e308 + Drehung + GET. Vorher: analyze 200, PATCH 500, GET dauerhaft 500."""
    rid = _raum_mit_foto(c)
    c.post(f"/api/rooms/{rid}/objects", json={"name": "Eigen", "breite_cm": 100, "tiefe_cm": 50})
    vorher = c.get(f"/api/rooms/{rid}").json()
    _roh(monkeypatch, '{"raum": {}, "objekte": [{"name": "Riese", "breite_cm": 1.5e308, "tiefe_cm": 1.5e308}], "grundriss": {}}')
    assert c.post(f"/api/rooms/{rid}/analyze").status_code == 502
    _unveraendert(c, rid, vorher)
    for o in vorher["objekte"]:
        r = c.patch(f"/api/rooms/{rid}/objects/{o['id']}", json={"rot_deg": 45})
        assert r.status_code == 200, r.text
    assert c.get(f"/api/rooms/{rid}").status_code == 200


@pytest.mark.parametrize("layout,neu", [
    ('[{"name": "S", "breite_cm": 20000, "tiefe_cm": 80}]', "[]"),
    ('[{"name": "S", "breite_cm": 1.5e308}]', "[]"),
    ('[{"name": "S", "rot_deg": true}]', "[]"),
    ('[{"name": "S", "x": true}]', "[]"),
    ("[]", '[{"name": "Tisch", "breite_cm": 20000, "tiefe_cm": 80}]'),
    ("[]", '[{"name": "Tisch", "breite_cm": 80, "tiefe_cm": -3}]'),
])
def test_suggest_masse_ausserhalb_der_grenzen_502_kein_layout(c, monkeypatch, layout, neu):
    rid = _raum_mit_maßen(c)
    vorher = c.get(f"/api/rooms/{rid}").json()
    _roh(monkeypatch, '{"layout": %s, "begruendung": "ok", "neue_moebel": %s}' % (layout, neu))
    r = c.post(f"/api/rooms/{rid}/layout/suggest", json={"ziel": "x"})
    assert r.status_code == 502, r.text
    _unveraendert(c, rid, vorher)


def test_suggest_gueltige_masse_an_der_grenze(c, monkeypatch):
    rid = _raum_mit_maßen(c)
    _roh(monkeypatch, '{"layout": [{"name": "S", "x": 1, "y": 2, "breite_cm": 10000, "tiefe_cm": 0, "rot_deg": 90}], '
                      '"begruendung": "ok", "neue_moebel": [{"name": "T", "breite_cm": 10000, "tiefe_cm": 10}]}')
    assert c.post(f"/api/rooms/{rid}/layout/suggest", json={"ziel": "x"}).status_code == 200


# ── RV3-K-01: je Schutzschicht in vision._call ein Test, der genau sie braucht ──
# Jede Schicht meldet eine eigene Ursache; geprüft wird die Meldung direkt an _call,
# damit die Mutation „diese Schicht entfernt" nicht von einer anderen Schicht verdeckt wird.
def _call_mit(monkeypatch, text):
    from app.core import vision
    _roh(monkeypatch, text)
    return vision, lambda: vision._call([{"role": "user", "content": "x"}], "m")


@pytest.mark.parametrize("konstante", ["NaN", "Infinity", "-Infinity"])
def test_call_parse_constant_lehnt_nan_und_infinity_selbst_ab(monkeypatch, konstante):
    vision, call = _call_mit(monkeypatch, '{"a": %s}' % konstante)
    with pytest.raises(json.JSONDecodeError, match="enthält " + konstante):
        call()


@pytest.mark.parametrize("zahl", ["1e400", "-1e400", "1E999"])
def test_call_parse_float_lehnt_ueberlauf_selbst_ab(monkeypatch, zahl):
    vision, call = _call_mit(monkeypatch, '{"a": %s}' % zahl)
    with pytest.raises(json.JSONDecodeError, match="nicht endliche Zahl"):
        call()


@pytest.mark.parametrize("text", ['{"a": "\\ud800"}', '{"a": "x\\udfffy"}'])
def test_call_ausgabepruefung_lehnt_surrogat_selbst_ab(monkeypatch, text):
    vision, call = _call_mit(monkeypatch, text)
    with pytest.raises(json.JSONDecodeError, match="UTF-8"):
        call()


def test_call_riesige_ganzzahl_und_gueltige_zahlen(monkeypatch):
    vision, call = _call_mit(monkeypatch, '{"a": %s}' % ("9" * 5000))
    with pytest.raises(json.JSONDecodeError, match="große Ganzzahl"):
        call()
    vision, call = _call_mit(monkeypatch, '{"a": 1.5e3, "b": [2, -3.25], "c": "Ünï 😀"}')
    assert call() == {"a": 1500.0, "b": [2, -3.25], "c": "Ünï 😀"}
