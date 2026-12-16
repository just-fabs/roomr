"""JWT-Auth-Core für Roomr (schlanke JWT-Anmeldung)."""
import datetime as dt
import hashlib
import os
import secrets

import jwt as pyjwt
from fastapi import Header, HTTPException

from app.core.errors import AuthConfigError
from app.settings import settings

_ALGO = "HS256"


def _secret() -> str:
    # Produktionspflicht: ROOMR_JWT_SECRET in .env. Kein unsicherer Fallback.
    if not settings.jwt_secret:
        raise AuthConfigError("Anmelde-Konfiguration unvollständig: ROOMR_JWT_SECRET setzen (Umgebung oder .env)")
    return settings.jwt_secret


def missing_login_config() -> list[str]:
    """Namen der fehlenden Anmelde-Variablen (nie Werte). Leer = Anmeldung möglich.

    Das JWT-Geheimnis ist immer Pflicht; dazu mindestens ein Anmeldeweg: Geräte-Token
    oder vollständiger Admin-Login (Benutzer, Salt, Hash).
    """
    fehlt = []
    if not settings.jwt_secret:
        fehlt.append("ROOMR_JWT_SECRET")
    if not settings.device_token:
        fehlt_admin = missing_admin_config()
        if fehlt_admin:
            fehlt.append("ROOMR_DEVICE_TOKEN oder " + ", ".join(fehlt_admin))
    return fehlt


def missing_admin_config() -> list[str]:
    return [name for name, wert in (
        ("ROOMR_ADMIN_USER", settings.admin_user),
        ("ROOMR_ADMIN_PASSWORD_SALT", settings.admin_password_salt),
        ("ROOMR_ADMIN_PASSWORD_HASH", settings.admin_password_hash),
    ) if not wert]


def _now() -> int:
    return int(dt.datetime.now(dt.timezone.utc).timestamp())


def hash_password(pw: str, salt: str | None = None) -> tuple[str, str]:
    salt = salt or secrets.token_hex(16)
    # surrogatepass: ein einzelnes Surrogat aus JSON (z. B. "\ud800") darf keinen 500 auslösen
    h = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8", "surrogatepass"), salt.encode(), 100_000).hex()
    return salt, h


def constant_time_equals(a: str, b: str) -> bool:
    """Vergleich in konstanter Zeit über die UTF-8-Bytes.

    ``secrets.compare_digest`` wirft bei str mit Nicht-ASCII-Zeichen (Umlaut, Emoji) einen
    TypeError; Bytes vergleichen geht immer. ``surrogatepass`` fängt einzelne Surrogate ab.
    """
    return secrets.compare_digest(a.encode("utf-8", "surrogatepass"), b.encode("utf-8", "surrogatepass"))


def verify_password(pw: str, salt: str, expected_hash: str) -> bool:
    _, h = hash_password(pw, salt)
    return constant_time_equals(h, expected_hash)


def verify_device_token(token: str) -> bool:
    """Statisches Geräte-Token (Einzelnutzer/Tailnet) — Alternative zu Benutzername/Passwort,
    damit das Mobile-App-Bundle nie das Admin-Passwort im Klartext enthalten muss."""
    return bool(settings.device_token) and constant_time_equals(token, settings.device_token)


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
