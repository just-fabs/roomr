"""Login-Endpoint: Admin-Zugangsdaten aus .env gegen ein JWT tauschen (Einzelnutzer, KISS)."""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.core.auth import issue_access_token, verify_password
from app.settings import settings

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginRequest(BaseModel):
    username: str
    password: str


@router.post("/token")
def login(body: LoginRequest):
    if not settings.admin_user or not settings.admin_password_hash:
        raise HTTPException(500, "Admin-Login nicht konfiguriert (ROOMR_ADMIN_USER/-HASH fehlen in .env)")
    ok = body.username == settings.admin_user and verify_password(
        body.password, settings.admin_password_salt, settings.admin_password_hash
    )
    if not ok:
        raise HTTPException(401, "Falscher Benutzername oder Passwort")
    return {"access_token": issue_access_token(1), "token_type": "bearer"}
