from base64 import b64encode
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from types import SimpleNamespace
from uuid import UUID

import pytest
from alembic.config import Config
from conftest import API, HEADERS, PASSWORD, login
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from test_commercial import contract, selected_plan, terms
from test_phase_two_operations import new_payment
from test_tenants import business_data, get, patch, post

from alembic import command
from app.core.config import settings
from app.core.security import encryptor
from app.database.base import utcnow
from app.database.connection import engine
from app.main import create_app
from app.modules.auth import delivery
from app.modules.automation import worker
from app.modules.automation.models import ScheduledJob
from app.modules.backups.models import BackupRecord
from app.modules.backups.service import path_for
from app.modules.commercial.models import Subscription
from app.modules.communications import router as mail_router
from app.modules.communications import service as mail
from app.modules.communications.models import EmailDelivery, EmailOutbox, SMTPSettings

PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aAioAAAAASUVORK5CYII="


def document(size):
    return {
        "name": "adjunto.pdf",
        "content": b64encode(b"%PDF-1.4\n" + b"x" * (size - 14) + b"%%EOF").decode(),
    }


def ticket(attachment=None):
    body = {
        "subject": "Consulta sobre mi plan",
        "category": "SUBSCRIPTION",
        "body": "Necesito revisar las condiciones del plan.",
    }
    if attachment:
        body["attachment"] = attachment
    return body


def test_platform_appearance_persists_and_exposes_only_public_fields(client):
    path = "/public/appearance"
    assert get(client, path).json()["accent"] == "#B784F5"
    assert login(client, "propietario.glamour-nails").status_code == 200
    assert client.delete(API + "/platform/settings/appearance").status_code == 403
    assert login(client, "plataforma").status_code == 200
    general = {
        "platform_name": "Raíz Central",
        "commercial_name": "Raíz Comercial",
        "favicon_url": "https://example.com/raiz.png",
        "support_email": "ayuda@example.com",
    }
    visual = {
        "accent": "#ffee99",
        "secondary": "#eeddff",
        "slogan": "Tu negocio organizado",
        "login_logo_url": "https://example.com/acceso.png",
    }
    assert client.put(API + "/platform/settings/general", json=general).status_code == 200
    assert client.put(API + "/platform/settings/appearance", json=visual).status_code == 200
    with TestClient(create_app()) as restarted:
        value = get(restarted, path).json()
        assert all(value[field] == content for field, content in (general | visual).items())
        assert set(value).isdisjoint({"smtp_host", "secret_key", "timezone", "security_policy"})
    assert (
        client.put(API + "/platform/settings/appearance", json={"accent": "bad"}).status_code == 422
    )
    reset = client.delete(API + "/platform/settings/appearance").json()
    assert reset["accent"] == "#B784F5" and reset["favicon_url"] is None


def test_logo_quota_public_isolation_and_atomic_replacement(client):
    assert login(client, "plataforma").status_code == 200
    created = post(client, "/platform/tenants", business_data()).json()
    token = created["invitation"]["activation_link"].split("#token=")[1]
    assert (
        post(client, "/auth/accept-invitation", {"token": token, "password": PASSWORD}).status_code
        == 200
    )
    assert login(client, "duena@example.com").status_code == 200
    image = {"name": "logo.png", "content": PNG}
    assert client.put(API + "/tenant/settings/logo", json=image).status_code == 200
    logo = get(client, "/tenant/theme").json()["logo_url"]
    assert client.get(logo).headers["content-type"] == "image/png"
    assert patch(client, "/tenant/settings", {"primary_color": "#ffccaa"}).status_code == 200
    public = get(client, "/public/businesses/lila-studio").json()
    assert public["logo_url"] == logo and public["primary_color"] == "#ffccaa"
    usage = get(client, "/tenant/subscription/usage").json()["storage"]
    assert usage["used_bytes"] == usage["categories"]["logos"] > 0
    assert client.put(API + "/tenant/settings/logo", json=document(55)).status_code == 422
    assert client.get(logo).status_code == 200
    assert client.put(API + "/tenant/settings/logo", json=image).status_code == 200
    assert client.get(logo).status_code == 404
    assert get(client, "/tenant/subscription/usage").json()["storage"] == usage
    assert client.delete(API + "/tenant/settings/logo").status_code == 200
    assert get(client, "/tenant/subscription/usage").json()["storage"]["used_bytes"] == 0
    assert login(client, "propietario.glamour-nails").status_code == 200
    assert get(client, "/tenant/theme").json()["primary_color"] != public["primary_color"]
    assert get(client, "/platform/tenants/" + created["id"] + "/storage").status_code == 403
    assert login(client, "plataforma").status_code == 200
    contract(client, code="BASICO")
    assert login(client, "propietario.glamour-nails").status_code == 200
    assert client.put(API + "/tenant/settings/logo", json=image).status_code == 403


