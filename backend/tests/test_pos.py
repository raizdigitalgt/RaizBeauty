from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from uuid import uuid4

from conftest import API, login
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_appointments import independent, payload, send, setup
from test_operations import save
from test_tenants import get, post

from app.database.base import utcnow
from app.database.connection import engine
from app.modules.pos import models as m


def write(client, path, data=None, key=None):
    return client.post(
        API + "/tenant/" + path, json=data, headers={"Idempotency-Key": key or str(uuid4())}
    )


def opened(client, branch, code="MAIN"):
    row = post(
        client,
        "/tenant/cash-registers",
        {"branch_id": branch, "name": "Caja " + code, "code": code},
    )
    assert row.status_code == 201, row.text
    result = write(client, f"cash-registers/{row.json()['id']}/open", {"amount_minor": 5000})
    assert result.status_code == 201, result.text
    return row.json()["id"], result.json()["id"]


def sale(client, branch, service, **fields):
    result = write(
        client, "sales", {"branch_id": branch, "lines": [{"service_id": service}], **fields}
    )
    assert result.status_code == 201, result.text
    return result.json()


def test_mixed_checkout_idempotency_receipt_refund_and_cash(client):
    assert login(client).status_code == 200
    branch, service, _ = setup(client, 1)
    _, cash = opened(client, branch)
    product = post(
        client,
        "/tenant/pos/products",
        {
            "name": "Producto de prueba",
            "code": "P50",
            "sku": "P50",
            "price_minor": 2549,
        },
    )
    assert product.status_code == 201, product.text
    row = sale(
        client,
        branch,
        service,
        lines=[{"service_id": service}, {"product_id": product.json()["id"]}],
    )
    path = "sales/" + row["id"]
    assert row["total_minor"] == 15499
    body = {
        "version": 1,
        "cash_session_id": cash,
        "payments": [
            {"method": "CASH", "amount_minor": 5499, "tendered_minor": 6000},
            {"method": "CARD", "amount_minor": 10000},
        ],
    }
    result = write(client, path + "/checkout", body, "checkout-test-phase5")
    assert result.status_code == 200, result.text
    assert result.json() == write(client, path + "/checkout", body, "checkout-test-phase5").json()
    assert result.json()["status"] == "PAID"
    assert get(client, f"/tenant/cash-sessions/{cash}").json()["expected_minor"] == 10499
    receipt = get(client, "/tenant/" + path + "/receipt").json()
    assert receipt["code"] == "VTA-000001" and receipt["snapshot"]["paid_minor"] == 15499
    assert get(client, "/tenant/" + path + "/receipt/pdf").content.startswith(b"%PDF")
    line = next(item for item in result.json()["lines"] if item["kind"] == "PRODUCT")
    refund = {
        "version": 2,
        "reason": "Producto devuelto",
        "method": "CASH",
        "cash_session_id": cash,
        "lines": [{"line_id": line["id"], "quantity": 1}],
    }
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(
            pool.map(
                lambda _: independent(client, lambda other: write(other, path + "/refund", refund)),
                range(2),
            )
        )
    assert sorted(result.status_code for result in responses) == [200, 409]
    assert get(client, f"/tenant/cash-sessions/{cash}").json()["expected_minor"] == 7950
    close = write(
        client,
        f"cash-sessions/{cash}/close",
        {"amount_minor": 7900, "note": "Diferencia verificada"},
    )
    assert close.json()["difference_minor"] == -50, close.text
    assert (
        write(
            client,
            f"cash-sessions/{cash}/movements",
            {"kind": "FUND_IN", "amount_minor": 1, "note": "Ajuste"},
        ).status_code
        == 409
    )


