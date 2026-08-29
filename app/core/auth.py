"""JWT-Auth-Core für Roomr (vereinfacht nach hermes-dashboard-Muster)."""
import datetime as dt
import hashlib
import os
import secrets

import jwt as pyjwt
from fastapi import Header, HTTPException

from app.settings import settings

_ALGO = "HS256"


def _secret() -> str:
    # Produktionspflicht: ROOMR_JWT_SECRET in .env. Kein unsicherer Fallback.
    if not settings.jwt_secret:
        raise RuntimeError("ROOMR_JWT_SECRET fehlt in .env")
    return settings.jwt_secret


def _now() -> int:
    return int(dt.datetime.now(dt.timezone.utc).timestamp())


def hash_password(pw: str, salt: str | None = None) -> tuple[str, str]:
    salt = salt or secrets.token_hex(16)
    h = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), 100_000).hex()
    return salt, h


def verify_password(pw: str, salt: str, expected_hash: str) -> bool:
    _, h = hash_password(pw, salt)
    return secrets.compare_digest(h, expected_hash)


def verify_device_token(token: str) -> bool:
    """Statisches Geräte-Token (Einzelnutzer/Tailnet) — Alternative zu Benutzername/Passwort,
    damit das Mobile-App-Bundle nie das Admin-Passwort im Klartext enthalten muss."""
    return bool(settings.device_token) and secrets.compare_digest(token, settings.device_token)


def issue_access_token(user_id: int) -> str:
    return pyjwt.encode(
        {"sub": str(user_id), "scope": "access", "iat": _now(), "exp": _now() + 3600},
        _secret(), algorithm=_ALGO,
    )


def verify_token(token: str, expected_scope: str = "access") -> dict:
    payload = pyjwt.decode(token, _secret(), algorithms=[_ALGO], options={"require": ["exp"]})
    # Scope-Prüfung wirklich durchsetzen (nicht nur signieren): ein Token mit anderem
    # Scope-Claim (z.B. künftig ein Refresh-Token) darf hier nicht als "access" passieren.
    if payload.get("scope") != expected_scope:
        raise pyjwt.InvalidTokenError(f"Unerwarteter Token-Scope: {payload.get('scope')!r}")
    return payload


def require_auth(authorization: str | None = Header(default=None)) -> dict:
    """FastAPI-Dependency: schützt Routen mit `Authorization: Bearer <jwt>`."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "Nicht angemeldet — Bearer-Token fehlt")
    token = authorization.removeprefix("Bearer ")
    try:
        return verify_token(token)
    except pyjwt.PyJWTError:
        raise HTTPException(401, "Ungültiges oder abgelaufenes Token")
