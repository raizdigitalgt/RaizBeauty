from base64 import b64encode
from io import BytesIO
from zipfile import ZipFile

from conftest import API, PASSWORD, login
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_commercial import contract
from test_tenants import get, patch, post

from app.core.config import settings
from app.database.connection import engine
from app.modules.backups.service import inspect_database, path_for
from app.modules.communications.models import SMTPSettings
from app.shared.documents import safe_cell


def new_payment(client, document, reference, amount, **fields):
    result = post(
        client,
        "/platform/payments",
        {
            "document_id": document["id"],
            "method": "TRANSFER",
            "reference": reference,
            "concept": "Suscripción",
            "amount_minor": amount,
            **fields,
        },
    )
    assert result.status_code == 201, result.text
    return "/platform/payments/" + result.json()["id"]


def test_billing_partial_confirmation_renewal_refund_and_exports(client):
    assert login(client, "plataforma").status_code == 200
    row = contract(client)
    path = "/platform/subscriptions/" + row["id"]
    document = post(client, path + "/renew").json()
    assert document["total_minor"] == 19900
    assert post(client, path + "/renew").json()["id"] == document["id"]
    bill = "/platform/billing/" + document["id"]
    first = new_payment(client, document, "001", 9900)
    assert post(client, first + "/confirm").json()["state"] == "CONFIRMED"
    assert get(client, bill).json()["balance_minor"] == 10000
    assert get(client, path).json()["period_end"] == row["period_end"]
    second = new_payment(client, document, "002", 10000)
    assert post(client, second + "/confirm").status_code == 200
    updated = get(client, path).json()
    assert updated["period_end"] > row["period_end"]
    assert post(client, second + "/confirm").status_code == 200
    assert get(client, path).json()["period_end"] == updated["period_end"]
    assert get(client, bill).json()["state"] == "PAID"
    assert get(client, bill + "/pdf").content.startswith(b"%PDF-")
    assert get(client, second + "/pdf").status_code == 200
    refund = {"reference": "RE-001", "amount_minor": 2500, "reason": "Devolución parcial"}
    assert post(client, second + "/refund", refund).json()["refunded_minor"] == 2500
    assert post(client, second + "/refund", refund).json()["refunded_minor"] == 2500
    assert get(client, bill).json()["balance_minor"] == 2500
    assert post(client, bill + "/void", {"reason": "Reverso manual"}).status_code == 409
    assert (
        post(
            client,
            "/platform/payments",
            {
                "document_id": document["id"],
                "method": "TRANSFER",
                "reference": "002",
                "concept": "Duplicado",
                "amount_minor": 2500,
            },
        ).status_code
        == 409
    )
    third = new_payment(client, document, "003", 2500)
    assert (
        post(client, third + "/reject", {"reason": "Comprobante inválido"}).json()["state"]
        == "REJECTED"
    )
    fourth = new_payment(client, document, "004", 1500)
    assert post(client, fourth + "/void", {"reason": "Ingreso anulado"}).json()["state"] == "VOIDED"
    assert get(client, "/platform/commercial-dashboard").json()["money"] == {}
    report = get(client, "/platform/commercial-dashboard?demo=true").json()
    assert report["money"]["GTQ"] == {
        "mrr_minor": 19900,
        "arr_minor": 238800,
        "collected_minor": 17400,
        "balance_minor": 2500,
    }
    assert b"17400" in get(client, "/platform/reports/revenue/export?format=csv&demo=true").content
    assert get(client, "/platform/reports/revenue/export?format=pdf&demo=true").content.startswith(
        b"%PDF-"
    )
    workbook = get(client, "/platform/reports/revenue/export?format=xlsx&demo=true").content
    with ZipFile(BytesIO(workbook)) as archive:
        assert b"17400" in archive.read("xl/sheet.xml")
    assert safe_cell("  =1+1").startswith("'")
    for name in ["businesses", "subscriptions", "payments", "support"]:
        assert get(client, "/platform/reports/" + name).status_code == 200
    assert login(client, "propietario.bella-studio").status_code == 200
    assert get(client, "/tenant/billing").json()["items"] == []
    assert get(client, "/tenant/billing/" + document["id"] + "/pdf").status_code == 404
    assert login(client, "propietario.glamour-nails").status_code == 200
    assert get(client, "/tenant/billing/" + document["id"] + "/pdf").status_code == 200