def test_completed_appointment_and_deposit_applied_once(client):
    assert login(client).status_code == 200
    branch, service, people = setup(client, 1)
    appointment = send(client, payload(branch, service, people[0])).json()
    base = "/tenant/appointments/" + appointment["id"]
    deposit = post(
        client, base + "/deposits", {"version": 1, "amount_minor": 3000, "method": "CASH"}
    ).json()
    assert (
        post(client, "/tenant/deposits/" + deposit["id"] + "/confirm", {"version": 2}).status_code
        == 200
    )
    assert post(client, base + "/check-in", {"version": 3}).status_code == 200
    step = get(client, base).json()["services"][0]["id"]
    assert (
        post(client, base + "/steps/" + step, {"version": 4, "status": "IN_PROGRESS"}).status_code
        == 200
    )
    assert (
        post(client, base + "/steps/" + step, {"version": 5, "status": "COMPLETED"}).status_code
        == 200
    )
    assert post(client, base + "/complete", {"version": 6}).status_code == 200
    row = post(client, "/tenant/sales/from-appointment/" + appointment["id"], {}).json()
    assert row["lines"][0]["step_id"] == step and row["total_minor"] == 12950
    path = "sales/" + row["id"]
    request = {"version": 1, "deposit_id": deposit["id"]}
    assert write(client, path + "/apply-deposit", request).status_code == 409
    assert (
        write(
            client, path + "/reconcile-deposit?reason=Confirmado%20en%20libro", request
        ).status_code
        == 200
    )
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(
            pool.map(
                lambda _: independent(
                    client, lambda other: write(other, path + "/apply-deposit", request)
                ),
                range(2),
            )
        )
    assert sorted(result.status_code for result in responses) == [200, 409]
    paid = write(
        client,
        path + "/checkout",
        {"version": 2, "payments": [{"method": "CARD", "amount_minor": 9950}]},
    )
    assert paid.status_code == 200, paid.text
    assert paid.json()["paid_minor"] == 9950 and paid.json()["deposit_minor"] == 3000
    with Session(engine()) as db:
        assert (
            len(list(db.scalars(select(m.Sale).filter_by(appointment_id=appointment["id"])))) == 1
        )
        assert len(list(db.scalars(select(m.DepositApplication)))) == 1
        assert not list(db.scalars(select(m.Movement)))


def test_credit_pending_payments_and_report_separate_sale_from_cash(client):
    assert login(client).status_code == 200
    branch, service, _ = setup(client, 1)
    customer = save(
        client, "customers", {"name": "Cliente crédito", "code": "CRED5", "branch_id": branch}
    )
    response = client.put(API + "/tenant/pos/settings", json={"credit_enabled": True})
    assert response.status_code == 200, response.text
    config = post(
        client,
        "/tenant/payment-methods",
        {
            "code": "REVIEW",
            "name": "Transferencia con autorización",
            "kind": "TRANSFER",
            "requires_confirmation": True,
            "requires_reference": True,
        },
    )
    assert config.status_code == 200
    row = sale(client, branch, service, customer_id=customer["id"])
    location = "sales/" + row["id"]
    result = write(
        client,
        location + "/checkout",
        {
            "version": 1,
            "credit_due": (utcnow().date() + timedelta(days=10)).isoformat(),
            "payments": [{"method": "REVIEW", "amount_minor": 4000, "reference": "REC-50"}],
        },
    )
    assert result.status_code == 200, result.text
    assert result.json()["paid_minor"] == 0
    payment = result.json()["payments"][0]["id"]
    action = location + "/payments/" + payment + "/confirm"
    with ThreadPoolExecutor(max_workers=2) as pool:
        replies = list(
            pool.map(
                lambda _: independent(client, lambda other: write(other, action, {"version": 2})),
                range(2),
            )
        )
    assert sorted(result.status_code for result in replies) == [200, 409]
    final = write(
        client,
        "receivables/" + row["id"] + "/payments",
        {
            "version": 3,
            "payments": [{"method": "CARD", "amount_minor": 8950}],
        },
    )
    assert final.json()["status"] == "PAID", final.text
    end = utcnow()
    report = client.get(
        API + "/tenant/reports/sales",
        params={
            "branch_id": branch,
            "start": (end - timedelta(hours=1)).isoformat(),
            "end": end.isoformat(),
        },
    )
    assert (
        report.json()["items"][0]["sold_minor"]
        == report.json()["items"][0]["collected_minor"]
        == 12950
    )
    assert login(client, "propietario.glamour-nails").status_code == 200
    assert get(client, "/tenant/" + location).status_code == 404


