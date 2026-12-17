"""Anmeldung: Zeichen außerhalb von ASCII ergeben 401 (nie 500), Passwortprüfung läuft immer.

Kein Zeit-Test (wackelt auf dem Pi): stattdessen wird belegt, dass ``verify_password`` auch bei
falschem Benutzernamen aufgerufen wird.
"""
import json
import os
from collections import defaultdict

import httpx
import pytest

from app.settings import settings

TEST_ADMIN_USER = "test-admin"
TEST_ADMIN_PASSWORD = "test-passwort-nicht-echt"

# Umlaut, Emoji, einzelnes Surrogat (so kann es per JSON ankommen)
UNGEWOEHNLICH = ["Täst", "😀", "p\u00e4ss-😀", "\ud800", "ß" * 40]


async def _post(c, body: dict):
    # JSON selbst bauen (ensure_ascii): httpx kann ein einzelnes Surrogat sonst nicht senden,
    # der Server bekommt es aber genau so ("\\ud800" im JSON-Text)
    return await c.post("/api/auth/token", content=json.dumps(body),
                        headers={"Content-Type": "application/json"})


@pytest.fixture
def client(monkeypatch):
    from app.main import app
    from app.routers import auth as auth_router
    monkeypatch.setattr(auth_router, "_login_attempts", defaultdict(list))
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")


@pytest.mark.parametrize("wert", UNGEWOEHNLICH)
async def test_geraete_token_mit_nicht_ascii_ist_401(client, wert):
    async with client as c:
        r = await _post(c, {"device_token": wert})
    assert r.status_code == 401


@pytest.mark.parametrize("wert", UNGEWOEHNLICH)
async def test_benutzername_mit_nicht_ascii_ist_401(client, wert):
    async with client as c:
        r = await _post(c, {"username": wert, "password": "falsch"})
    assert r.status_code == 401


@pytest.mark.parametrize("wert", UNGEWOEHNLICH)
async def test_passwort_mit_nicht_ascii_ist_401(client, wert):
    async with client as c:
        r = await _post(c, {"username": TEST_ADMIN_USER, "password": wert})
    assert r.status_code == 401


async def test_nicht_ascii_im_konfigurierten_wert_stoert_nicht(client, monkeypatch):
    # Geräte-Token und Benutzername der Konfiguration selbst mit Umlaut: richtig meldet an, falsch nicht
    monkeypatch.setattr(settings, "device_token", "tökën-😀")
    monkeypatch.setattr(settings, "admin_user", "ädmin")
    async with client as c:
        ok_geraet = await _post(c, {"device_token": "tökën-😀"})
        falsch_geraet = await _post(c, {"device_token": "token-x"})
        ok_user = await _post(c, {"username": "ädmin", "password": TEST_ADMIN_PASSWORD})
        falsch_user = await _post(c, {"username": "admin", "password": TEST_ADMIN_PASSWORD})
    assert ok_geraet.status_code == 200 and ok_user.status_code == 200
    assert falsch_geraet.status_code == 401 and falsch_user.status_code == 401


async def test_richtige_zugangsdaten_melden_weiter_an(client):
    async with client as c:
        r1 = await _post(c, {"username": TEST_ADMIN_USER, "password": TEST_ADMIN_PASSWORD})
        r2 = await _post(c, {"device_token": os.environ["ROOMR_DEVICE_TOKEN"]})
        r3 = await _post(c, {"username": TEST_ADMIN_USER, "password": "falsch"})
    assert r1.status_code == 200 and r2.status_code == 200 and r3.status_code == 401


async def test_passwortpruefung_laeuft_auch_bei_falschem_benutzer(client, monkeypatch):
    from app.routers import auth as auth_router
    aufrufe = []
    echt = auth_router.verify_password

    def spion(pw, salt, h):
        aufrufe.append(pw)
        return echt(pw, salt, h)

    monkeypatch.setattr(auth_router, "verify_password", spion)
    async with client as c:
        falsch = await _post(c, {"username": "falscher-benutzer", "password": TEST_ADMIN_PASSWORD})
    assert falsch.status_code == 401  # richtiges Passwort, falscher Benutzer: trotzdem abgewiesen
    assert aufrufe == [TEST_ADMIN_PASSWORD]


async def test_eingabepruefung_und_konfigpruefung_bleiben_vor_der_passwortpruefung(client, monkeypatch):
    from app.routers import auth as auth_router
    aufrufe = []
    monkeypatch.setattr(auth_router, "verify_password", lambda *a: aufrufe.append(a) or True)
    async with client as c:
        leer = await _post(c, {"username": "x"})
        monkeypatch.setattr(settings, "admin_password_hash", "")
        ohne_cfg = await _post(c, {"username": "x", "password": "y"})
    assert leer.status_code == 400
    assert ohne_cfg.status_code == 500
    assert aufrufe == []
