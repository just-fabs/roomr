"""Fehlende Anmelde-Konfiguration: eigener Fehler (500 ERR_AUTH_CONFIG), kein KI-Fehler.

conftest.py setzt alle Werte global; hier wird je Test gezielt eines entfernt (monkeypatch,
wird nach dem Test zurückgesetzt).
"""
import logging
import os

import httpx
import pytest

from app.settings import settings

# gleiche Wegwerf-Werte wie in conftest.py (nicht importieren: das würde conftest ein zweites Mal ausführen)
TEST_ADMIN_USER = "test-admin"
TEST_ADMIN_PASSWORD = "test-passwort-nicht-echt"
GEHEIM = "test-jwt-secret-nicht-echt-0123456789abcdef"

# jeder in conftest.py gesetzte Wert (Geheimnis, Admin-Benutzer, Salt, Hash, Geräte-Token, KI-Key)
# plus das Klartext-Passwort: keiner davon darf je im Log oder in einer Antwort stehen
_ENV_MIT_WERT = (
    "ROOMR_JWT_SECRET", "ROOMR_ADMIN_USER", "ROOMR_ADMIN_PASSWORD_SALT", "ROOMR_ADMIN_PASSWORD_HASH",
    "ROOMR_DEVICE_TOKEN", "ROOMR_AI_API_KEY",
)


def _alle_werte() -> list[str]:
    werte = [os.environ[n] for n in _ENV_MIT_WERT] + [TEST_ADMIN_PASSWORD]
    assert len(werte) == 7 and all(len(w) >= 8 for w in werte)  # nichts Leeres/Kurzes, das überall passt
    return werte


def _kein_wert_in(text: str) -> None:
    for wert in _alle_werte():
        assert wert not in text, "ein gesetzter Wert steht im Text"


@pytest.fixture
def client(monkeypatch):
    from collections import defaultdict
    from app.main import app
    from app.routers import auth as auth_router
    monkeypatch.setattr(auth_router, "_login_attempts", defaultdict(list))  # Throttle nicht mitzählen
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")


def _code(r):
    return r.json()["error"]["code"]


async def test_login_ohne_jwt_secret_ist_500_err_auth_config(client, monkeypatch):
    monkeypatch.setattr(settings, "jwt_secret", "")
    async with client as c:
        r = await c.post("/api/auth/token", json={"device_token": "test-device-token-nicht-echt"})
    assert r.status_code == 500
    assert _code(r) == "ERR_AUTH_CONFIG"
    assert "ROOMR_JWT_SECRET" in r.json()["error"]["message"]
    _kein_wert_in(r.text)


async def test_passwort_login_ohne_jwt_secret_ist_500_err_auth_config(client, monkeypatch):
    monkeypatch.setattr(settings, "jwt_secret", "")
    async with client as c:
        r = await c.post("/api/auth/token", json={"username": TEST_ADMIN_USER, "password": TEST_ADMIN_PASSWORD})
    assert r.status_code == 500
    assert _code(r) == "ERR_AUTH_CONFIG"
    _kein_wert_in(r.text)


async def test_geschuetzter_endpunkt_ohne_jwt_secret_gibt_nie_zugriff(client, auth_headers, monkeypatch):
    # Token wurde MIT Geheimnis ausgestellt (auth_headers), das Geheimnis fehlt danach
    monkeypatch.setattr(settings, "jwt_secret", "")
    async with client as c:
        r = await c.get("/api/rooms", headers=auth_headers)
        r_ohne = await c.get("/api/rooms")
    assert r.status_code == 500 and _code(r) == "ERR_AUTH_CONFIG"
    assert r_ohne.status_code == 401  # kein Token: wie immer abgewiesen
    assert "ROOMR_JWT_SECRET" in r.json()["error"]["message"]
    _kein_wert_in(r.text)


async def test_uploads_mit_token_ohne_jwt_secret_liefert_nichts_aus(client, auth_headers, monkeypatch):
    token = auth_headers["Authorization"].removeprefix("Bearer ")
    monkeypatch.setattr(settings, "jwt_secret", "")
    async with client as c:
        r = await c.get(f"/uploads/x.jpg?token={token}")
    assert r.status_code == 500
    assert "ROOMR_JWT_SECRET" in r.text
    assert token not in r.text
    _kein_wert_in(r.text)


