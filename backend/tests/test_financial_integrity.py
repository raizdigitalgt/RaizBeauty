from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from conftest import API, login
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_appointments import independent, setup
from test_operations import change, save
from test_pos import opened, sale, write

from app.database.connection import engine
from app.modules.pos import models as m
from app.modules.pos.reconciliation import reconcile_finance


def approve(client, identifier):
    assert login(client, "admin.bella-studio").is_success
    assert write(
        client,
        f"financial-approvals/{identifier}/decision",
        {
            "decision": "APPROVED",
            "reason": "Validación independiente",
        },
    ).is_success
    assert login(client).is_success


def race(client, first, second):
    with ThreadPoolExecutor(max_workers=2) as pool:
        calls = [pool.submit(independent, client, action) for action in (first, second)]
        return [call.result() for call in calls]


def test_variant_addon_package_and_snapshot(client):
    assert login(client).is_success
    branch, service, _ = setup(client, 1)
    assert client.post(
        API + f"/tenant/services/{service}/variants",
        json={
            "code": "LARGO",
            "name": "Largo",
            "price_minor": 18000,
            "duration": 55,
        },
    ).is_success
    addon = save(
        client,
        "service-addons",
        {"name": "Decoración", "price_minor": 525, "duration": 5, "max_quantity": 2},
    )
    change(client, f"services/{service}/addons", [addon["id"]])
    package = save(
        client,
        "service-packages",
        {
            "name": "Paquete de salón",
            "price_minor": 15001,
            "items": [{"service_id": service, "variant_codes": ["LARGO"]}],
        },
    )
    config = client.get(API + "/tenant/pos/configuration", params={"branch_id": branch})
    assert config.is_success, config.text
    assert config.json()["packages"][0]["id"] == package["id"]
    picked = {
        "service_id": service,
        "variant_code": "LARGO",
        "addons": [{"id": addon["id"], "quantity": 2}],
        "notes": "Detalle seleccionado",
    }
    body = {
        "branch_id": branch,
        "lines": [picked],
        "packages": [{"package_id": package["id"], "selections": [picked]}],
    }
    quoted = client.post(API + "/tenant/pos/quote", json=body)
    assert quoted.is_success, quoted.text
    assert quoted.json()["total_minor"] == 35101 and quoted.json()["total_minutes"] == 160
    created = write(client, "sales", body)
    assert created.is_success, created.text
    row = created.json()
    assert sum(line["total_minor"] for line in row["lines"]) == row["total_minor"] == 35101
    assert {line["unit_minor"] for line in row["lines"]} == {19050, 16051}
    assert {line["variant_name"] for line in row["lines"]} == {"Largo"}
    malformed = {**picked, "addons": [{"id": addon["id"], "quantity": 3}]}
    assert write(client, "sales", {"branch_id": branch, "lines": [malformed]}).status_code == 422
    assert login(client, "propietario.glamour-nails").is_success
    assert (
        client.get(API + "/tenant/pos/configuration", params={"branch_id": branch}).status_code
        == 404
    )


def test_price_request_and_checkout_race(client):
    assert login(client).is_success
    branch, service, _ = setup(client, 1)
    row = sale(client, branch, service)
    path = f"sales/{row['id']}"
    body = {
        "version": 1,
        "line_id": row["lines"][0]["id"],
        "unit_minor": 14000,
        "kind": "CUSTOM",
        "reason": "Precio acordado por el salón",
    }
    assert write(client, path + "/price", body).status_code == 409
    pending = write(client, f"financial-approvals/{path}", {"operation": "PRICE", "payload": body})
    assert pending.is_success, pending.text
    identifier = pending.json()["id"]
    assert (
        write(
            client,
            f"financial-approvals/{identifier}/decision",
            {"decision": "APPROVED", "reason": "Intento propio"},
        ).status_code
        == 403
    )
    approve(client, identifier)
    bound = {**body, "approval_id": identifier}
    assert write(client, path + "/price", {**bound, "unit_minor": 13500}).status_code == 409
    price, payment = race(
        client,
        lambda other: write(other, path + "/price", bound),
        lambda other: write(
            other,
            path + "/checkout",
            {"version": 1, "payments": [{"method": "CARD", "amount_minor": 12950}]},
        ),
    )
    assert sorted([price.status_code, payment.status_code]) == [200, 409]
    with Session(engine()) as db:
        current = db.get(m.Sale, row["id"])
        assert current.version == 2
        assert (current.total_minor, current.paid_minor) == (
            (14000, 0) if price.is_success else (12950, 12950)
        )
        assert db.get(m.FinancialApproval, identifier).status == (
            "CONSUMED" if price.is_success else "APPROVED"
        )
        assert reconcile_finance(db)["issues"] == []


