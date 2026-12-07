from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    environment: Literal["development", "testing", "production"] = "development"
    database_url: str = "sqlite:///var/raiz-beauty.sqlite3"
    secret_key: SecretStr
    app_origin: str = "http://localhost:3000"
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_from: str = ""
    smtp_username: str = ""
    smtp_password: SecretStr = SecretStr("")
    smtp_allowed_hosts: str = ""
    backup_dir: Path = Path.home() / ".raizbeauty" / "backups"
    backup_limit_mib: int = Field(default=1024, ge=128, le=32768)
    invitation_ttl_hours: int = Field(default=72, ge=1, le=720)
    test_mailbox: Path | None = None

    @property
    def secure(self) -> bool:
        return self.environment == "production"

    @property
    def smtp_available(self) -> bool:
        return bool(self.smtp_host) and self.environment != "testing"

    @model_validator(mode="after")
    def validate_environment(self):
        if len(self.secret_key.get_secret_value()) < 32:
            raise ValueError("SECRET_KEY debe tener al menos 32 caracteres.")
        origin = urlsplit(self.app_origin)
        if (
            origin.scheme not in {"http", "https"}
            or not origin.hostname
            or origin.username
            or origin.path
            or origin.query
            or origin.fragment
        ):
            raise ValueError("APP_ORIGIN debe ser un origen HTTP(S) sin ruta.")
        if self.secure and origin.scheme != "https":
            raise ValueError("Producción requiere HTTPS.")
        if self.secure and self.smtp_host and not self.smtp_from:
            raise ValueError("Configura SMTP_FROM para usar SMTP en producción.")
        if (
            self.environment == "testing"
            and self.database_url == "sqlite:///var/raiz-beauty.sqlite3"
        ):
            raise ValueError("Configura una base de datos exclusiva para pruebas.")
        return self

    def db_url(self):
        url = make_url(self.database_url)
        if url.get_backend_name() == "sqlite" and url.database not in (None, "", ":memory:"):
            path = (ROOT / url.database).resolve()
            path.parent.mkdir(parents=True, exist_ok=True)
            return url.set(database=path.as_posix())
        return url


@lru_cache
def settings() -> Settings:
    return Settings()
