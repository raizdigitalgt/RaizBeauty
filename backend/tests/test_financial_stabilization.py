from base64 import b64encode
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from zoneinfo import ZoneInfo

from conftest import API, login
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_appointments import independent, send, setup
from test_appointments import payload as appointment_payload
from test_operations import save
from test_pos import opened, sale, write

from app.database.base import utcnow
from app.database.connection import engine
from app.modules.pos import models as m
from app.modules.pos.receivables import aging_bucket
from app.modules.pos.reconciliation import reconcile_finance
from app.shared.files import valid_webp


def test_historical_credit_dashboard_and_exports(client):
    assert login(client).status_code == 200
    branch, service, _ = setup(client, 1)
    customer = save(
        client, "customers", {"name": "Cliente histórico", "branch_id": branch, "code": "HIST51"}
    )
    assert client.put(
        API + "/tenant/pos/settings",
        json={
            "credit_enabled": True,
            "credit_days": 15,
            "credit_max_open": 1,
        },
    ).is_success
    today = utcnow().astimezone(ZoneInfo("America/Guatemala")).date()
    due = str(today + timedelta(days=5))
    row = sale(client, branch, service, customer_id=customer["id"])
    account = f"sales/{row['id']}"
    assert write(client, account + "/checkout", {"version": 1, "credit_due": due}).is_success
    second = sale(client, branch, service, customer_id=customer["id"])
    assert (
        write(
            client, f"sales/{second['id']}/checkout", {"version": 1, "credit_due": due}
        ).status_code
        == 422
    )
    assert write(
        client,
        account + "/payments",
        {
            "version": 2,
            "payments": [{"method": "CARD", "amount_minor": row["total_minor"]}],
        },
    ).is_success
    with Session(engine().execution_options(write=True)) as db, db.begin():
        document = db.scalar(select(m.Payment).filter_by(sale_id=row["id"]))
        document.confirmed_at += timedelta(days=1)
    params = {"branch_id": branch, "cut": str(today)}
    aging = client.get(API + "/tenant/reports/receivable-aging", params=params)
    assert aging.is_success, aging.text
    assert aging.json()["items"][0]["balance_minor"] == row["total_minor"]
    params["cut"] = str(today + timedelta(days=1))
    assert client.get(API + "/tenant/reports/receivable-aging", params=params).json()["items"] == []
    params = {"branch_id": branch, "start": str(today), "end": str(today)}
    path = API + f"/tenant/customers/{customer['id']}/statement"
    statement = client.get(path, params=params)
    assert statement.is_success, statement.text
    assert statement.json()["totals"][0]["closing_minor"] == row["total_minor"]
    assert [row["kind"] for row in statement.json()["items"]] == ["SALE"]
    for format, magic in (("csv", b"\xef\xbb\xbf"), ("xlsx", b"PK"), ("pdf", b"%PDF-")):
        response = client.get(path, params={**params, "format": format, "inline": True})
        assert response.content.startswith(magic), response.text
    dashboard = client.get(API + "/tenant/finance/dashboard", params={**params, "daily": True})
    assert dashboard.is_success, dashboard.text
    summary = dashboard.json()["items"][0]["totals"]
    assert summary["sales_net_minor"] == row["total_minor"]
    assert summary.get("collected_minor", 0) == 0
    assert summary["receivable_minor"] == row["total_minor"]
    assert login(client, "propietario.glamour-nails").is_success
    assert client.get(path, params=params).status_code == 404


def test_separate_approval_exact_payload_and_one_use(client):
    assert login(client).is_success
    branch, service, _ = setup(client, 1)
    row = sale(client, branch, service)
    payload = {
        "version": 1,
        "lines": [{"service_id": service}],
        "discount": {
            "kind": "PERCENT",
            "amount": 2500,
            "reason": "Descuento autorizado de prueba",
        },
    }
    endpoint = API + f"/tenant/sales/{row['id']}"
    assert client.patch(endpoint, json=payload).status_code == 409
    request = write(
        client,
        f"financial-approvals/sales/{row['id']}",
        {
            "operation": "DISCOUNT",
            "payload": payload,
        },
    )
    assert request.status_code == 201, request.text
    approval = request.json()
    decision = f"financial-approvals/{approval['id']}/decision"
    body = {"decision": "APPROVED", "reason": "Autorizado por supervisor"}
    assert write(client, decision, body).status_code == 403
    assert login(client, "admin.bella-studio").is_success
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(
            pool.map(
                lambda _: independent(client, lambda other: write(other, decision, body)), range(2)
            )
        )
    assert sorted(result.status_code for result in results) == [200, 409]
    assert login(client).is_success
    bound = {**payload, "approval_id": approval["id"]}
    assert client.patch(endpoint, json={**bound, "notes": "payload diferente"}).status_code == 409
    applied = client.patch(endpoint, json=bound)
    assert applied.is_success, applied.text
    assert applied.json()["discount_minor"] == 3238
    assert client.patch(endpoint, json={**bound, "version": 2}).status_code == 409
    results = client.get(API + "/tenant/financial-approvals", params={"sale_id": row["id"]})
    assert results.json()[0]["status"] == "CONSUMED"