def test_manual_documents_and_transfer_proof(client):
    assert login(client, "plataforma").status_code == 200
    row = contract(client)
    options = {
        "subscription_id": row["id"],
        "items": [{"concept": "Servicio SaaS", "amount_minor": 25099}],
        "discount_minor": 199,
        "tax_minor": 20,
        "draft": True,
    }
    doc = post(client, "/platform/billing", options).json()
    assert doc["state"] == "DRAFT" and doc["total_minor"] == 24920
    assert post(client, "/platform/billing", options).status_code == 409
    assert post(client, f"/platform/billing/{doc['id']}/issue").json()["state"] == "ISSUED"
    assert login(client, "propietario.glamour-nails").status_code == 200
    proof = {
        "document_id": doc["id"],
        "amount_minor": 10000,
        "reference": "PR-1",
        "attachment": {
            "name": "comprobante.pdf",
            "content": b64encode(b"%PDF-1.4\n%%EOF").decode(),
        },
    }
    submitted = post(client, "/tenant/payments/submit-proof", proof)
    assert submitted.status_code == 201
    assert get(client, "/tenant/payments").json()["items"][0]["state"] == "PENDING"
    payment_id = submitted.json()["id"]
    assert login(client, "plataforma").status_code == 200
    attachment = get(client, "/platform/payments/" + payment_id + "/attachment")
    assert attachment.headers["content-disposition"].startswith("attachment")
    assert (
        post(
            client, "/platform/billing/" + doc["id"] + "/void", {"reason": "Se emitirá otro cobro"}
        ).status_code
        == 200
    )
    assert post(client, "/platform/payments/" + payment_id + "/confirm").status_code == 409


def test_tickets_notes_attachments_and_notification_scope(client):
    assert login(client, "propietario.bella-studio").status_code == 200
    created = post(
        client,
        "/tenant/support/tickets",
        {"subject": "Ayuda de facturación", "category": "PAYMENT", "body": "Consulta para soporte"},
    )
    assert created.status_code == 201
    ticket = created.json()
    own = "/tenant/support/tickets/" + ticket["id"]
    staff = "/platform/support/tickets/" + ticket["id"]
    assert login(client, "plataforma").status_code == 200
    assert get(client, "/platform/support/tickets?state=OPEN").json()["total"] == 1
    agent = get(client, "/platform/platform-staff").json()["items"][0]
    assert (
        patch(
            client, staff, {"assigned_to": agent["id"], "state": "IN_PROGRESS", "priority": "HIGH"}
        ).status_code
        == 200
    )
    internal = post(
        client,
        staff + "/reply",
        {
            "body": "Nota de plataforma",
            "internal": True,
            "attachment": {
                "name": "interno.pdf",
                "content": b64encode(b"%PDF-1.4\n%%EOF").decode(),
            },
        },
    ).json()
    assert post(client, staff + "/reply", {"body": "Respuesta pública"}).status_code == 201
    assert get(client, staff + "/messages/" + internal["id"] + "/attachment").status_code == 200
    assert get(client, staff).json()["first_response_seconds"] is not None
    assert (
        post(
            client,
            "/platform/notifications",
            {
                "title": "Aviso de plataforma",
                "body": "Aviso interno",
                "audience": "PLATFORM",
                "link": "/superadmin",
            },
        ).status_code
        == 201
    )
    notice = get(client, "/platform/notifications").json()["items"][0]
    assert post(client, f"/platform/notifications/{notice['id']}/read").status_code == 200
    assert login(client, "propietario.glamour-nails").status_code == 200
    assert get(client, own).status_code == 404
    assert post(client, own + "/reply", {"body": "No soy el destinatario"}).status_code == 404
    assert login(client, "propietario.bella-studio").status_code == 200
    assert [row["body"] for row in get(client, own).json()["messages"]] == [
        "Consulta para soporte",
        "Respuesta pública",
    ]
    assert get(client, own + "/messages/" + internal["id"] + "/attachment").status_code == 404
    assert post(client, own + "/reply", {"body": "Muchas gracias"}).status_code == 201
    assert patch(client, own, {"state": "CLOSED"}).status_code == 200
    assert post(client, own + "/reply", {"body": "No disponible"}).status_code == 409
    assert patch(client, own, {"state": "OPEN"}).status_code == 200
    assert (
        get(client, "/tenant/notifications").json()["items"][0]["title"] == "Respuesta de soporte"
    )