def test_cash_review_freezes_corrects_and_closes(client):
    assert login(client).is_success
    branch, service, _ = setup(client, 1)
    _, cash = opened(client, branch)
    _, second = opened(client, branch, "SECOND")
    path = f"cash-sessions/{cash}/close"
    body = {"amount_minor": 4600, "note": "Diferencia del arqueo", "denominations": {"100": 46}}
    pending = write(client, path, body)
    assert pending.is_success, pending.text
    initial = pending.json()
    assert initial["status"] == "UNDER_REVIEW" and initial["difference_minor"] == -400
    row = sale(client, branch, service)
    assert (
        write(
            client,
            f"sales/{row['id']}/checkout",
            {
                "version": 1,
                "cash_session_id": cash,
                "payments": [{"method": "CASH", "amount_minor": 12950}],
            },
        ).status_code
        == 409
    )
    assert (
        write(
            client,
            "cash-transfers",
            {
                "source": second,
                "destination": cash,
                "amount_minor": 100,
                "note": "Bloqueado por arqueo",
            },
        ).status_code
        == 409
    )
    old = initial["approval_id"]
    corrected = {**body, "amount_minor": 4500, "denominations": {"100": 45}, "review_version": 1}
    updated = write(client, path, corrected)
    assert updated.is_success, updated.text
    current = updated.json()
    assert current["version"] == 2 and current["expected_minor"] == 5000
    with Session(engine()) as db:
        assert db.get(m.FinancialApproval, old).status == "CANCELLED"
    approve(client, current["approval_id"])
    finished = {**corrected, "review_version": 2, "approval_id": current["approval_id"]}
    key = str(uuid4())
    success, retry = race(
        client,
        lambda other: write(other, path, finished, key),
        lambda other: write(other, path, finished, key),
    )
    assert success.is_success and success.json() == retry.json()
    assert write(client, path, {**finished, "note": "Distinto"}, key).status_code == 409
    with Session(engine()) as db:
        session = db.get(m.CashSession, cash)
        assert (
            session.closed_at
            and session.closing_review is None
            and session.closing["difference_minor"] == -500
        )
        assert db.get(m.FinancialApproval, current["approval_id"]).status == "CONSUMED"
        assert len(list(db.scalars(select(m.Receipt).filter_by(source_id=cash, kind="CJA")))) == 1
        assert reconcile_finance(db)["issues"] == []


