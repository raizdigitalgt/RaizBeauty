from secrets import token_urlsafe

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from alembic import command
from app.cli import catalog, create_superadmin, demo
from app.core.config import settings
from app.database.connection import engine

PASSWORD = "Pruebas Raíz Beauty 2026"
HEADERS = {"Origin": "http://localhost:3000", "X-Raiz-Request": "1"}
API = "/api/v1"


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "testing")
    monkeypatch.setenv("APP_ORIGIN", HEADERS["Origin"])
    monkeypatch.setenv("DATABASE_URL", "sqlite:///" + (tmp_path / "test.sqlite3").as_posix())
    monkeypatch.setenv("SECRET_KEY", token_urlsafe(48))
    settings.cache_clear()
    engine.cache_clear()
    from app.main import create_app

    command.upgrade(Config("alembic.ini"), "head")
    with Session(engine()) as db, db.begin():
        catalog(db)
        demo(db, PASSWORD)
        create_superadmin(db, "plataforma@example.com", "plataforma", "Plataforma local", PASSWORD)
    yield create_app()
    engine().dispose()
    engine.cache_clear()
    settings.cache_clear()


@pytest.fixture
def client(app):
    with TestClient(app, base_url="http://localhost:3000", headers=HEADERS) as test:
        yield test


def login(client, username="propietario.bella-studio", password=PASSWORD, **extra):
    return client.post(
        API + "/auth/login", json={"identifier": username, "password": password, **extra}
    )
