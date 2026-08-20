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

    # Cloud-KI (Vision)
    # z.B. OpenRouter oder direkter Provider. Key bleibt serverseitig.
    openai_api_key: str = ""          # für GPT-4o-Vision
    vision_model: str = "gpt-4o"

    # Möbel-/Kauf-API (Phase 3)
    moebel_api_key: str = ""


settings = Settings()
