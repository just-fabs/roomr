"""FastAPI-App-Fabrik für Roomr."""
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.routers import health, rooms


@asynccontextmanager
async def lifespan(app: FastAPI):
    import os
    from app.settings import settings
    os.makedirs(settings.upload_dir, exist_ok=True)
    yield


app = FastAPI(title="Roomr Backend", version="0.1.0", lifespan=lifespan)


@app.exception_handler(Exception)
async def unhandled_error_handler(request: Request, exc: Exception):
    # Keine Secrets/Stack in Antworten leaken
    return JSONResponse(status_code=500, content={"error": {"code": "ERR_INTERNAL", "message": "Interner Fehler", "details": {}}})


app.include_router(health.router)
app.include_router(rooms.router)
