from datetime import timedelta

from conftest import API, PASSWORD, login
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_commercial import contract
from test_tenants import get, patch, post

from app.core.config import settings
from app.database.base import utcnow
from app.database.connection import engine
from app.modules.automation import worker
from app.modules.backups.models import BackupRecord
from app.modules.commercial.models import Subscription
from app.modules.communications.models import EmailDelivery, EmailOutbox


def test_staff_activation_rotation_edit_and_recovery_always_require_platform_permissions(client):
    assert login(client, "plataforma").status_code == 200
    invite = post(
        client,
        "/platform/users",
        {
            "email": "mesa@example.com",
            "name": "Mesa de soporte",
            "username": "mesa",
            "role": "PLATFORM_SUPPORT",
        },
    )
    assert invite.status_code == 201
    details = invite.json()
    uri = "/platform/users/" + details["id"]
    original = details["activation_link"].partition("#token=")[2]
    current = post(client, uri + "/access-link").json()["activation_link"].partition("#token=")[2]
    assert post(client, "/auth/platform-invitation-info", {"token": original}).status_code == 400
    assert (
        post(client, "/auth/platform-invitation-info", {"token": current}).json()["business"]
        == "Raíz Digital"
    )
    assert login(client, "mesa").status_code == 401
    assert (
        post(
            client, "/auth/accept-platform-invitation", {"token": current, "password": PASSWORD}
        ).status_code
        == 200
    )
    assert (
        post(
            client, "/auth/accept-platform-invitation", {"token": current, "password": PASSWORD}
        ).status_code
        == 400
    )
    assert login(client, "mesa").json()["area"] == "platform"
    assert get(client, "/platform/support/tickets").status_code == 200
    assert post(client, uri + "/access-link").status_code == 403
    assert get(client, "/platform/backups").status_code == 403
    assert login(client, "plataforma").status_code == 200
    assert (
        patch(
            client, uri + "/profile", {"name": "Mesa administrativa", "role": "PLATFORM_ADMIN"}
        ).status_code
        == 200
    )
    assert patch(client, uri, {"active": False}).status_code == 200
    assert post(client, uri + "/access-link").status_code == 403
    assert patch(client, uri, {"active": True}).status_code == 200
    recovery = post(client, uri + "/access-link").json()["activation_link"]
    assert "/restablecer#token=" in recovery
    assert (
        post(
            client,
            "/auth/reset-password",
            {"token": recovery.partition("#token=")[2], "password": PASSWORD},
        ).status_code
        == 200
    )
    assert get(client, uri).json()["platform_roles"] == ["PLATFORM_ADMIN"]


def test_worker_persists_retries_and_delivery_outcomes(client, monkeypatch):
    assert login(client, "plataforma").status_code == 200
    row = contract(client, trial=True)
    with Session(engine()) as db, db.begin():
        agreement = db.get(Subscription, row["id"])
        agreement.period_start = utcnow() - timedelta(days=15)
        agreement.period_end = agreement.trial_end = utcnow() - timedelta(days=1)
    worker.process_jobs(force=True)
    worker.deliver_outbox()
    with Session(engine()) as db:
        saved = db.scalar(select(EmailOutbox))
        assert saved.state == "PENDING" and saved.attempts == 0
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
    settings.cache_clear()
    from app.modules.auth import delivery

    def fail(*_args):
        raise HTTPException(503, "Falla simulada")

    monkeypatch.setattr(delivery, "send_environment_message", fail)
    worker.deliver_outbox()
    with Session(engine()) as db, db.begin():
        entry = db.scalar(select(EmailOutbox))
        assert entry.state == "PENDING" and entry.attempts == 1 and entry.next_attempt > utcnow()
        entry.next_attempt = utcnow() - timedelta(seconds=1)
    recorded = []
    monkeypatch.setattr(delivery, "send_environment_message", lambda *args: recorded.append(args))
    worker.deliver_outbox()
    worker.deliver_outbox()
    assert len(recorded) == 1
    with Session(engine()) as db:
        assert db.scalar(select(EmailOutbox)).state == "SENT"
        assert [
            result.outcome
            for result in db.scalars(select(EmailDelivery).order_by(EmailDelivery.created_at))
        ] == ["FAILED", "SENT"]


def test_retention_removes_only_expired_archives(client, monkeypatch, tmp_path):
    monkeypatch.setenv("BACKUP_DIR", str(tmp_path / "archives"))
    settings.cache_clear()
    assert login(client, "plataforma").status_code == 200
    assert (
        client.put(
            API + "/platform/settings/maintenance",
            json={"automatic_backups": False, "retention_days": 1},
        ).status_code
        == 200
    )
    result = post(client, "/platform/backups").json()
    path = "/platform/backups/" + result["id"]
    assert client.delete(API + path).status_code == 409
    with Session(engine()) as db, db.begin():
        db.get(BackupRecord, result["id"]).created_at = utcnow() - timedelta(days=2)
    assert get(client, "/platform/backups").json()["items"][0]["expired"] is True
    assert client.delete(API + path).json()["removed"] is True
    assert post(client, path + "/verify").status_code == 409
    assert get(client, "/platform/backups").json()["items"][0]["deleted_at"]