def test_compensation_race_minor_and_restoration(client, monkeypatch, tmp_path):
    from sqlalchemy import create_engine

    from app.core.config import settings
    from app.modules.backups.models import BackupRecord
    from app.modules.backups.service import restore_isolated

    monkeypatch.setenv("BACKUP_DIR", str(tmp_path / "backups"))
    settings.cache_clear()
    assert login(client).is_success
    branch, _, _ = setup(client, 1)
    original = write(
        client,
        "expenses",
        {
            "branch_id": branch,
            "amount_minor": 1500,
            "category": "Materiales",
            "concept": "Compra documentada",
            "method": "TRANSFER",
        },
    ).json()
    path = f"finance/entries/{original['id']}"
    body = {"amount_minor": 450, "reason": "Corrección de importe"}
    first, second = race(
        client,
        lambda other: write(other, path + "/compensation-request", body),
        lambda other: write(other, path + "/compensation-request", body),
    )
    assert sorted([first.status_code, second.status_code]) == [201, 409]
    identifier = next(item.json()["id"] for item in (first, second) if item.is_success)
    approve(client, identifier)
    new = write(client, path + "/reverse", {**body, "approval_id": identifier})
    assert new.is_success, new.text
    assert new.json()["amount_minor"] == 450 and new.json()["original_id"] == original["id"]
    assert write(client, path + "/reverse", {**body, "approval_id": identifier}).status_code == 409
    assert login(client, "plataforma").is_success
    backup = client.post(API + "/platform/backups")
    assert backup.status_code == 201, backup.text
    with Session(engine()) as db:
        restore_isolated(db.get(BackupRecord, backup.json()["id"]), tmp_path / "restored")
    restored = create_engine("sqlite:///" + (tmp_path / "restored" / "restored.sqlite3").as_posix())
    with Session(restored) as db:
        assert db.get(m.FinanceEntry, original["id"]).amount_minor == -1500
        assert db.get(m.FinancialApproval, identifier).status == "CONSUMED"
        assert reconcile_finance(db)["issues"] == []
    restored.dispose()


def test_pos_catalog_cart_filters_history_and_receipts(client):
    assert login(client).is_success
    branch, service, _ = setup(client, 1)
    customer = save(
        client, "customers", {"name": "Cliente de caja", "code": "C52", "branch_id": branch}
    )
    book = API + "/tenant/"
    product = client.post(
        book + "pos/products",
        json={
            "code": "POS52",
            "sku": "SKU52",
            "name": "Esmalte azul",
            "price_minor": 500,
            "branches": [branch],
            "barcode": "51953",
        },
    )
    assert product.status_code == 201, product.text
    assert (
        client.get(book + "pos/catalog", params={"branch_id": branch, "q": "51953"}).json()[
            "items"
        ][0]["id"]
        == product.json()["id"]
    )
    listing = client.get(book + "pos/products", params={"branch_id": branch})
    assert listing.is_success and listing.json()[0]["id"] == product.json()["id"]
    update = {
        "code": "POS52",
        "sku": "SKU52",
        "name": "Esmalte actualizado",
        "price_minor": 550,
        "branches": [branch],
    }
    assert client.put(book + f"pos/products/{product.json()['id']}", json=update).is_success
    row = sale(client, branch, service, customer_id=customer["id"])
    path = f"sales/{row['id']}"
    assert client.get(book + path).json()["customer_id"] == customer["id"]
    assert client.post(book + path + "/hold", json={"version": 1}).json()["status"] == "ON_HOLD"
    assert client.post(book + path + "/hold", json={"version": 2}).status_code == 409
    assert client.post(book + path + "/resume", json={"version": 2}).json()["status"] == "OPEN"
    query = {"branch_id": branch, "customer_id": customer["id"], "status": "OPEN", "q": "Cliente"}
    assert client.get(book + "sales", params=query).json()["items"][0]["id"] == row["id"]
    assert client.get(book + "pos/pending-accounts", params=query).json()["items"]
    assert client.get(book + "receivables", params=query).json()["items"] == []
    assert (
        client.get(book + f"customers/{customer['id']}/sales").json()["items"][0]["id"] == row["id"]
    )
    assert {entry["action"] for entry in client.get(book + path + "/history").json()} >= {
        "pos.hold",
        "pos.resume",
    }
    paid = write(
        client,
        path + "/checkout",
        {"version": 3, "payments": [{"method": "CARD", "amount_minor": 12950}]},
    )
    assert paid.is_success, paid.text
    voucher = client.get(book + path + "/receipt")
    assert voucher.is_success, voucher.text
    assert client.post(book + path + "/receipt/reprint").json()["id"] == voucher.json()["id"]
    assert client.get(book + path + "/receipts").json()[0]["id"] == voucher.json()["id"]
    assert client.get(book + f"financial-receipts/{voucher.json()['id']}/pdf").content.startswith(
        b"%PDF-"
    )