def test_storage_concurrent_quota_and_safe_attachment_deletion(client):
    assert login(client, "plataforma").status_code == 200
    post(
        client, "/platform/plans", {"code": "QUOTA", "name": "Cuota", "terms": terms(storage_mb=1)}
    )
    active = contract(client, code="QUOTA")
    assert login(client, "propietario.glamour-nails").status_code == 200
    base = "/tenant/support/tickets"
    size = 700 * 1024
    payload = ticket(document(size))

    def upload(_):
        with TestClient(
            client.app,
            base_url="http://localhost:3000",
            headers=HEADERS,
            cookies=dict(client.cookies),
        ) as session:
            return post(session, base, payload)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(upload, range(2)))
    assert sorted(response.status_code for response in results) == [201, 409]
    entry = next(response.json() for response in results if response.status_code == 201)
    attachment = f"{base}/{entry['id']}/messages/{entry['messages'][0]['id']}/attachment"
    assert get(client, attachment).content == b"%PDF-1.4\n" + b"x" * (size - 14) + b"%%EOF"
    usage = get(client, "/tenant/subscription/usage").json()["storage"]
    assert usage["used_bytes"] == usage["categories"]["support"] == size
    assert usage["available_bytes"] == 1024**2 - size
    assert login(client, "propietario.bella-studio").status_code == 200
    assert get(client, attachment).status_code == 404
    assert client.delete(API + attachment).status_code == 404
    assert login(client, "plataforma").status_code == 200
    assert get(client, f"/platform/tenants/{active['tenant_id']}/storage").json() == usage
    assert login(client, "propietario.glamour-nails").status_code == 200
    assert client.delete(API + attachment).json()["removed"]
    assert get(client, attachment).status_code == 404
    assert get(client, "/tenant/subscription/usage").json()["storage"]["used_bytes"] == 0
    assert post(client, base, payload).status_code == 201


def test_storage_downgrade_requires_free_space_and_preserves_contract(client):
    assert login(client, "plataforma").status_code == 200
    active = contract(client, code="PROFESIONAL")
    smaller = post(
        client,
        "/platform/plans",
        {"code": "PEQUENO", "name": "Pequeño", "terms": terms(storage_mb=1)},
    ).json()["current_version"]
    assert login(client, "propietario.glamour-nails").status_code == 200
    assert (
        post(client, "/tenant/support/tickets", ticket(document(1024**2 + 32))).status_code == 201
    )
    assert login(client, "plataforma").status_code == 200
    path = "/platform/subscriptions/" + active["id"]
    decision = post(
        client,
        path + "/change-plan",
        {"version_id": smaller["id"], "cycle": "MONTHLY", "reason": "Cambio solicitado"},
    )
    assert decision.status_code == 409 and "almacenamiento" in decision.json()["detail"]
    assert get(client, path).json()["version_id"] == active["version_id"]
    assert selected_plan(client, "EMPRESARIAL")["current_version"]["limits"]["storage_mb"] == 10240


