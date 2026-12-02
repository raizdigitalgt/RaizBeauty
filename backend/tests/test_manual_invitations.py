import sys
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

from alembic.config import Config
from conftest import API, PASSWORD, login
from sqlalchemy import delete
from sqlalchemy.orm import Session
from test_tenants import business_data, get, post

from alembic import command
from app.core.config import settings
from app.core.security import digest, passwords
from app.database.base import utcnow
from app.database.connection import engine
from app.modules.auth.models import UserInvitation
from app.modules.roles.models import MembershipRole, PlatformUserRole
from app.modules.tenants.service import get_role
from app.modules.users.models import User


def register(client):
    assert login(client, "plataforma").status_code == 200
    response = post(client, "/platform/tenants", business_data())
    assert response.status_code == 201
    result = response.json()
    return "/platform/tenants/" + result["id"] + "/invitations", result["invitation"]


def token_of(invitation):
    url = urlsplit(invitation["activation_link"])
    assert url.path == "/invitacion" and not url.query
    return parse_qs(url.fragment)["token"][0]


def accept(client, invitation, confirmation=PASSWORD):
    return post(
        client,
        "/auth/accept-invitation",
        {
            "token": token_of(invitation),
            "password": PASSWORD,
            "password_confirmation": confirmation,
        },
    )


def test_manual_activation_without_smtp(client, monkeypatch):
    monkeypatch.setenv("SMTP_HOST", "")
    monkeypatch.setenv("INVITATION_TTL_HOURS", "24")
    settings.cache_clear()
    endpoint, invitation = register(client)
    assert invitation["delivery_status"] == "NOT_CONFIGURED"
    history = get(client, endpoint)
    assert history.status_code == 200
    assert history.json()["smtp_available"] is False
    [entry] = history.json()["items"]
    assert entry == {key: value for key, value in invitation.items() if key != "activation_link"}
    assert token_of(invitation) not in history.text
    with Session(engine()) as db:
        row = db.get(UserInvitation, invitation["id"])
        assert row.digest == digest(token_of(invitation))
        assert (
            timedelta(hours=23, minutes=59) < row.expires_at - row.created_at <= timedelta(hours=24)
        )
    assert post(client, endpoint, {"send_email": True}).status_code == 409
    assert get(client, endpoint).json()["items"][0]["status"] == "PENDING"
    assert client.post(API + "/auth/logout").status_code == 200
    preview = post(client, "/auth/invitation-info", {"token": token_of(invitation)})
    assert preview.json()["business"] == business_data()["name"]
    assert preview.json()["existing_account"] is False
    assert accept(client, invitation, "Otra contraseña válida").status_code == 422
    assert accept(client, invitation).status_code == 200
    assert accept(client, invitation).status_code == 400
    assert post(client, "/auth/invitation-info", {"token": token_of(invitation)}).status_code == 400
    assert login(client, invitation["email"]).json()["area"] == "tenant"
    assert get(client, "/tenant/dashboard").json()["business"] == business_data()["name"]
    assert login(client, "plataforma").status_code == 200
    assert get(client, endpoint).json()["items"][0]["status"] == "ACCEPTED"


def test_replacement_revocation_and_expiration(client):
    endpoint, first = register(client)
    issued = post(client, endpoint, {})
    assert issued.status_code == 201
    second = issued.json()
    assert token_of(first) != token_of(second)
    assert accept(client, first).status_code == 400
    assert client.delete(API + endpoint + "/" + second["id"]).status_code == 200
    assert accept(client, second).status_code == 400
    third = post(client, endpoint, {}).json()
    with Session(engine()) as db, db.begin():
        db.get(UserInvitation, third["id"]).expires_at = utcnow() - timedelta(seconds=1)
    assert accept(client, third).status_code == 400
    assert client.delete(API + endpoint + "/" + third["id"]).status_code == 409
    assert [row["status"] for row in get(client, endpoint).json()["items"]] == [
        "EXPIRED",
        "REVOKED",
        "REVOKED",
    ]