def test_commission_settlement_race_and_refund_adjustment(client):
    assert login(client).status_code == 200
    branch, service, people = setup(client, 1)
    save(
        client,
        "commission-rules",
        {
            "name": "Regla del POS",
            "service_id": service,
            "employee_id": people[0],
            "kind": "NET",
            "amount": 2000,
        },
    )
    row = sale(client, branch, service, lines=[{"service_id": service, "specialist_id": people[0]}])
    path = "sales/" + row["id"]
    result = write(
        client,
        path + "/checkout",
        {"version": 1, "payments": [{"method": "CARD", "amount_minor": 12950}]},
    )
    assert result.status_code == 200, result.text
    items = client.get(API + "/tenant/commissions", params={"branch_id": branch}).json()
    assert items[0]["amount_minor"] == 2590
    body = {
        "branch_id": branch,
        "employee_id": people[0],
        "earning_ids": [items[0]["id"]],
        "method": "TRANSFER",
    }
    settlement = write(client, "commission-settlements", body)
    assert settlement.status_code == 201, settlement.text
    action = "commission-settlements/" + settlement.json()["id"] + "/confirm"
    with ThreadPoolExecutor(max_workers=2) as pool:
        replies = list(
            pool.map(lambda _: independent(client, lambda other: write(other, action)), range(2))
        )
    assert sorted(result.status_code for result in replies) == [200, 409]
    refund = write(
        client,
        path + "/refund",
        {
            "version": 2,
            "reason": "Corrección autorizada",
            "method": "CARD",
            "lines": [{"line_id": result.json()["lines"][0]["id"], "quantity": 1}],
        },
    )
    assert refund.status_code == 200, refund.text
    changes = client.get(API + "/tenant/commissions", params={"branch_id": branch}).json()
    assert sorted(item["amount_minor"] for item in changes) == [-2590, 2590]