def test_support_outbox_retry_dedup_and_sanitized_errors(client, monkeypatch):
    assert login(client, "propietario.glamour-nails").status_code == 200
    created = post(client, "/tenant/support/tickets", ticket()).json()
    assert login(client, "plataforma").status_code == 200
    path = "/platform/support/tickets/" + created["id"]
    assert (
        post(client, path + "/reply", {"body": "Nota privada", "internal": True}).status_code == 201
    )
    assert post(client, path + "/reply", {"body": "Respuesta pública"}).status_code == 201
    assert patch(client, path, {"state": "RESOLVED"}).status_code == 200
    pending = get(client, "/platform/email-outbox").json()["items"]
    assert len(pending) == 3 and {item["state"] for item in pending} == {"PENDING"}
    assert not {"body", "subject", "dedup_key"}.intersection(pending[0])
    assert patch(client, path, {"state": "RESOLVED"}).status_code == 200
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
    settings.cache_clear()

    def unavailable(*args):
        raise HTTPException(503, "detalle de transporte privado")

    monkeypatch.setattr(delivery, "send_environment_message", unavailable)
    with Session(engine()) as db, db.begin():
        rows = db.scalars(select(EmailOutbox)).all()
        assert sorted(row.template for row in rows) == [
            "support_created",
            "support_reply",
            "support_resolved",
        ]
        for row in rows:
            row.attempts = 4
    worker.deliver_outbox()
    history = get(client, "/platform/email-deliveries").json()["items"]
    assert len(history) == 3 and all(row["error_code"] == "SMTP_UNAVAILABLE" for row in history)
    assert "detalle de transporte privado" not in str(history)
    route = "/platform/email-deliveries/" + history[0]["id"] + "/retry"
    assert post(client, route).json()["state"] == "PENDING"
    assert post(client, route).status_code == 409
    sent = []
    monkeypatch.setattr(delivery, "send_environment_message", lambda *args: sent.append(args))
    worker.deliver_outbox()
    worker.deliver_outbox()
    assert len(sent) == 1 and sent[0][0] == "propietario.glamour-nails@example.com"
    assert login(client, "propietario.glamour-nails").status_code == 200
    assert post(client, route).status_code == 403
    assert get(client, "/platform/email-outbox").status_code == 403


def test_operational_health_worker_recovery_and_request_correlation(client, monkeypatch):
    public = get(client, "/health")
    assert public.json() == {"status": "ok"}
    assert UUID(public.headers["X-Request-ID"])
    assert public.headers["X-Request-ID"] != get(client, "/ready").headers["X-Request-ID"]
    route = "/platform/system"
    assert get(client, route).status_code == 401
    assert login(client, "plataforma").status_code == 200
    assert get(client, route).json()["worker"]["status"] == "OFFLINE"
    original = worker.commercial_tick

    def fail(*args):
        raise RuntimeError("datos privados")

    monkeypatch.setattr(worker, "commercial_tick", fail)
    worker.run_cycle(force=True)
    state = get(client, route).json()["worker"]
    assert state["status"] == "DEGRADED" and state["failed"] == 1
    monkeypatch.setattr(worker, "commercial_tick", original)
    worker.run_cycle(force=True)
    state = get(client, route).json()["worker"]
    assert state["status"] == "RUNNING" and state["last_success_at"] and state["next_run"]
    assert worker.healthy()
    worker.run_cycle(force=True, manual=True)
    assert not worker.healthy()
    assert get(client, route).json()["worker"]["status"] == "OFFLINE"
    with Session(engine()) as db, db.begin():
        heartbeat = db.scalar(select(ScheduledJob).where(ScheduledJob.key == "worker"))
        heartbeat.last_outcome, heartbeat.last_run = "DONE", utcnow() - timedelta(minutes=3)
    assert get(client, route).json()["worker"]["status"] == "OFFLINE"


def test_readiness_rejects_older_schema_and_public_diagnostics_stay_minimal(client):
    config = Config("alembic.ini")
    command.downgrade(config, "0005")
    assert get(client, "/health").json() == {"status": "ok"}
    unavailable = get(client, "/ready")
    assert unavailable.status_code == 503
    assert "0005" not in unavailable.text and "0006" not in unavailable.text
    command.upgrade(config, "head")
    assert get(client, "/ready").json() == {"status": "ready"}