def test_reports_and_cash_permissions_cover_operational_balances(client):
    from datetime import timedelta

    from app.database.base import utcnow

    assert login(client).is_success
    branch, _, _ = setup(client, 1)
    _, cash = opened(client, branch)
    book = API + "/tenant/"
    assert client.get(book + "cash-registers", params={"branch_id": branch}).json()
    assert (
        client.get(book + "cash-sessions/current", params={"branch_id": branch}).json()[0]["id"]
        == cash
    )
    assert write(
        client,
        f"cash-sessions/{cash}/movements",
        {"kind": "FUND_IN", "amount_minor": 100, "note": "Ingreso de caja"},
    ).is_success
    count = write(
        client, f"cash-sessions/{cash}/count", {"amount_minor": 5100, "denominations": {"100": 51}}
    )
    assert count.is_success and count.json()["difference_minor"] == 0
    assert (
        write(
            client,
            f"cash-sessions/{cash}/count",
            {"amount_minor": 5100, "denominations": {"100": 1}},
        ).status_code
        == 422
    )
    income = write(
        client,
        "other-income",
        {
            "branch_id": branch,
            "amount_minor": 1000,
            "method": "TRANSFER",
            "concept": "Ingreso registrado",
            "category": "Servicios",
        },
    )
    assert income.is_success, income.text
    assert (
        client.get(book + "other-income", params={"branch_id": branch}).json()[0]["id"]
        == income.json()["id"]
    )
    now = utcnow()
    params = {
        "branch_id": branch,
        "start": (now - timedelta(hours=1)).isoformat(),
        "end": (now + timedelta(hours=1)).isoformat(),
    }
    for topic in ("cash", "expenses", "receivables", "commissions", "profitability"):
        result = client.get(book + "reports/" + topic, params=params)
        assert result.is_success, result.text
    for format, magic in (("csv", b"\xef\xbb\xbf"), ("xlsx", b"PK"), ("pdf", b"%PDF-")):
        assert client.get(
            book + "reports/expenses", params={**params, "format": format}
        ).content.startswith(magic)
    assert login(client, "especialista.bella-studio").is_success
    assert client.get(book + "reports/expenses", params=params).status_code == 403


def test_transfer_close_race_and_concurrent_tip_settlement(client):
    assert login(client).is_success
    branch, service, staff = setup(client, 1)
    _, origin = opened(client, branch, "SOURCE52")
    _, destination = opened(client, branch, "TARGET52")
    moved, closed = race(
        client,
        lambda other: write(
            other,
            "cash-transfers",
            {
                "source": origin,
                "destination": destination,
                "amount_minor": 50,
                "note": "Transferencia concurrente",
            },
        ),
        lambda other: write(
            other,
            f"cash-sessions/{origin}/close",
            {"amount_minor": 5000, "note": "Cierre concurrente"},
        ),
    )
    assert closed.is_success and moved.status_code in {200, 409}
    with Session(engine()) as db:
        session = db.get(m.CashSession, origin)
        assert session.closing["difference_minor"] == (50 if moved.is_success else 0)
        transfers = list(db.scalars(select(m.Movement).where(m.Movement.kind.like("TRANSFER_%"))))
        assert sorted(row.amount_minor for row in transfers) == (
            [-50, 50] if moved.is_success else []
        )
    row = sale(client, branch, service)
    assert write(
        client,
        f"sales/{row['id']}/checkout",
        {
            "version": 1,
            "payments": [{"method": "CARD", "amount_minor": 13200}],
            "tips": [{"specialist_id": staff[0], "amount_minor": 250}],
        },
    ).is_success
    tip = client.get(API + "/tenant/tips", params={"branch_id": branch}).json()[0]
    settlement = write(
        client,
        "tip-settlements",
        {
            "branch_id": branch,
            "employee_id": staff[0],
            "earning_ids": [tip["id"]],
            "method": "TRANSFER",
        },
    ).json()
    path = f"commission-settlements/{settlement['id']}/confirm"
    replies = race(client, lambda other: write(other, path), lambda other: write(other, path))
    assert sorted(item.status_code for item in replies) == [200, 409]
    with Session(engine()) as db:
        assert db.get(m.Earning, tip["id"]).settlement_id == settlement["id"]
        assert db.get(m.Settlement, settlement["id"]).snapshot["amount_minor"] == 250
        assert reconcile_finance(db)["issues"] == []