def test_payment_rejection_and_read_only_diagnostics(client):
    assert login(client).is_success
    branch, service, _ = setup(client, 1)
    opened(client, branch)
    assert client.post(
        API + "/tenant/payment-methods",
        json={
            "code": "PENDING",
            "name": "Depósito pendiente",
            "kind": "BANK_DEPOSIT",
            "requires_confirmation": True,
        },
    ).is_success
    row = sale(client, branch, service)
    path = f"sales/{row['id']}"
    response = write(
        client,
        path + "/checkout",
        {
            "version": 1,
            "partial": True,
            "payments": [{"method": "PENDING", "amount_minor": 1000, "reference": "BANCO-1"}],
        },
    )
    assert response.is_success, response.text
    payment = response.json()["payments"][0]
    queue = API + "/tenant/finance/reconciliation/payments"
    assert client.get(queue, params={"branch_id": branch}).json()["items"][0]["id"] == payment["id"]
    response = write(
        client,
        path + f"/payments/{payment['id']}/reject",
        {"version": 2, "reason": "Referencia no encontrada en el banco"},
    )
    assert response.is_success and response.json()["paid_minor"] == 0
    assert client.get(queue, params={"branch_id": branch, "status": "REJECTED"}).json()["items"]
    cash = client.get(API + "/tenant/cash-sessions/history", params={"branch_id": branch})
    assert cash.is_success and cash.json()["items"][0]["status"] == "OPEN"
    with Session(engine()) as db:
        assert not reconcile_finance(db)["issues"]
    with Session(engine().execution_options(write=True)) as db, db.begin():
        db.get(m.Sale, row["id"]).paid_minor = 100
    with Session(engine()) as db:
        report = reconcile_finance(db)
        assert report["mode"] == "read_only"
        assert any(item["issue"] == "source_total" for item in report["issues"])
        assert db.get(m.Sale, row["id"]).paid_minor == 100


def test_credit_adjustment_due_date_attachment_and_restore(client, monkeypatch, tmp_path):
    from sqlalchemy import create_engine

    from app.core.config import settings
    from app.modules.backups.models import BackupRecord
    from app.modules.backups.service import restore_isolated

    monkeypatch.setenv("BACKUP_DIR", str(tmp_path / "archives"))
    settings.cache_clear()
    assert login(client).is_success
    branch, service, _ = setup(client, 1)
    customer = save(
        client, "customers", {"name": "Cliente ajuste", "code": "AJU51", "branch_id": branch}
    )
    assert client.put(API + "/tenant/pos/settings", json={"credit_enabled": True}).is_success
    today = utcnow().astimezone(ZoneInfo("America/Guatemala")).date()
    row = sale(client, branch, service, customer_id=customer["id"])
    identifier = row["id"]
    assert write(
        client,
        f"sales/{identifier}/checkout",
        {"version": 1, "credit_due": str(today + timedelta(days=7))},
    ).is_success
    due = {
        "version": 2,
        "due_on": str(today + timedelta(days=15)),
        "reason": "Acuerdo de nuevo vencimiento",
    }
    proof = b"%PDF-1.4\n%%EOF"
    adjustment = {
        "version": 3,
        "amount_minor": -450,
        "reason": "Ajuste de saldo pactado",
        "attachment": {
            "name": "respaldo.pdf",
            "content": b64encode(proof).decode(),
        },
    }
    for operation, payload, endpoint in (
        ("DUE", due, "due-date"),
        ("RECEIVABLE_ADJUSTMENT", adjustment, "adjustments"),
    ):
        request = write(
            client,
            f"financial-approvals/sales/{identifier}",
            {"operation": operation, "payload": payload},
        )
        assert request.status_code == 201, request.text
        approval = request.json()["id"]
        assert login(client, "admin.bella-studio").is_success
        response = write(
            client,
            f"financial-approvals/{approval}/decision",
            {"decision": "APPROVED", "reason": "Validado en expediente"},
        )
        assert response.is_success, response.text
        assert login(client).is_success
        applied = write(
            client, f"receivables/{identifier}/{endpoint}", {**payload, "approval_id": approval}
        )
        assert applied.is_success, applied.text
    assert applied.json()["balance_minor"] == row["total_minor"] - 450
    with Session(engine()) as db:
        source = db.scalar(select(m.ReceivableAdjustment).filter_by(sale_id=identifier)).id
    path = API + f"/tenant/receivables/{identifier}/adjustments/{source}/attachment"
    assert client.get(path).content == proof
    assert login(client, "propietario.glamour-nails").is_success
    assert client.get(path).status_code == 404
    assert login(client, "plataforma").is_success
    backup = client.post(API + "/platform/backups")
    assert backup.status_code == 201, backup.text
    with Session(engine()) as db:
        restore_isolated(db.get(BackupRecord, backup.json()["id"]), tmp_path / "restored")
    isolated = create_engine("sqlite:///" + (tmp_path / "restored" / "restored.sqlite3").as_posix())
    with Session(isolated) as db:
        assert db.get(m.ReceivableAdjustment, source).amount_minor == -450
        assert db.get(m.FinancialApproval, approval).status == "CONSUMED"
        assert reconcile_finance(db)["issues"] == []
    isolated.dispose()