def test_commercial_preferences_skip_already_queued_email(client, monkeypatch):
    assert login(client, "plataforma").status_code == 200
    business = post(client, "/platform/tenants", business_data()).json()
    token = business["invitation"]["activation_link"].split("#token=")[1]
    active = contract(client, business="lila-studio", trial=True)
    assert (
        post(client, "/auth/accept-invitation", {"token": token, "password": PASSWORD}).status_code
        == 200
    )
    route = "/platform/subscriptions/" + active["id"]
    assert (
        post(client, route + "/suspend", {"reason": "Revisión comercial"}).json()["state"]
        == "SUSPENDED"
    )
    assert (
        post(client, route + "/reactivate", {"reason": "Revisión terminada"}).json()["state"]
        == "TRIALING"
    )
    assert login(client, "duena@example.com").status_code == 200
    assert patch(client, "/tenant/settings", {"commercial_email": False}).status_code == 200
    assert post(client, "/tenant/support/tickets", ticket()).status_code == 201
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
    settings.cache_clear()
    sent = []
    monkeypatch.setattr(delivery, "send_environment_message", lambda *args: sent.append(args))
    worker.deliver_outbox()
    assert len(sent) == 2 and any("Ticket" in entry[1] for entry in sent)
    with Session(engine()) as db:
        states = {row.template: row.state for row in db.scalars(select(EmailOutbox))}
        assert states == {
            "welcome": "SENT",
            "trial_started": "SKIPPED",
            "suspended": "SKIPPED",
            "reactivated": "SKIPPED",
            "support_created": "SENT",
        }


def test_smtp_test_status_reports_only_sanitized_result(client, monkeypatch):
    assert login(client, "plataforma").status_code == 200
    with Session(engine()) as db, db.begin():
        db.add(
            SMTPSettings(
                slot="default",
                host="smtp.example.com",
                port=587,
                username="",
                encryption="STARTTLS",
                sender="sender@example.com",
                sender_name="Raíz",
                timeout=5,
                enabled=True,
            )
        )

    def fail(*args):
        raise HTTPException(503, "proveedor y datos privados")

    monkeypatch.setattr(mail_router, "send_configured", fail)
    outcome = post(client, "/platform/settings/smtp/test", {"recipient": "prueba@example.com"})
    assert outcome.json()["outcome"] == "FAILED"
    assert "proveedor y datos privados" not in get(client, "/platform/email-deliveries").text
    with Session(engine()) as db:
        assert db.scalar(select(func.count(EmailDelivery.id))) == 1


def test_smtp_transport_selects_tls_authentication_and_mime(client, monkeypatch):
    monkeypatch.setenv("SMTP_ALLOWED_HOSTS", "smtp.example.com")
    settings.cache_clear()
    monkeypatch.setattr(
        mail.socket, "getaddrinfo", lambda *args, **kwargs: [(0, 0, 0, "", ("8.8.8.8", 587))]
    )
    calls = []

    class Transport:
        def __init__(self, ip, host, port, *, timeout, context=None):
            calls.append((ip, host, port, bool(context)))

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def starttls(self, *, context):
            assert context.check_hostname
            calls.append("STARTTLS")

        def login(self, name, password):
            calls.append((name, password))

        def send_message(self, message):
            calls.append(message)

    monkeypatch.setattr(mail, "PinnedSMTP", Transport)
    monkeypatch.setattr(mail, "PinnedSMTPS", Transport)
    row = SimpleNamespace(
        host="smtp.example.com",
        port=587,
        timeout=5,
        encryption="STARTTLS",
        username="usuario",
        encrypted_password=encryptor().encrypt(b"test-password").decode(),
        sender="sender@example.com",
        sender_name="Raiz",
        reply_to="reply@example.com",
    )
    mail.send_configured(
        row, "inbox@example.com", "Comprobante", "<contenido>\nDos", "<estable@example.com>"
    )
    assert calls[:3] == [
        ("8.8.8.8", "smtp.example.com", 587, False),
        "STARTTLS",
        ("usuario", "test-password"),
    ]
    assert calls[-1]["Reply-To"] == "reply@example.com"
    assert calls[-1]["Message-ID"] == "<estable@example.com>"
    assert "&lt;contenido&gt;<br>Dos" in calls[-1].get_body(preferencelist=("html",)).get_content()
    calls.clear()
    row.encryption, row.port, row.username = "TLS", 465, ""
    row.reply_to = None
    mail.send_configured(row, "inbox@example.com", "Comprobante", "Mensaje")
    assert calls[0] == ("8.8.8.8", "smtp.example.com", 465, True)
    assert len(calls) == 2
    row.encryption, row.username = "PLAIN", "usuario"
    with pytest.raises(HTTPException, match="sin cifrado"):
        mail.send_configured(row, "inbox@example.com", "Informe", "Mensaje")

    def failed(*args):
        raise OSError("Error con valor privado")

    monkeypatch.setattr(Transport, "send_message", failed)
    row.encryption, row.username = "TLS", ""
    with pytest.raises(HTTPException, match="no aceptó") as result:
        mail.send_configured(row, "inbox@example.com", "Informe", "Mensaje")
    assert result.value.status_code == 503 and "privado" not in result.value.detail


