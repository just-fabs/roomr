"""Pydantic-Settings für das Roomr-Backend."""
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ROOMR_", env_file=".env", extra="ignore")

    host: str = "127.0.0.1"
    port: int = 8790

    # Auth
    jwt_secret: str = ""  # aus .env; Produktionspflicht
    admin_user: str = ""
    admin_password_salt: str = ""
    admin_password_hash: str = ""
    device_token: str = ""  # statisches Geräte-Token fürs Mobile-App-Bundle (ersetzt Klartext-Passwort dort)

    # Speicher
    upload_dir: str = "/home/fabs/roomr/data/uploads"

    # Cloud-KI (DeepSeek, serverseitig). Key kommt aus ~/.hermes/.env (DEEPSEEK_API_KEY),
    # NIE aus diesem App-Repo. model_ids liegen fest in app/core/vision.py.

    # Möbel-/Kauf-API (Phase 3)
    moebel_api_key: str = ""


settings = Settings()
