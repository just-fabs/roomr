"""FastAPI-App-Fabrik für Roomr."""
import json
import os
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from app.routers import auth, health, rooms
from app.settings import settings


class ImageOnlyStaticFiles(StaticFiles):
    """Liefert unter /uploads nur Bilddateien aus (Whitelist), sonst 404.

    Pfad-Traversal ist bereits durch StaticFiles selbst verhindert; das hier
    filtert zusätzlich nach Dateityp, unabhängig davon, was beim Upload landete.
    """
    _ALLOWED_EXT = {".jpg", ".jpeg", ".png", ".webp"}

    async def get_response(self, path, scope):
        if os.path.splitext(path)[1].lower() not in self._ALLOWED_EXT:
            return PlainTextResponse("Not Found", status_code=404)
        return await super().get_response(path, scope)


os.makedirs(settings.upload_dir, exist_ok=True)


@asynccontextmanager
async def lifespan(app: FastAPI):
    import os
    from app.settings import settings
    os.makedirs(settings.upload_dir, exist_ok=True)
    from app.db import init_db
    init_db()  # legt Tabellen an, wenn Datenbank neu/leer ist
    yield


app = FastAPI(title="Roomr Backend", version="0.1.0", lifespan=lifespan)


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    # Router wirft HTTPException(400/404, "klarer Text") — ohne diesen Handler
    # liefert FastAPI nur {"detail": ...}, aber der Mobile-Client liest error.message
    # (siehe die anderen Handler unten), wodurch die klare Meldung verloren ging.
    return JSONResponse(status_code=exc.status_code, content={"error": {"code": "ERR_REQUEST", "message": exc.detail, "details": {}}})


@app.exception_handler(httpx.HTTPError)
async def vision_upstream_error_handler(request: Request, exc: httpx.HTTPError):
    # OpenRouter/KI-Dienst nicht erreichbar oder hat Fehler geliefert -> klare 502 statt undurchsichtigem 500
    detail = f"HTTP {exc.response.status_code}: {exc.response.text[:300]}" if isinstance(exc, httpx.HTTPStatusError) else str(exc)
    return JSONResponse(status_code=502, content={"error": {"code": "ERR_VISION_UPSTREAM", "message": f"KI-Dienst nicht erreichbar: {detail}", "details": {}}})


@app.exception_handler(RuntimeError)
async def vision_config_error_handler(request: Request, exc: RuntimeError):
    # z.B. OpenRouter-Key fehlt in ~/.hermes/.env
    return JSONResponse(status_code=502, content={"error": {"code": "ERR_VISION_CONFIG", "message": str(exc), "details": {}}})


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
