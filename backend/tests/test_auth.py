from datetime import timedelta
from email import policy
from email.parser import BytesParser
from uuid import uuid4

import jwt
import pyotp
from conftest import API, HEADERS, PASSWORD, login
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import key
from app.database.base import utcnow
from app.database.connection import engine
from app.modules.users.models import User


def test_login_access_and_logout(client):
    response = login(client, "propietario.bella-studio@example.com")
    assert response.status_code == 200
    assert response.json()["area"] == "tenant"
    assert "HttpOnly" in response.headers["set-cookie"]
    assert client.get(API + "/auth/me").json()["tenant"]["name"] == "Bella Studio"
    assert client.post(API + "/auth/logout").status_code == 200
    assert client.get(API + "/auth/me").status_code == 401
    assert client.post(API + "/auth/refresh").status_code == 401


def test_invalid_credentials_and_temporary_lockout(client):
    assert login(client, "cuenta-desconocida", "incorrecta").status_code == 401
    for _ in range(7):
        assert login(client, password="incorrecta").status_code == 401
    response = login(client)
    assert response.status_code == 429
    assert "retry-after" in response.headers


def test_disabled_user(client):
    with Session(engine()) as db, db.begin():
        db.scalar(select(User).where(User.username == "propietario.bella-studio")).active = False
    assert login(client).status_code == 401


def test_expired_access_and_refresh_rotation(client):
    assert login(client).status_code == 200
    raw = client.cookies["rb_refresh"]
    claims = jwt.decode(
        client.cookies["rb_access"], key("jwt"), algorithms=["HS256"], audience="raiz-api"
    )
    claims["exp"] = utcnow() - timedelta(seconds=1)
    client.cookies.set(
        "rb_access",
        jwt.encode(claims, key("jwt"), algorithm="HS256"),
        domain="localhost.local",
        path="/",
    )
    assert client.get(API + "/auth/me").status_code == 401
    assert client.post(API + "/auth/refresh").status_code == 200
    assert client.cookies["rb_refresh"] != raw
    assert client.get(API + "/auth/me").status_code == 200
    with TestClient(client.app, base_url="http://localhost:3000", headers=HEADERS) as second:
        second.cookies.set("rb_refresh", raw)
        assert second.post(API + "/auth/refresh").status_code == 401
    assert client.get(API + "/auth/me").status_code == 401


def test_sessions_can_only_be_revoked_by_owner(client):
    assert login(client).status_code == 200
    with TestClient(client.app, base_url="http://localhost:3000", headers=HEADERS) as second:
        assert login(second).status_code == 200
        rows = client.get(API + "/auth/sessions").json()
        assert len(rows) == 2
        assert client.delete(API + "/auth/sessions/" + str(uuid4())).status_code == 404
        assert (
            client.delete(
                API + "/auth/sessions/" + next(row["id"] for row in rows if not row["current"])
            ).status_code
            == 200
        )
        assert second.get(API + "/auth/me").status_code == 401
        assert client.get(API + "/auth/me").status_code == 200
    own = client.get(API + "/auth/sessions").json()[0]["id"]
    assert client.delete(API + "/auth/sessions/" + own).status_code == 200
    assert client.get(API + "/auth/me").status_code == 401


def test_reset_password_is_one_use_and_revokes_sessions(client, monkeypatch):
    from app.modules.auth import account

    sent = []
    monkeypatch.setattr(account, "deliver", lambda *args: sent.append(args))
    assert login(client).status_code == 200
    existing = client.post(
        API + "/auth/forgot-password", json={"email": "propietario.bella-studio@example.com"}
    )
    unknown = client.post(API + "/auth/forgot-password", json={"email": "desconocido@example.com"})
    assert existing.json() == unknown.json() == {"ok": True}
    assert len(sent) == 1
    token = sent[0][-1]
    changed = "La contraseña nueva de prueba"
    body = {"token": token, "password": changed}
    assert client.post(API + "/auth/reset-password", json=body).status_code == 200
    assert client.post(API + "/auth/reset-password", json=body).status_code == 400
    assert client.get(API + "/auth/me").status_code == 401
    assert login(client, password=changed).status_code == 200
    assert login(client).status_code == 401


def test_email_verification_and_change_password(client, monkeypatch):
    from app.modules.auth import account

    sent = []
    monkeypatch.setattr(account, "deliver", lambda *args: sent.append(args))
    with Session(engine()) as db, db.begin():
        db.scalar(
            select(User).where(User.username == "propietario.bella-studio")
        ).verified_at = None
    assert login(client).status_code == 401
    assert (
        client.post(
            API + "/auth/request-verification",
            json={"email": "propietario.bella-studio@example.com"},
        ).status_code
        == 200
    )
    assert client.post(API + "/auth/verify-email", json={"token": sent[0][-1]}).status_code == 200
    assert login(client).status_code == 200
    new_password = " Nueva contraseña de prueba "
    assert (
        client.post(
            API + "/auth/change-password",
            json={
                "current_password": "incorrecta",
                "password": new_password,
            },
        ).status_code
        == 400
    )
    assert (
        client.post(
            API + "/auth/change-password",
            json={
                "current_password": PASSWORD,
                "password": new_password,
            },
        ).status_code
        == 200
    )
    assert login(client, password=new_password).status_code == 200


def test_two_factor_enrollment_recovery_and_disable(client):
    assert login(client).status_code == 200
    setup = client.post(API + "/auth/mfa/setup", json={"password": PASSWORD})
    assert setup.status_code == 200
    secret = setup.json()["secret"]
    assert (
        client.post(
            API + "/auth/mfa/verify", json={"password": PASSWORD, "code": "incorrecto"}
        ).status_code
        == 400
    )
    codes = client.post(
        API + "/auth/mfa/verify", json={"password": PASSWORD, "code": pyotp.TOTP(secret).now()}
    ).json()["recovery_codes"]
    assert len(codes) == 10
    assert client.post(API + "/auth/logout").status_code == 200
    assert login(client).json() == {"mfa_required": True}
    assert login(client, code=codes[0]).status_code == 200
    assert login(client, code=codes[0]).status_code == 401
    assert (
        client.post(
            API + "/auth/mfa/disable", json={"password": PASSWORD, "code": codes[1]}
        ).status_code
        == 204
    )
    assert login(client).json()["mfa_enabled"] is False


def test_write_requires_configured_origin(client):
    assert (
        client.post(API + "/auth/logout", headers={"Origin": "http://otro.example.com"}).status_code
        == 403
    )


def test_system_ready_and_openapi(client):
    assert client.get(API + "/health").json() == {"status": "ok"}
    assert client.get(API + "/ready").json() == {"status": "ready"}
    assert API + "/auth/login" in client.get("/openapi.json").json()["paths"]


def test_recovery_delivery_uses_isolated_mailbox(client, monkeypatch, tmp_path):
    mailbox = tmp_path / "mail"
    monkeypatch.setenv("TEST_MAILBOX", str(mailbox))
    monkeypatch.setenv("SMTP_HOST", "unreachable.example.com")
    settings.cache_clear()
    response = client.post(
        API + "/auth/forgot-password", json={"email": "propietario.bella-studio@example.com"}
    )
    assert response.status_code == 200
    [path] = mailbox.glob("*.eml")
    email = BytesParser(policy=policy.default).parsebytes(path.read_bytes())
    assert email["To"] == "propietario.bella-studio@example.com"
    assert "http://localhost:3000/restablecer#token=" in email.get_content()