@pytest.mark.parametrize("feld,name", [
    ("admin_user", "ROOMR_ADMIN_USER"),
    ("admin_password_salt", "ROOMR_ADMIN_PASSWORD_SALT"),
    ("admin_password_hash", "ROOMR_ADMIN_PASSWORD_HASH"),
])
async def test_passwort_login_ohne_admin_wert_ist_err_auth_config(client, monkeypatch, feld, name):
    monkeypatch.setattr(settings, feld, "")
    async with client as c:
        r = await c.post("/api/auth/token", json={"username": TEST_ADMIN_USER, "password": TEST_ADMIN_PASSWORD})
    assert r.status_code == 500
    assert _code(r) == "ERR_AUTH_CONFIG"
    msg = r.json()["error"]["message"]
    assert name in msg
    # nennt nur das, was fehlt; gesetzte Variablen und Werte tauchen nicht auf
    for anderer in ("ROOMR_ADMIN_USER", "ROOMR_ADMIN_PASSWORD_SALT", "ROOMR_ADMIN_PASSWORD_HASH"):
        if anderer != name:
            assert anderer not in msg
    _kein_wert_in(r.text)


async def test_ohne_geraete_token_ist_geraete_login_401_ohne_hinweis(client, monkeypatch):
    # sinnvolle Antwort schon vorher: kein Hinweis, ob ein Geräte-Token gesetzt ist
    monkeypatch.setattr(settings, "device_token", "")
    async with client as c:
        r = await c.post("/api/auth/token", json={"device_token": "irgendwas"})
    assert r.status_code == 401
    assert "ROOMR_DEVICE_TOKEN" not in r.text
    _kein_wert_in(r.text)


async def test_fremder_runtime_error_ist_err_internal_ohne_details(client):
    from app.main import app

    @app.get("/_test_fremder_runtime_error")
    def _probe():
        raise RuntimeError("Interna: /pfad/zu/db geheim-123")

    # raise_app_exceptions=False: ServerErrorMiddleware reicht die Ausnahme sonst an den Test weiter
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
        r = await c.get("/_test_fremder_runtime_error")
    assert r.status_code == 500
    assert _code(r) == "ERR_INTERNAL"
    assert r.json()["error"]["message"] == "Interner Fehler"
    assert "geheim-123" not in r.text and "/pfad" not in r.text
    _kein_wert_in(r.text)


async def test_ki_konfiguration_bleibt_502_err_vision_config(client, monkeypatch):
    from app.main import app
    from app.core.vision import _call
    monkeypatch.setattr(settings, "ai_api_key", "")

    @app.get("/_test_ki_cfg_b19")
    def _probe():
        _call([], "m")

    async with client as c:
        r = await c.get("/_test_ki_cfg_b19")
    assert r.status_code == 502 and _code(r) == "ERR_VISION_CONFIG"


async def _start(caplog) -> list[str]:
    """Startet die App (Lifespan) und gibt die Warnungen des Loggers ``roomr`` zurück.

    Prüft nebenbei: in keiner Log-Zeile steht ein gesetzter Wert.
    """
    from app.main import app
    with caplog.at_level(logging.WARNING, logger="roomr"):
        async with app.router.lifespan_context(app):
            pass
    texte = [r.getMessage() for r in caplog.records if r.name == "roomr"]
    _kein_wert_in("\n".join(texte))
    return texte


async def test_start_ohne_jwt_secret_warnt_und_bricht_nicht_ab(caplog, monkeypatch):
    monkeypatch.setattr(settings, "jwt_secret", "")
    texte = await _start(caplog)  # kein Abbruch
    assert len(texte) == 1
    assert "Anmeldung nicht möglich" in texte[0] and "ROOMR_JWT_SECRET" in texte[0]


