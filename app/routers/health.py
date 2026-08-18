"""Health-Router."""
import time

from fastapi import APIRouter

router = APIRouter(tags=["meta"])

_START = time.time()


@router.get("/health")
async def health():
    return {"status": "ok", "version": "0.1.0", "uptime_s": int(time.time() - _START)}


@router.get("/meta")
async def meta():
    return {"api_version": "v1", "server_version": "0.1.0"}
