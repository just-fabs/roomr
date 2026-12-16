"""FastAPI-App-Fabrik für Roomr."""
import json
import logging
import math
import os
import re
from contextlib import asynccontextmanager

import httpx
import jwt as pyjwt
from fastapi import FastAPI, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from app.core.auth import missing_admin_config, missing_login_config, verify_token
from app.core.errors import AuthConfigError, VisionConfigError
from app.core.uploads import ALLOWED_IMAGE_EXTS
from app.routers import auth, health, rooms
from app.settings import settings


def _bearer_token(scope) -> str | None:
    """Bearer-Token aus dem Authorization-Header ODER — weil <Image>/RN keinen Header
    mitschicken kann — aus dem `token`-Query-Param."""
    headers = dict(scope.get("headers") or [])
    auth_header = headers.get(b"authorization")
    if auth_header and auth_header.startswith(b"Bearer "):
        return auth_header[len(b"Bearer "):].decode()
    for part in (scope.get("query_string") or b"").decode().split("&"):
        if part.startswith("token="):
            return part[len("token="):]
    return None


class ImageOnlyStaticFiles(StaticFiles):
    """Liefert unter /uploads nur Bilddateien an angemeldete Clients aus (S1: sonst
    wären Foto-URLs im ganzen Tailnet ohne Login abrufbar/enumerierbar).

    Pfad-Traversal ist bereits durch StaticFiles selbst verhindert; das hier
    filtert zusätzlich nach Dateityp und verlangt ein gültiges JWT (Header oder Query).
    """

    async def get_response(self, path, scope):
        if os.path.splitext(path)[1].lower() not in ALLOWED_IMAGE_EXTS:
            return PlainTextResponse("Not Found", status_code=404)
        token = _bearer_token(scope)
        if not token:
            return PlainTextResponse("Nicht angemeldet — Token fehlt", status_code=401)
        try:
            verify_token(token)
        except AuthConfigError as e:
            # ohne Geheimnis nie ausliefern; Meldung nennt nur Variablennamen
            return PlainTextResponse(str(e), status_code=500)
        except pyjwt.PyJWTError:
            return PlainTextResponse("Ungültiges oder abgelaufenes Token", status_code=401)
        return await super().get_response(path, scope)


os.makedirs(settings.upload_dir, exist_ok=True)


@asynccontextmanager
async def lifespan(app: FastAPI):
    import os
    from app.settings import settings
    os.makedirs(settings.upload_dir, exist_ok=True)
    from app.db import init_db
    init_db()  # legt Tabellen an, wenn Datenbank neu/leer ist
    fehlt = missing_login_config()
    if fehlt:
        # kein Abbruch: nur die Anmeldung braucht die Werte, der Rest startet weiter
        logging.getLogger("roomr").warning(
            "Anmeldung nicht möglich, es fehlen: %s. Anfragen zur Anmeldung antworten mit 500 ERR_AUTH_CONFIG.",
            "; ".join(fehlt))
    elif missing_admin_config():
        # Geheimnis und Geräte-Token sind da, nur der Admin-Login fehlt: die App meldet sich weiter an
        logging.getLogger("roomr").warning(
            "Admin-Login nicht eingerichtet, es fehlen: %s. Die Anmeldung geht nur per Geräte-Token.",
            "; ".join(missing_admin_config()))
    yield


app = FastAPI(title="Roomr Backend", version="0.1.0", lifespan=lifespan)


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    # Router wirft HTTPException(400/404, "klarer Text") — ohne diesen Handler
    # liefert FastAPI nur {"detail": ...}, aber der Mobile-Client liest error.message
    # (siehe die anderen Handler unten), wodurch die klare Meldung verloren ging.
    return JSONResponse(status_code=exc.status_code, content={"error": {"code": "ERR_REQUEST", "message": exc.detail, "details": {}}})


def _finite_safe(v):
    """Ersetzt NaN/Infinity (nicht als JSON ausgebbar) rekursiv durch Text."""
    if isinstance(v, float) and not math.isfinite(v):
        return "NaN" if math.isnan(v) else ("Infinity" if v > 0 else "-Infinity")
    if isinstance(v, str):
        # einzelne Surrogate (z.B. "\ud800") lassen sich nicht als UTF-8 ausgeben (B-16)
        return re.sub("[\ud800-\udfff]", "\ufffd", v)
    if isinstance(v, dict):
        return {_finite_safe(k): _finite_safe(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_finite_safe(x) for x in v]
    return v


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError):
    # FastAPI-Standardform {"detail": [...]}, aber NaN/Infinity in input/ctx würden die
    # JSON-Ausgabe sprengen (-> 500). Darum vorher durch Text ersetzen (B-04).
    return JSONResponse(status_code=422, content=jsonable_encoder({"detail": _finite_safe(exc.errors())}))


@app.exception_handler(httpx.HTTPError)
async def vision_upstream_error_handler(request: Request, exc: httpx.HTTPError):
    # KI-Dienst nicht erreichbar oder hat Fehler geliefert -> klare 502 statt undurchsichtigem 500
    detail = f"HTTP {exc.response.status_code}: {exc.response.text[:300]}" if isinstance(exc, httpx.HTTPStatusError) else str(exc)
    return JSONResponse(status_code=502, content={"error": {"code": "ERR_VISION_UPSTREAM", "message": f"KI-Dienst nicht erreichbar: {detail}", "details": {}}})


@app.exception_handler(VisionConfigError)
async def vision_config_error_handler(request: Request, exc: VisionConfigError):
    # KI-Key, -URL oder -Modell nicht konfiguriert (ROOMR_AI_*); andere RuntimeErrors -> ERR_INTERNAL
    return JSONResponse(status_code=502, content={"error": {"code": "ERR_VISION_CONFIG", "message": str(exc), "details": {}}})


@app.exception_handler(AuthConfigError)
async def auth_config_error_handler(request: Request, exc: AuthConfigError):
    # Anmelde-Konfiguration fehlt (Server-Fehler, kein Dienst dahinter -> 500). Nur Variablennamen.
    return JSONResponse(status_code=500, content={"error": {"code": "ERR_AUTH_CONFIG", "message": str(exc), "details": {}}})


@app.exception_handler(json.JSONDecodeError)
async def vision_bad_json_handler(request: Request, exc: json.JSONDecodeError):
    # KI-Antwort war kein valides JSON
    return JSONResponse(status_code=502, content={"error": {"code": "ERR_VISION_RESPONSE", "message": "KI-Dienst hat kein valides JSON geliefert", "details": {}}})


@app.exception_handler(Exception)
async def unhandled_error_handler(request: Request, exc: Exception):
    # Keine Secrets/Stack in Antworten leaken
    return JSONResponse(status_code=500, content={"error": {"code": "ERR_INTERNAL", "message": "Interner Fehler", "details": {}}})


app.mount("/uploads", ImageOnlyStaticFiles(directory=settings.upload_dir, html=False), name="uploads")

app.include_router(health.router)
app.include_router(auth.router)
app.include_router(rooms.router)