def test_invitation_operations_enforce_scope_and_roles(client):
    endpoint, invitation = register(client)
    neighbor = get(client, "/platform/tenants?q=Glamour").json()["items"][0]["id"]
    neighbor_endpoint = "/platform/tenants/" + neighbor + "/invitations"
    assert get(client, neighbor_endpoint).json()["items"] == []
    assert client.delete(API + neighbor_endpoint + "/" + invitation["id"]).status_code == 404
    assert get(client, endpoint).json()["items"][0]["status"] == "PENDING"
    with Session(engine()) as db, db.begin():
        user = User(
            email="soporte@example.com",
            username="soporte",
            name="Soporte de prueba",
            password_hash=passwords.hash(PASSWORD),
            verified_at=utcnow(),
        )
        db.add(user)
        db.flush()
        db.add(
            PlatformUserRole(
                user_id=user.id, role_id=get_role(db, "platform", "PLATFORM_SUPPORT").id
            )
        )
        membership = db.get(UserInvitation, invitation["id"]).membership_id
        db.execute(delete(MembershipRole).where(MembershipRole.membership_id == membership))
    assert post(client, "/auth/invitation-info", {"token": token_of(invitation)}).status_code == 400
    assert post(client, endpoint, {}).status_code == 404
    assert login(client).status_code == 200
    assert get(client, endpoint).status_code == 403
    assert login(client, "soporte").status_code == 200
    assert get(client, endpoint).status_code == 403
    assert post(client, endpoint, {}).status_code == 403
    assert client.delete(API + endpoint + "/" + invitation["id"]).status_code == 403


def test_smtp_delivery_and_replacement_are_reported_separately(client, monkeypatch):
    from app.modules.auth import delivery

    sent = []

    class TestSMTP:
        def __init__(self, *_args, **_kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            pass

        def starttls(self, **_kwargs):
            pass

        def send_message(self, email):
            sent.append(email["To"])

    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("SMTP_USERNAME", "")
    monkeypatch.setattr(delivery.smtplib, "SMTP", TestSMTP)
    settings.cache_clear()
    endpoint, first = register(client)
    assert first["delivery_status"] == "SENT"
    manual = post(client, endpoint, {}).json()
    assert manual["delivery_status"] == "NOT_REQUESTED"
    resent = post(client, endpoint, {"send_email": True}).json()
    assert resent["delivery_status"] == "SENT"
    assert sent == [first["email"], first["email"]]
    history = get(client, endpoint).json()
    assert history["smtp_available"] is True
    assert [(row["status"], row["delivery_status"]) for row in history["items"]] == [
        ("PENDING", "SENT"),
        ("REVOKED", "NOT_REQUESTED"),
        ("REVOKED", "SENT"),
    ]


def test_demo_command_reports_accounts_without_password(client, monkeypatch, capsys):
    from app import cli

    monkeypatch.setattr(sys, "argv", ["app.cli", "demo"])
    monkeypatch.setattr(cli, "getpass", lambda _prompt: PASSWORD)
    cli.main()
    output = capsys.readouterr().out
    assert all(
        label in output
        for label in ("Negocio", "Usuario", "Correo electrónico", "Rol", "Ruta de acceso")
    )
    assert "especialista.glamour-nails@example.com" in output
    assert "propietario.bella-studio@example.com" in output
    assert output.count("/acceso") == 6
    assert PASSWORD not in output and "#token=" not in output


def test_migration_recovers_previous_invitation_states(client):
    endpoint, _ = register(client)
    next_invitation = post(client, endpoint, {}).json()
    assert accept(client, next_invitation).status_code == 200
    command.downgrade(Config("alembic.ini"), "0002")
    command.upgrade(Config("alembic.ini"), "head")
    history = get(client, endpoint).json()["items"]
    assert [row["status"] for row in history] == ["ACCEPTED", "REVOKED"]
    assert all(row["delivery_status"] == "UNKNOWN" for row in history)
    command.check(Config("alembic.ini"))
