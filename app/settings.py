"""Pydantic-Settings für das Roomr-Backend."""
import os

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


_REPO_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ROOMR_", env_file=".env", extra="ignore",
                                      env_ignore_empty=True)  # leerer Wert = Default (E13)

    host: str = "127.0.0.1"
    port: int = 8790

    # Auth
    jwt_secret: str = ""  # aus .env; Produktionspflicht
    admin_user: str = ""
    admin_password_salt: str = ""
    admin_password_hash: str = ""
    device_token: str = ""  # statisches Geräte-Token fürs Mobile-App-Bundle (ersetzt Klartext-Passwort dort)

    # Speicher
    # ROOMR_DATA_DIR: Default <Repo>/data. Darunter liegen roomr.db und uploads/.
    data_dir: str = os.path.join(_REPO_DIR, "data")
    # ROOMR_UPLOAD_DIR: Default <data_dir>/uploads (leer = Default).
    upload_dir: str = ""

    # Cloud-KI (DeepSeek, serverseitig). Key zuerst aus ROOMR_DEEPSEEK_API_KEY, sonst
    # Rückfall auf $HERMES_HOME/.env (DEEPSEEK_API_KEY). NIE im Repo. model_ids: app/core/vision.py.
    deepseek_api_key: str = ""

    # Möbel-/Kauf-API (Phase 3)
    moebel_api_key: str = ""

    @model_validator(mode="after")
    def _default_upload_dir(self):
        if not self.upload_dir:
            self.upload_dir = os.path.join(self.data_dir, "uploads")
        return self


settings = Settings()
