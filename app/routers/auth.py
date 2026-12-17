"""Login-Endpoint: Admin-Zugangsdaten ODER Geräte-Token aus .env gegen ein JWT tauschen (Einzelnutzer, KISS)."""
import time
from collections import defaultdict

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from app.core.auth import issue_access_token, missing_admin_config, constant_time_equals, verify_device_token, verify_password
from app.core.errors import AuthConfigError
from app.settings import settings

router = APIRouter(prefix="/api/auth", tags=["auth"])

# In-Memory-Throttle gegen Brute-Force (Einzelprozess-Deployment, KISS — kein Redis nötig).
# ponytail: Dict wächst mit jeder neuen IP und wird nie geräumt; bei diesem Single-User-
# Tailnet-Traffic vernachlässigbar, TTL/Cleanup nachrüsten falls das je ein Problem wird.
_LOGIN_WINDOW_S = 60
_LOGIN_MAX_ATTEMPTS = 5
_login_attempts: dict[str, list[float]] = defaultdict(list)


def _check_rate_limit(ip: str) -> None:
    now = time.monotonic()
    recent = [t for t in _login_attempts[ip] if now - t < _LOGIN_WINDOW_S]
    recent.append(now)
    _login_attempts[ip] = recent
    if len(recent) > _LOGIN_MAX_ATTEMPTS:
        raise HTTPException(429, "Zu viele Login-Versuche — kurz warten und erneut probieren")


class LoginRequest(BaseModel):
    username: str | None = None
    password: str | None = None
    device_token: str | None = None


@router.post("/token")
def login(body: LoginRequest, request: Request):
    _check_rate_limit(request.client.host if request.client else "unknown")

    if body.device_token:
        if not verify_device_token(body.device_token):
            raise HTTPException(401, "Ungültiges Geräte-Token")
        return {"access_token": issue_access_token(1), "token_type": "bearer"}

    fehlt = missing_admin_config()
    if fehlt:
        raise AuthConfigError(f"Admin-Login nicht konfiguriert: {', '.join(fehlt)} setzen (Umgebung oder .env)")
    if not body.username or not body.password:
        raise HTTPException(400, "Benutzername/Passwort oder Geräte-Token erforderlich")
    # Beide Prüfungen laufen immer und werden ohne Kurzschluss verknüpft (&, nicht and):
    # sonst ließe sich ein richtiger Benutzername an der Antwortzeit erkennen (PBKDF2 ≈ 25 ms).
    user_ok = constant_time_equals(body.username, settings.admin_user)
    pw_ok = verify_password(body.password, settings.admin_password_salt, settings.admin_password_hash)
    ok = user_ok & pw_ok
    if not ok:
        raise HTTPException(401, "Falscher Benutzername oder Passwort")
    return {"access_token": issue_access_token(1), "token_type": "bearer"}