def test_smtp_rejects_any_nonpublic_resolution_and_preserves_original_hostname(client, monkeypatch):
    monkeypatch.setenv("SMTP_ALLOWED_HOSTS", "smtp.example.com")
    settings.cache_clear()
    monkeypatch.setattr(
        mail.socket,
        "getaddrinfo",
        lambda *args, **kwargs: [
            (0, 0, 0, "", ("8.8.8.8", 587)),
            (0, 0, 0, "", ("127.0.0.1", 587)),
        ],
    )
    with pytest.raises(HTTPException, match="direcciones públicas"):
        mail.resolve_host("smtp.example.com", 587)

    def timeout(*args, **kwargs):
        raise OSError("DNS interno")

    monkeypatch.setattr(mail.socket, "getaddrinfo", timeout)
    with pytest.raises(HTTPException, match="no está disponible"):
        mail.resolve_host("smtp.example.com", 587)
    with pytest.raises(HTTPException, match="puerto SMTP válido"):
        mail.resolve_host("smtp.example.com", 80)

    class Socket:
        closed = False

        def close(self):
            self.closed = True

    socket = Socket()
    addresses = []
    monkeypatch.setattr(
        mail.socket,
        "create_connection",
        lambda address, *_args: addresses.append(address) or socket,
    )
    connection = mail.PinnedSMTPS.__new__(mail.PinnedSMTPS)
    connection.address = "8.8.8.8"
    connection.source_address = None
    hostnames = []
    connection.context = SimpleNamespace(
        wrap_socket=lambda sock, server_hostname: hostnames.append(server_hostname) or sock
    )
    assert connection._get_socket("smtp.example.com", 465, 8) is socket
    assert addresses == [("8.8.8.8", 465)] and hostnames == ["smtp.example.com"]
    connection.context = SimpleNamespace(wrap_socket=timeout)
    with pytest.raises(OSError):
        connection._get_socket("smtp.example.com", 465, 8)
    assert socket.closed
    plain = mail.PinnedSMTP.__new__(mail.PinnedSMTP)
    plain.address, plain.source_address = "8.8.8.8", None
    assert plain._get_socket("smtp.example.com", 587, 8) is socket
    assert addresses[-1] == ("8.8.8.8", 587)


def test_automatic_backup_retains_recent_file_and_records_job(client, monkeypatch, tmp_path):
    monkeypatch.setenv("BACKUP_DIR", str(tmp_path / "archives"))
    settings.cache_clear()
    assert login(client, "plataforma").status_code == 200
    old = post(client, "/platform/backups").json()["id"]
    assert path_for(old).exists()
    with Session(engine()) as db, db.begin():
        db.get(BackupRecord, old).created_at = utcnow() - timedelta(days=2)
    maintenance = {"automatic_backups": True, "retention_days": 1}
    assert client.put(API + "/platform/settings/maintenance", json=maintenance).status_code == 200
    assert client.put(API + "/platform/settings/maintenance", json=maintenance).status_code == 200
    worker.run_cycle(force=True)
    worker.run_cycle(force=True)
    assert not path_for(old).exists()
    with Session(engine()) as db:
        records = db.scalars(select(BackupRecord)).all()
        current = [record for record in records if record.deleted_at is None]
        assert len(records) == 2 and len(current) == 1
        assert path_for(current[0].id).exists()
    result = get(client, "/platform/system").json()
    assert result["storage"]["status"] == "ready" and result["latest_backup"]
    assert result["worker"]["completed"] == 1