def test_smtp_encrypted_roundtrip_template_safety_and_rate_limit(client, monkeypatch):
    from app.modules.communications import router, service

    monkeypatch.setenv("SMTP_ALLOWED_HOSTS", "smtp.commercial.example.com")
    settings.cache_clear()
    monkeypatch.setattr(
        service.socket, "getaddrinfo", lambda *_args, **_kwargs: [(0, 0, 0, "", ("8.8.8.8", 587))]
    )
    recorded = []
    monkeypatch.setattr(router, "send_configured", lambda _row, *args: recorded.append(args))
    assert login(client, "plataforma").status_code == 200
    path = "/platform/settings/smtp"
    body = {
        "host": "smtp.commercial.example.com",
        "port": 587,
        "sender": "noreply@example.com",
        "encryption": "STARTTLS",
        "username": "usuario@example.com",
        "password": "prueba-smtp",
    }
    assert client.put(API + path, json={**body, "host": "localhost"}).status_code == 422
    outcome = client.put(API + path, json=body)
    assert outcome.status_code == 200
    assert "prueba-smtp" not in get(client, path).text
    with Session(engine()) as db:
        assert db.scalar(select(SMTPSettings)).encrypted_password != "prueba-smtp"
    for _ in range(3):
        assert (
            post(client, path + "/test", {"recipient": "demo@example.com"}).json()["outcome"]
            == "SENT"
        )
    page = get(client, "/platform/email-templates")
    template = next(row for row in page.json()["items"] if row["code"] == "owner_invite")
    uri = "/platform/email-templates/" + template["id"]
    assert (
        patch(
            client, uri, {"subject": "Bienvenido", "body": "{{usuario.no_permitido}}"}
        ).status_code
        == 422
    )
    assert (
        patch(
            client, uri, {"subject": "Bienvenido", "body": "Accede con {{enlace_invitacion}}"}
        ).json()["version"]
        == 2
    )
    assert (
        post(client, uri + "/preview", {"values": {"enlace_invitacion": "valor-de-prueba"}}).json()[
            "body"
        ]
        == "Accede con valor-de-prueba"
    )
    recipient = {"recipient": "demo@example.com"}
    assert post(client, uri + "/test", recipient).json()["outcome"] == "SENT"
    assert recorded[-1] == (
        "demo@example.com",
        "[Prueba] Bienvenido",
        "Accede con https://example.com/invitacion",
    )
    assert post(client, path + "/test", recipient).status_code == 429
    assert len(recorded) == 4
    assert get(client, "/platform/email-deliveries").json()["total"] == 4
    assert login(client, "propietario.bella-studio").status_code == 200
    assert get(client, path).status_code == 403
    assert post(client, uri + "/test", recipient).status_code == 403


def test_backup_integrity_encrypted_download_and_isolated_restore(client, monkeypatch, tmp_path):
    from app import cli

    monkeypatch.setenv("BACKUP_DIR", str(tmp_path / "archives"))
    settings.cache_clear()
    assert login(client, "plataforma").status_code == 200
    backup = post(client, "/platform/backups")
    assert backup.status_code == 201, backup.text
    item = backup.json()
    path = "/platform/backups/" + item["id"]
    assert post(client, path + "/verify").json()["valid"] is True
    assert get(client, "/platform/backups").json()["items"][0]["verified"] is True
    assert post(client, path + "/download", {"password": "incorrecta"}).status_code == 403
    payload = post(client, path + "/download", {"password": PASSWORD})
    assert payload.status_code == 200 and not payload.content.startswith(b"PK")
    restored = tmp_path / "restored"
    monkeypatch.setattr(
        "sys.argv", ["app.cli", "restore-backup", "--id", item["id"], "--output", str(restored)]
    )
    cli.main()
    assert inspect_database(restored / "restored.sqlite3") == item["revision"]
    path_for(item["id"]).write_bytes(b"defective")
    assert post(client, path + "/verify").status_code == 409
    assert get(client, "/platform/backups").json()["items"][0]["verified"] is False
    assert login(client, "propietario.bella-studio").status_code == 200
    assert get(client, "/platform/backups").status_code == 403


def test_maintenance_settings_sessions_and_platform_reports(client):
    assert login(client, "plataforma").status_code == 200
    assert (
        client.put(API + "/platform/settings/security", json={"invitation_hours": 36}).status_code
        == 200
    )
    assert (
        client.put(
            API + "/platform/settings/maintenance", json={"automatic_backups": False}
        ).status_code
        == 200
    )
    assert (
        client.put(
            API + "/platform/settings/general",
            json={"platform_name": "Raíz Beauty", "timezone": "America/Guatemala"},
        ).status_code
        == 200
    )
    assert (
        client.put(API + "/platform/settings/appearance", json={"accent": "#AA88EE"}).status_code
        == 200
    )
    assert (
        client.put(API + "/platform/settings/commercial", json={"reminders": [3, 1, 0]}).status_code
        == 200
    )
    assert get(client, "/platform/system").json()["jobs"][0]["enabled"] is False
    assert (
        get(client, "/platform/settings").json()["sections"]["security"]["invitation_hours"] == 36
    )
    current = get(client, "/platform/sessions").json()["items"][0]
    assert client.delete(API + "/platform/sessions/" + current["id"]).status_code == 409
    assert get(client, "/platform/users/" + current["user_id"]).json()["platform_roles"] == [
        "SUPER_ADMIN"
    ]
    assert login(client, "propietario.bella-studio").status_code == 200
    assert get(client, "/platform/sessions").status_code == 403
    assert login(client, "plataforma").status_code == 200
    sessions = get(client, "/platform/sessions").json()["items"]
    owner = next(row for row in sessions if row["area"] == "tenant")
    assert client.delete(API + "/platform/sessions/" + owner["id"]).status_code == 200
    business = get(client, "/platform/tenants?q=bella&subscription_state=UNASSIGNED").json()[
        "items"
    ][0]
    for dataset in ["branches", "settings", "audit", "users"]:
        assert (
            get(client, f"/platform/tenants/{business['id']}/operations/{dataset}").status_code
            == 200
        )