def test_price_reduction_restrictions_and_diagnostic_tampering(client):
    assert login(client).is_success
    branch, service, _ = setup(client, 1)
    row = sale(client, branch, service)
    path = f"sales/{row['id']}"
    proposal = {
        "version": 1,
        "line_id": row["lines"][0]["id"],
        "unit_minor": 10500,
        "kind": "CORRECTION",
        "reason": "Corrección solicitada",
    }
    assert (
        write(
            client,
            f"financial-approvals/{path}",
            {"operation": "PRICE", "payload": {**proposal, "unit_minor": 12950}},
        ).status_code
        == 422
    )
    request = write(
        client, f"financial-approvals/{path}", {"operation": "PRICE", "payload": proposal}
    )
    assert request.is_success, request.text
    identifier = request.json()["id"]
    approve(client, identifier)
    assert client.put(
        API + "/tenant/pos/settings", json={"discount_excluded_items": [service]}
    ).is_success
    applied = {**proposal, "approval_id": identifier}
    assert write(client, path + "/price", applied).status_code == 422
    assert client.put(API + "/tenant/pos/settings", json={"discount_excluded_items": []}).is_success
    assert write(client, path + "/price", applied).is_success
    assert (
        client.patch(
            API + "/tenant/" + path, json={"version": 2, "lines": [{"service_id": service}]}
        ).status_code
        == 409
    )
    with Session(engine().execution_options(write=True)) as db, db.begin():
        approved = db.get(m.FinancialApproval, identifier)
        approved.version = 2
        approved.description = {**approved.description, "requested_minor": 10400}
    with Session(engine()) as db:
        codes = {item["issue"] for item in reconcile_finance(db)["issues"]}
        assert {"invalid_financial_approval", "price_without_approval"} <= codes


def test_receivable_competing_installments_and_unique_receipt_numbers(client):
    from datetime import timedelta
    from zoneinfo import ZoneInfo

    from app.database.base import utcnow

    assert login(client).is_success
    branch, service, _ = setup(client, 1)
    customer = save(
        client, "customers", {"name": "Cliente concurrente", "code": "FIN-52", "branch_id": branch}
    )
    assert client.put(API + "/tenant/pos/settings", json={"credit_enabled": True}).is_success
    issue = utcnow().astimezone(ZoneInfo("America/Guatemala")).date() + timedelta(days=10)
    row = sale(client, branch, service, customer_id=customer["id"])
    assert write(
        client, f"sales/{row['id']}/checkout", {"version": 1, "credit_due": str(issue)}
    ).is_success
    route = f"receivables/{row['id']}/payments"
    payload = {"version": 2, "payments": [{"method": "CARD", "amount_minor": 12950}]}
    first, second = race(
        client,
        lambda other: write(other, route, payload),
        lambda other: write(other, route, payload),
    )
    assert sorted([first.status_code, second.status_code]) == [200, 409]
    another = sale(client, branch, service)
    third = sale(client, branch, service)

    def pay(other, item):
        return write(other, f"sales/{item['id']}/checkout", {**payload, "version": 1})

    results = race(client, lambda other: pay(other, another), lambda other: pay(other, third))
    assert all(item.is_success for item in results)
    with Session(engine()) as db:
        payments = list(
            db.scalars(select(m.Payment).filter_by(sale_id=row["id"], status="CONFIRMED"))
        )
        assert len(payments) == 1 and payments[0].amount_minor == 12950
        receipts = list(db.scalars(select(m.Receipt).filter_by(branch_id=branch, kind="VTA")))
        assert len(receipts) == len({item.code for item in receipts}) == 3
        assert db.get(m.Sequence, (receipts[0].tenant_id, branch, "VTA")).number == 3