def test_dashboard_reconciles_deposits_gross_net_refunds_and_specialist(client):
    assert login(client).is_success
    branch, service, people = setup(client, 1)
    appointment = send(client, appointment_payload(branch, service, people[0])).json()
    base = API + f"/tenant/appointments/{appointment['id']}"
    deposit = client.post(
        base + "/deposits", json={"version": 1, "amount_minor": 3000, "method": "CASH"}
    ).json()
    assert client.post(
        API + f"/tenant/deposits/{deposit['id']}/confirm", json={"version": 2}
    ).is_success
    assert client.post(base + "/check-in", json={"version": 3}).is_success
    step = client.get(base).json()["services"][0]["id"]
    for number, status in [(4, "IN_PROGRESS"), (5, "COMPLETED")]:
        assert client.post(
            base + "/steps/" + step, json={"version": number, "status": status}
        ).is_success
    assert client.post(base + "/complete", json={"version": 6}).is_success
    row = client.post(API + f"/tenant/sales/from-appointment/{appointment['id']}", json={}).json()
    action = f"sales/{row['id']}"
    assert write(
        client,
        action + "/reconcile-deposit?reason=Registro%20histórico",
        {"version": 1, "deposit_id": deposit["id"]},
    ).is_success
    assert write(
        client,
        action + "/checkout",
        {
            "version": 1,
            "deposit_ids": [deposit["id"]],
            "payments": [{"method": "CARD", "amount_minor": 9950}],
        },
    ).is_success
    assert (
        client.get(
            API + "/tenant/finance/reconciliation/deposits", params={"branch_id": branch}
        ).json()["items"][0]["status"]
        == "APPLIED"
    )
    sale2 = sale(
        client,
        branch,
        service,
        lines=[
            {
                "service_id": service,
                "specialist_id": people[0],
                "discount": {"kind": "FIXED", "amount": 500, "reason": "Promoción de prueba"},
            }
        ],
    )
    action = f"sales/{sale2['id']}"
    paid = write(
        client,
        action + "/checkout",
        {
            "version": 1,
            "payments": [{"method": "CARD", "amount_minor": 12700}],
            "tips": [{"amount_minor": 250, "specialist_id": people[0]}],
        },
    )
    assert paid.is_success, paid.text
    line = paid.json()["lines"][0]["id"]
    assert write(
        client,
        action + "/refund",
        {
            "version": 2,
            "reason": "Anulado por cliente",
            "method": "CARD",
            "lines": [{"line_id": line, "quantity": 1}],
        },
    ).is_success
    assert write(
        client,
        "expenses",
        {
            "branch_id": branch,
            "amount_minor": 900,
            "category": "Insumos",
            "concept": "Desinfectante",
            "method": "TRANSFER",
        },
    ).is_success
    today = str(utcnow().astimezone(ZoneInfo("America/Guatemala")).date())
    path = API + "/tenant/finance/dashboard"
    params = {"branch_id": branch, "start": today, "end": today}
    dashboard = client.get(path, params=params)
    assert dashboard.is_success, dashboard.text
    row = dashboard.json()["items"][0]
    assert row["totals"]["sales_gross_minor"] == 25900
    assert row["totals"]["sales_net_minor"] == 25400
    assert row["totals"]["collected_minor"] == 22650
    assert row["totals"]["refunds_minor"] == 12450
    assert (
        row["totals"]["deposits_received_minor"] == row["totals"]["deposits_applied_minor"] == 3000
    )
    assert row["totals"].get("deposits_available_minor", 0) == 0
    assert row["totals"]["expenses_minor"] == 900
    assert row["totals"]["tip_generated_minor"] == 250
    assert row["groups"]["methods"] == {"CARD": 22650}
    assert client.get(path, params={**params, "specialist_id": people[0]}).is_success
    assert (
        client.get(path, params={**params, "payment_method": "CARD", "format": "xlsx"}).content[:2]
        == b"PK"
    )
    assert len(client.get(path, params={"start": today, "end": today}).json()["items"]) == 2
    for days, expected in [
        (None, "UNDATED"),
        (0, "CURRENT"),
        (1, "DAYS_1_30"),
        (30, "DAYS_1_30"),
        (31, "DAYS_31_60"),
        (61, "DAYS_61_90"),
        (91, "OVER_90"),
    ]:
        assert aging_bucket(days) == expected