def test_payment_proof_access_refund_reference_and_document_contact(client):
    assert login(client, "plataforma").status_code == 200
    agreement = contract(client)
    assert (
        client.put(
            API + "/platform/settings/general",
            json={"platform_name": "Central de Belleza", "support_email": "contacto@example.com"},
        ).status_code
        == 200
    )
    bill = post(client, f"/platform/subscriptions/{agreement['id']}/renew").json()
    receipt = new_payment(client, bill, "ADJ-01", 1000, attachment=document(84))
    assert client.delete(API + receipt + "/attachment").status_code == 409
    assert login(client, "propietario.glamour-nails").status_code == 200
    tenant_receipt = receipt.replace("/platform/", "/tenant/")
    assert get(client, tenant_receipt + "/attachment").status_code == 200
    assert get(client, tenant_receipt + "/pdf").status_code == 409
    assert b"Central de Belleza" in get(client, f"/tenant/billing/{bill['id']}/pdf").content
    assert b"Contacto" not in get(client, "/tenant/billing-export").content  # Solo filas de cobro.
    assert login(client, "propietario.bella-studio").status_code == 200
    assert get(client, tenant_receipt + "/attachment").status_code == 404
    assert login(client, "plataforma").status_code == 200
    assert post(client, receipt + "/reject", {"reason": "Documento ilegible"}).status_code == 200
    assert post(client, receipt + "/reject", {"reason": "Documento ilegible"}).status_code == 409
    assert client.delete(API + receipt + "/attachment").json()["removed"]
    assert get(client, receipt + "/attachment").status_code == 404
    accepted = new_payment(client, bill, "ADJ-02", 1000)
    assert post(client, accepted + "/confirm").status_code == 200
    assert b"contacto@example.com" in get(client, accepted + "/pdf").content
    refund = {"reference": "DEV-01", "amount_minor": 100, "reason": "Devolución parcial"}
    assert post(client, accepted + "/refund", refund).status_code == 200
    assert post(client, accepted + "/refund", {**refund, "amount_minor": 150}).status_code == 409
    assert (
        post(
            client, accepted + "/refund", {**refund, "reference": "DEV-02", "amount_minor": 901}
        ).status_code
        == 409
    )


def test_plan_request_approval_rejection_and_operational_restrictions(client):
    owner = "propietario.glamour-nails"
    assert login(client, "plataforma").status_code == 200
    initial = contract(client)
    choice = selected_plan(client, "PROFESIONAL")["current_version"]["id"]
    assert login(client, owner).status_code == 200
    endpoint = "/tenant/subscription/change-request"
    request = {
        "kind": "CHANGE",
        "version_id": choice,
        "cycle": "MONTHLY",
        "comment": "Ampliar el almacenamiento",
    }
    rejected = post(client, endpoint, request).json()
    assert post(client, endpoint, request).status_code == 409
    assert login(client, "plataforma").status_code == 200
    decision = f"/platform/subscription-requests/{rejected['id']}/decide"
    assert (
        post(client, decision, {"approve": False, "reason": "Esperar confirmación"}).json()["state"]
        == "REJECTED"
    )
    assert post(client, decision, {"approve": True, "reason": "Duplicado"}).status_code == 409
    assert login(client, owner).status_code == 200
    approved = post(client, endpoint, request).json()
    assert login(client, "plataforma").status_code == 200
    path = f"/platform/subscription-requests/{approved['id']}/decide"
    assert (
        post(client, path, {"approve": True, "reason": "Confirmación del negocio"}).json()["state"]
        == "APPLIED"
    )
    assert get(client, f"/platform/subscriptions/{initial['id']}").json()["version_id"] == choice
    with Session(engine()) as db:
        emails = db.scalars(select(EmailOutbox.template).order_by(EmailOutbox.template)).all()
        assert emails == ["plan_approved", "plan_rejected"]
    assert post(client, f"/platform/tenants/{initial['tenant_id']}/suspend").status_code == 200
    assert get(client, f"/platform/subscriptions/{initial['id']}").json()["state"] == "ACTIVE"
    assert login(client, owner).status_code == 200
    assert get(client, "/tenant/dashboard").status_code == 403