def test_approval_and_correction_race_leave_only_latest_cash_review(client):
    from conftest import HEADERS
    from fastapi.testclient import TestClient

    assert login(client).is_success
    branch, _, _ = setup(client, 1)
    _, cash = opened(client, branch)
    endpoint = f"cash-sessions/{cash}/close"
    review = write(client, endpoint, {"amount_minor": 4400, "note": "Arqueo inicial"}).json()
    old = review["approval_id"]
    with TestClient(client.app, base_url="http://localhost:3000", headers=HEADERS) as supervisor:
        assert login(supervisor, "admin.bella-studio").is_success
        with ThreadPoolExecutor(max_workers=2) as pool:
            approving = pool.submit(
                write,
                supervisor,
                f"financial-approvals/{old}/decision",
                {"decision": "APPROVED", "reason": "Verificación simultánea"},
            )
            correcting = pool.submit(
                write,
                client,
                endpoint,
                {"amount_minor": 4300, "note": "Recuento explícito", "review_version": 1},
            )
        assert approving.result().status_code in {200, 409}
        assert correcting.result().is_success
    with Session(engine()) as db:
        row = db.get(m.CashSession, cash)
        assert row.closed_at is None and row.closing_review["version"] == 2
        assert row.closing_review["difference_minor"] == -700
        assert db.get(m.FinancialApproval, old).status == "CANCELLED"
        assert db.get(m.FinancialApproval, row.closing_review["approval_id"]).status == "PENDING"
        assert len(list(db.scalars(select(m.CashCount).filter_by(session_id=cash)))) == 2


def test_refund_races_commission_settlement_without_rewriting_original(client):
    assert login(client).is_success
    branch, service, staff = setup(client, 1)
    save(
        client,
        "commission-rules",
        {
            "name": "Comisión concurrente",
            "service_id": service,
            "employee_id": staff[0],
            "kind": "NET",
            "amount": 1000,
        },
    )
    row = sale(client, branch, service, lines=[{"service_id": service, "specialist_id": staff[0]}])
    endpoint = f"sales/{row['id']}"
    assert write(
        client,
        endpoint + "/checkout",
        {"version": 1, "payments": [{"method": "CARD", "amount_minor": 12950}]},
    ).is_success
    commission = client.get(API + "/tenant/commissions", params={"branch_id": branch}).json()[0]
    prepared = write(
        client,
        "commission-settlements",
        {
            "branch_id": branch,
            "employee_id": staff[0],
            "earning_ids": [commission["id"]],
            "method": "TRANSFER",
        },
    )
    assert prepared.is_success
    settlement = prepared.json()["id"]
    results = race(
        client,
        lambda other: write(other, f"commission-settlements/{settlement}/confirm"),
        lambda other: write(
            other,
            endpoint + "/refund",
            {
                "version": 2,
                "method": "CARD",
                "reason": "Devolución autorizada",
                "lines": [{"line_id": row["lines"][0]["id"], "quantity": 1}],
            },
        ),
    )
    assert all(result.is_success for result in results)
    with Session(engine()) as db:
        assert db.get(m.Settlement, settlement).snapshot["amount_minor"] == 1295
        entries = list(db.scalars(select(m.Earning).filter_by(sale_id=row["id"])))
        assert sorted((item.kind, item.amount_minor) for item in entries) == [
            ("ADJUSTMENT", -1295),
            ("COMMISSION", 1295),
        ]
        assert next(item for item in entries if item.kind == "ADJUSTMENT").settlement_id is None
        assert db.get(m.Sale, row["id"]).status == "REFUNDED"