async def test_start_ohne_anmeldeweg_nennt_alle_fehlenden_variablen(caplog, monkeypatch):
    for feld in ("device_token", "admin_user", "admin_password_salt", "admin_password_hash"):
        monkeypatch.setattr(settings, feld, "")
    texte = await _start(caplog)
    assert len(texte) == 1 and "Anmeldung nicht möglich" in texte[0]
    for name in ("ROOMR_DEVICE_TOKEN", "ROOMR_ADMIN_USER", "ROOMR_ADMIN_PASSWORD_SALT", "ROOMR_ADMIN_PASSWORD_HASH"):
        assert name in texte[0]
    assert "ROOMR_JWT_SECRET" not in texte[0]  # gesetzt, also nicht als fehlend genannt


async def test_start_mit_vollstaendiger_konfiguration_warnt_nicht(caplog):
    assert await _start(caplog) == []


async def test_start_nur_admin_login_ohne_geraete_token_warnt_nicht(caplog, monkeypatch):
    # Admin-Login ist der Pflichtweg, das Geräte-Token nur für die App
    monkeypatch.setattr(settings, "device_token", "")
    assert await _start(caplog) == []


async def test_start_nur_geraete_token_warnt_admin_login_nicht_eingerichtet(caplog, monkeypatch):
    for feld in ("admin_user", "admin_password_salt", "admin_password_hash"):
        monkeypatch.setattr(settings, feld, "")
    texte = await _start(caplog)
    assert len(texte) == 1
    t = texte[0]
    assert "Admin-Login nicht eingerichtet" in t
    for name in ("ROOMR_ADMIN_USER", "ROOMR_ADMIN_PASSWORD_SALT", "ROOMR_ADMIN_PASSWORD_HASH"):
        assert name in t
    assert "Geräte-Token" in t  # Hinweis: Anmeldung geht nur so
    assert "nicht möglich" not in t  # wäre falsch: die App kann sich anmelden
    assert "ROOMR_DEVICE_TOKEN" not in t and "ROOMR_JWT_SECRET" not in t  # beide gesetzt


@pytest.mark.parametrize("feld,name", [
    ("admin_user", "ROOMR_ADMIN_USER"),
    ("admin_password_salt", "ROOMR_ADMIN_PASSWORD_SALT"),
    ("admin_password_hash", "ROOMR_ADMIN_PASSWORD_HASH"),
])
async def test_start_admin_login_unvollstaendig_nennt_nur_die_fehlende(caplog, monkeypatch, feld, name):
    monkeypatch.setattr(settings, feld, "")
    texte = await _start(caplog)
    assert len(texte) == 1 and "Admin-Login nicht eingerichtet" in texte[0]
    assert name in texte[0] and "nicht möglich" not in texte[0]
    for anderer in ("ROOMR_ADMIN_USER", "ROOMR_ADMIN_PASSWORD_SALT", "ROOMR_ADMIN_PASSWORD_HASH"):
        if anderer != name:
            assert anderer not in texte[0]


async def test_start_ohne_geheimnis_und_ohne_admin_login_bleibt_anmeldung_nicht_moeglich(caplog, monkeypatch):
    # fehlendes Geheimnis hat Vorrang: dann geht auch das Geräte-Token nicht
    monkeypatch.setattr(settings, "jwt_secret", "")
    monkeypatch.setattr(settings, "admin_user", "")
    texte = await _start(caplog)
    assert len(texte) == 1 and "Anmeldung nicht möglich" in texte[0] and "ROOMR_JWT_SECRET" in texte[0]


async def test_passwortversuch_bei_unvollstaendigem_admin_login_bleibt_500_err_auth_config(client, monkeypatch):
    # die Antworten ändern sich nicht (kein Wechsel auf 401), auch wenn das Geräte-Token gesetzt ist
    monkeypatch.setattr(settings, "admin_password_hash", "")
    async with client as c:
        r = await c.post("/api/auth/token", json={"username": TEST_ADMIN_USER, "password": "egal"})
        r_geraet = await c.post("/api/auth/token", json={"device_token": os.environ["ROOMR_DEVICE_TOKEN"]})
    assert r.status_code == 500 and _code(r) == "ERR_AUTH_CONFIG"
    assert r_geraet.status_code == 200  # Geräte-Token meldet weiter an