def test_authentication_delivery_preserves_one_time_link_and_transport_failure(client, monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "development")
    settings.cache_clear()
    with Session(engine()) as db, db.begin():
        db.add(
            SMTPSettings(
                slot="default",
                host="smtp.example.com",
                port=587,
                username="",
                encryption="STARTTLS",
                sender="sender@example.com",
                sender_name="Raíz",
                timeout=5,
                enabled=True,
            )
        )
    sent = []
    monkeypatch.setattr(delivery, "send_configured", lambda *args: sent.append(args))
    for operation, expected in [
        ("/invitacion", "Invitación de propietario"),
        ("/restablecer", "Restablece tu contraseña"),
        ("/verificar", "Verifica tu correo"),
        ("/ruta-interna", "Asunto"),
    ]:
        result = delivery.deliver(
            "correo@example.com", "Asunto", operation, "valor-ficticio", owner=True
        )
        assert result == "SENT" and sent[-1][2] == expected
        assert sent[-1][3].count(operation + "#token=valor-ficticio") == 1
    with Session(engine()) as db:
        assert db.scalar(select(func.count(EmailOutbox.id))) == 0

    def fail(*args):
        raise HTTPException(503, "Fallo de transporte")

    monkeypatch.setattr(delivery, "send_configured", fail)
    assert (
        delivery.deliver_invitation("correo@example.com", "Invitación", "/invitacion", "ficticio")
        == "FAILED"
    )
    with Session(engine()) as db, db.begin():
        db.scalar(select(SMTPSettings)).enabled = False
    assert (
        delivery.deliver_invitation("correo@example.com", "Invitación", "/invitacion", "ficticio")
        == "NOT_CONFIGURED"
    )


def test_commercial_worker_and_payment_events_deduplicate_by_recipient(client):
    assert login(client, "plataforma").status_code == 200
    business = post(client, "/platform/tenants", business_data()).json()
    token = business["invitation"]["activation_link"].split("#token=")[1]
    assert (
        post(client, "/auth/accept-invitation", {"token": token, "password": PASSWORD}).status_code
        == 200
    )
    active = contract(client, business="lila-studio", trial=True)
    base = f"/platform/subscriptions/{active['id']}"
    with Session(engine()) as db, db.begin():
        row = db.get(Subscription, active["id"])
        row.period_end = row.trial_end = utcnow() + timedelta(days=3)
    worker.run_cycle(force=True)
    worker.run_cycle(force=True)
    with Session(engine()) as db, db.begin():
        row = db.get(Subscription, active["id"])
        row.period_start = utcnow() - timedelta(days=15)
        row.period_end = row.trial_end = utcnow() - timedelta(days=1)
        row.grace_end = utcnow() + timedelta(days=1)
    worker.run_cycle(force=True)
    worker.run_cycle(force=True)
    assert get(client, base).json()["state"] == "GRACE_PERIOD"
    with Session(engine()) as db, db.begin():
        db.get(Subscription, active["id"]).grace_end = utcnow() - timedelta(seconds=1)
    worker.run_cycle(force=True)
    assert get(client, base).json()["state"] == "EXPIRED"
    bill = post(client, base + "/renew").json()
    first = new_payment(client, bill, "CORREO-01", 1000)
    second = new_payment(client, bill, "CORREO-02", bill["total_minor"])
    assert post(client, first + "/confirm").status_code == 200
    assert post(client, second + "/confirm").status_code == 409
    assert post(client, second + "/reject", {"reason": "Saldo insuficiente"}).status_code == 200
    final = new_payment(client, bill, "CORREO-03", bill["total_minor"] - 1000)
    assert post(client, final + "/confirm").status_code == 200
    assert post(client, final + "/confirm").status_code == 200
    assert get(client, base).json()["state"] == "ACTIVE"
    with Session(engine()) as db:
        found = dict(
            db.execute(
                select(EmailOutbox.template, func.count()).group_by(EmailOutbox.template)
            ).all()
        )
        assert found == {
            "welcome": 1,
            "trial_started": 1,
            "trial_ending": 1,
            "grace": 1,
            "expired": 1,
            "payment_confirmed": 2,
            "payment_rejected": 1,
            "renewed": 1,
        }


def test_worker_cli_records_one_shot_and_health_requires_continuous_loop(client, monkeypatch):
    monkeypatch.setattr("sys.argv", ["worker", "--health"])
    with pytest.raises(SystemExit) as offline:
        worker.main()
    assert offline.value.code == 1
    monkeypatch.setattr("sys.argv", ["worker", "--once", "--force"])
    worker.main()
    assert not worker.healthy()
    monkeypatch.setattr("sys.argv", ["worker", "--health"])
    worker.run_cycle(force=True)
    with pytest.raises(SystemExit) as online:
        worker.main()
    assert online.value.code == 0