def test_validates_webp_container_and_payment_attachment(client):
    from base64 import b64decode

    picture = b64decode("UklGRiIAAABXRUJQVlA4IBYAAAAwAQCdASoBAAEADsD+JaQAA3AAAAAA")
    assert valid_webp(picture)
    assert not valid_webp(picture[:-1])
    assert not valid_webp(b"RIFF" + picture[4:8] + b"WAVE" + picture[12:])
    assert login(client).is_success
    branch, service, _ = setup(client, 1)
    row = sale(client, branch, service)
    path = f"sales/{row['id']}"
    leg = {
        "method": "CARD",
        "amount_minor": row["total_minor"],
        "attachment": {"name": "adjunto.webp", "content": b64encode(picture[:-1]).decode()},
    }
    assert write(client, path + "/checkout", {"version": 1, "payments": [leg]}).status_code == 422
    leg["attachment"]["content"] = b64encode(picture).decode()
    paid = write(client, path + "/checkout", {"version": 1, "payments": [leg]})
    assert paid.is_success, paid.text
    payment = paid.json()["payments"][0]
    download = client.get(API + "/tenant/" + path + f"/payments/{payment['id']}/attachment")
    assert download.content == picture and download.headers["content-type"] == "image/webp"


def test_specialist_statement_settlements_and_thermal_receipt(client):
    assert login(client).is_success
    branch, service, people = setup(client, 1)
    worker = people[0]
    save(
        client,
        "commission-rules",
        {
            "name": "Comisión histórica 51",
            "service_id": service,
            "employee_id": worker,
            "kind": "NET",
            "amount": 2000,
        },
    )
    assert client.put(
        API + "/tenant/pos/settings",
        json={
            "receipt_business_name": "Nombre histórico del recibo",
            "receipt_paper": "THERMAL_80",
        },
    ).is_success
    row = sale(client, branch, service, lines=[{"service_id": service, "specialist_id": worker}])
    endpoint = f"sales/{row['id']}"
    paid = write(
        client,
        endpoint + "/checkout",
        {
            "version": 1,
            "payments": [{"method": "CARD", "amount_minor": 13200}],
            "tips": [{"amount_minor": 250, "specialist_id": worker}],
        },
    )
    assert paid.is_success, paid.text
    assert client.put(
        API + "/tenant/pos/settings", json={"receipt_business_name": "Marca nueva"}
    ).is_success
    thermal = client.get(API + "/tenant/" + endpoint + "/receipt/pdf")
    assert b"/MediaBox [0 0 227 567]" in thermal.content
    assert b"Nombre hist" in thermal.content and b"Marca nueva" not in thermal.content
    assert (
        b"/MediaBox [0 0 612 792]"
        in client.get(
            API + "/tenant/" + endpoint + "/receipt/pdf", params={"paper": "LETTER"}
        ).content
    )
    today = str(utcnow().astimezone(ZoneInfo("America/Guatemala")).date())
    params = {"branch_id": branch, "start": today, "end": today, "employee_id": worker}
    statement = API + "/tenant/commissions/statement"
    report = client.get(statement, params=params)
    assert report.is_success, report.text
    assert report.json()["closing"] == {"COMMISSION": 2590, "TIP": 250}
    assert client.get(statement, params={**params, "format": "pdf"}).content.startswith(b"%PDF-")
    for entry, verb in (("commissions", "commission-settlements"), ("tips", "tip-settlements")):
        earnings = client.get(API + "/tenant/" + entry, params={"branch_id": branch}).json()
        proof = b"%PDF-1.4\n%%EOF"
        created = write(
            client,
            verb,
            {
                "branch_id": branch,
                "employee_id": worker,
                "earning_ids": [earnings[0]["id"]],
                "method": "TRANSFER",
                "attachment": {"name": "comprobante.pdf", "content": b64encode(proof).decode()},
            },
        )
        assert created.is_success, created.text
        settlement = "commission-settlements/" + created.json()["id"]
        assert write(client, settlement + "/confirm").is_success
        assert client.get(API + "/tenant/" + settlement + "/attachment").content == proof
    report = client.get(statement, params=params)
    assert report.is_success, report.text
    assert report.json()["closing"] == {"COMMISSION": 0, "TIP": 0}
    assert login(client, "especialista.bella-studio").is_success
    assert client.get(statement, params=params).status_code == 403
    personal = client.get(API + "/tenant/commissions/my/statement", params=params)
    assert personal.is_success and not personal.json()["items"]