def test_cash_checkout_and_close_are_serialized(client):
    assert login(client).status_code == 200
    branch, service, _ = setup(client, 1)
    register = post(
        client,
        "/tenant/cash-registers",
        {"branch_id": branch, "name": "Caja carrera", "code": "RACE"},
    ).json()["id"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        replies = list(
            pool.map(
                lambda _: independent(
                    client,
                    lambda other: write(
                        other, f"cash-registers/{register}/open", {"amount_minor": 5000}
                    ),
                ),
                range(2),
            )
        )
    assert sorted(result.status_code for result in replies) == [201, 409]
    cash = next(result.json()["id"] for result in replies if result.status_code == 201)
    row = sale(client, branch, service)
    with ThreadPoolExecutor(max_workers=2) as pool:
        payment = pool.submit(
            independent,
            client,
            lambda other: write(
                other,
                f"sales/{row['id']}/checkout",
                {
                    "version": 1,
                    "cash_session_id": cash,
                    "payments": [{"method": "CASH", "amount_minor": 12950}],
                },
            ),
        )
        closing = pool.submit(
            independent,
            client,
            lambda other: write(
                other,
                f"cash-sessions/{cash}/close",
                {"amount_minor": 5000, "note": "Arqueo simultáneo"},
            ),
        )
    assert payment.result().status_code in {200, 409}
    assert closing.result().status_code == 200
    assert closing.result().json()["expected_minor"] == (
        17950 if payment.result().status_code == 200 else 5000
    )


def test_financial_restore_and_demo(client, tmp_path, monkeypatch):
    from sqlalchemy import create_engine

    from app.core.config import settings
    from app.modules.backups.models import BackupRecord
    from app.modules.backups.service import restore_isolated
    from app.modules.operations.demo import seed_demo_operations
    from app.modules.pos.demo import seed_demo_finance

    monkeypatch.setenv("BACKUP_DIR", str(tmp_path / "archives"))
    settings.cache_clear()
    with Session(engine().execution_options(write=True)) as db, db.begin():
        seed_demo_operations(db)
        seed_demo_finance(db)
        first = list(
            db.scalars(select(m.Sale.id).where(m.Sale.origin == "DEMO").order_by(m.Sale.id))
        )
        seed_demo_finance(db)
        assert len(first) == 2
        assert first == list(
            db.scalars(select(m.Sale.id).where(m.Sale.origin == "DEMO").order_by(m.Sale.id))
        )
    assert login(client, "plataforma").status_code == 200
    backup = post(client, "/platform/backups")
    assert backup.status_code == 201, backup.text
    with Session(engine()) as db:
        assert (
            restore_isolated(db.get(BackupRecord, backup.json()["id"]), tmp_path / "restored")[
                "revision"
            ]
            == "0017_inventory_close"
        )
    copy = create_engine("sqlite:///" + (tmp_path / "restored" / "restored.sqlite3").as_posix())
    try:
        with Session(copy) as db:
            row = db.get(m.Sale, first[0])
            assert row.status == "PAID"
            assert len(list(db.scalars(select(m.Payment).filter_by(sale_id=row.id)))) == 2
            assert (
                db.scalar(select(m.Receipt).filter_by(sale_id=row.id)).snapshot["total_minor"]
                == row.total_minor
            )
    finally:
        copy.dispose()


def test_cash_transfer_tip_and_compensating_expense(client):
    assert login(client).status_code == 200
    branch, service, people = setup(client, 1)
    _, first = opened(client, branch, "ONE")
    _, second = opened(client, branch, "TWO")
    transfer = write(
        client,
        "cash-transfers",
        {
            "source": first,
            "destination": second,
            "amount_minor": 2000,
            "note": "Fondo compartido",
        },
    )
    assert transfer.status_code == 200, transfer.text
    assert get(client, f"/tenant/cash-sessions/{first}").json()["expected_minor"] == 3000
    assert get(client, f"/tenant/cash-sessions/{second}").json()["expected_minor"] == 7000
    expense = write(
        client,
        "expenses",
        {
            "branch_id": branch,
            "amount_minor": 500,
            "category": "Limpieza",
            "concept": "Materiales de limpieza",
            "method": "CASH",
            "cash_session_id": first,
        },
    )
    assert expense.status_code == 201, expense.text
    record = "finance/entries/" + expense.json()["id"] + "/reverse"
    reversal = {"reason": "Corrección del gasto", "cash_session_id": first}
    assert write(client, record, reversal).status_code == 409
    approval = write(
        client, record.removesuffix("/reverse") + "/compensation-request", reversal
    ).json()["id"]
    assert login(client, "admin.bella-studio").is_success
    assert write(
        client,
        f"financial-approvals/{approval}/decision",
        {"decision": "APPROVED", "reason": "Revisión del gasto"},
    ).is_success
    assert login(client).is_success
    assert write(client, record, {**reversal, "approval_id": approval}).status_code == 200
    assert write(client, record, reversal).status_code == 409
    row = sale(client, branch, service)
    payment = write(
        client,
        "sales/" + row["id"] + "/checkout",
        {
            "version": 1,
            "payments": [{"method": "CASH", "amount_minor": 13950}],
            "cash_session_id": first,
            "tips": [{"specialist_id": people[0], "amount_minor": 1000}],
        },
    )
    assert payment.status_code == 200, payment.text
    assert payment.json()["total_minor"] == 12950 and payment.json()["tip_minor"] == 1000
    paid = client.get(API + "/tenant/tips", params={"branch_id": branch}).json()
    draft = write(
        client,
        "tip-settlements",
        {
            "branch_id": branch,
            "employee_id": people[0],
            "earning_ids": [paid[0]["id"]],
            "cash_session_id": first,
            "method": "CASH",
        },
    )
    assert draft.status_code == 201, draft.text
    assert (
        write(client, "commission-settlements/" + draft.json()["id"] + "/confirm").status_code
        == 200
    )
    assert get(client, f"/tenant/cash-sessions/{first}").json()["expected_minor"] == 15950