def test_dashboard_cash_history_and_finance_compensation(client):
    assert login(client).is_success
    assert client.put(
        API + "/tenant/pos/settings",
        json={"cash_review_required": False, "ledger_approval_required": False},
    ).is_success
    branch, service, _ = setup(client, 1)
    _, origin = opened(client, branch, "ORIGIN51")
    _, target = opened(client, branch, "TARGET51")
    assert write(
        client,
        "cash-transfers",
        {
            "source": origin,
            "destination": target,
            "amount_minor": 300,
            "note": "Fondo de caja",
        },
    ).is_success
    expense = write(
        client,
        "expenses",
        {
            "branch_id": branch,
            "amount_minor": 450,
            "method": "CASH",
            "cash_session_id": origin,
            "category": "Insumos",
            "concept": "Compra de toallas",
        },
    )
    assert expense.is_success, expense.text
    assert write(
        client,
        f"finance/entries/{expense.json()['id']}/reverse",
        {
            "reason": "Compensación documentada",
            "cash_session_id": origin,
        },
    ).is_success
    closed = write(
        client,
        f"cash-sessions/{origin}/close",
        {"amount_minor": 4500, "note": "Diferencia de prueba"},
    )
    assert closed.is_success, closed.text
    query = {"branch_id": branch}
    history = client.get(API + "/tenant/cash-sessions/history", params=query).json()["items"]
    assert {row["status"] for row in history} == {"OPEN", "CLOSED"}
    assert client.get(
        API + "/tenant/cash-sessions/history", params={**query, "format": "csv"}
    ).is_success
    voucher = client.get(API + f"/tenant/cash-sessions/{origin}/receipt").json()
    assert client.get(API + f"/tenant/financial-receipts/{voucher['id']}/pdf").content.startswith(
        b"%PDF-"
    )
    today = str(utcnow().astimezone(ZoneInfo("America/Guatemala")).date())
    metrics = client.get(
        API + "/tenant/finance/dashboard", params={**query, "end": today, "daily": True}
    ).json()["items"][0]["totals"]
    assert metrics["expenses_minor"] == 0
    assert metrics["open_sessions"] == 1
    assert metrics["cash_difference_minor"] == -200
    assert metrics["cash_in_minor"] == 10450
    assert metrics["cash_out_minor"] == 450
    row = sale(client, branch, service)
    request = {"operation": "VOID", "payload": {"version": 1, "reason": "Registro desistido"}}
    response = write(client, f"financial-approvals/sales/{row['id']}", request)
    assert response.is_success, response.text
    approval = response.json()["id"]
    assert write(
        client,
        f"financial-approvals/{approval}/decision",
        {
            "decision": "CANCELLED",
            "reason": "Desistió de la solicitud",
        },
    ).is_success
    assert (
        write(
            client, f"sales/{row['id']}/void", {**request["payload"], "approval_id": approval}
        ).status_code
        == 409
    )
    assert write(client, f"sales/{row['id']}/void", request["payload"]).is_success
    with Session(engine()) as db:
        assert reconcile_finance(db)["issues"] == []
