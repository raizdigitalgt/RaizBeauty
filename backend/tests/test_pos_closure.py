from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from conftest import API, login
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_appointments import independent, payload, send, setup
from test_operations import save
from test_pos import sale, write

from app.database.connection import engine
from app.modules.pos import models as m
from app.modules.pos.reconciliation import reconcile_finance


def race(client, *actions):
    with ThreadPoolExecutor(max_workers=len(actions)) as pool:
        replies = [pool.submit(independent, client, action) for action in actions]
    return [reply.result() for reply in replies]


def approve(client, sale_id, body):
    result = write(
        client,
        f"financial-approvals/sales/{sale_id}",
        {"operation": "FUND_CORRECTION", "payload": body},
    )
    assert result.status_code == 201, result.text
    approval = result.json()["id"]
    assert login(client, "admin.bella-studio").is_success
    decision = write(
        client,
        f"financial-approvals/{approval}/decision",
        {"decision": "APPROVED", "reason": "Revisión independiente"},
    )
    assert decision.is_success, decision.text
    assert login(client).is_success
    return {**body, "approval_id": approval}


def appointment_funds(client, branch, service, specialist):
    appointment = send(client, payload(branch, service, specialist)).json()
    base = API + f"/tenant/appointments/{appointment['id']}"
    deposit = client.post(
        base + "/deposits", json={"version": 1, "amount_minor": 6000, "method": "TRANSFER"}
    )
    assert deposit.status_code == 201, deposit.text
    identifier = deposit.json()["id"]
    assert client.post(
        API + f"/tenant/deposits/{identifier}/confirm", json={"version": 2}
    ).is_success
    assert client.post(base + "/check-in", json={"version": 3}).is_success
    step = client.get(base).json()["services"][0]["id"]
    for number, state in [(4, "IN_PROGRESS"), (5, "COMPLETED")]:
        assert client.post(
            base + f"/steps/{step}", json={"version": number, "status": state}
        ).is_success
    assert client.post(base + "/complete", json={"version": 6}).is_success
    row = client.post(API + f"/tenant/sales/from-appointment/{appointment['id']}", json={}).json()
    assert write(
        client,
        f"sales/{row['id']}/reconcile-deposit?reason=Confirmado%20en%20banco",
        {"version": 1, "deposit_id": identifier},
    ).is_success
    return row, identifier


def test_edit_open_and_partial_with_competing_version(client):
    assert login(client).is_success
    branch, service, _ = setup(client, 1)
    row = sale(client, branch, service)
    path = "/tenant/sales/" + row["id"]
    assert client.post(
        API + f"/tenant/services/{service}/variants",
        json={
            "code": "LARGA",
            "name": "Larga",
            "price_minor": 16000,
            "duration": 45,
        },
    ).is_success
    edit = {
        "version": 1,
        "lines": [
            {
                "line_id": row["lines"][0]["id"],
                "service_id": service,
                "variant_code": "LARGA",
                "quantity": 2,
            }
        ],
    }
    outcomes = race(
        client,
        lambda other: other.patch(API + path, json=edit),
        lambda other: other.patch(API + path, json=edit),
    )
    assert sorted(item.status_code for item in outcomes) == [200, 409]
    assert write(
        client,
        f"sales/{row['id']}/checkout",
        {"version": 2, "partial": True, "payments": [{"method": "CARD", "amount_minor": 20000}]},
    ).is_success
    assert (
        client.patch(
            API + path, json={**edit, "version": 3, "lines": [{"service_id": service}]}
        ).status_code
        == 409
    )
    assert client.patch(
        API + path, json={**edit, "version": 3, "notes": "Cotización actualizada"}
    ).is_success
    assert write(
        client,
        f"sales/{row['id']}/payments",
        {"version": 4, "payments": [{"method": "CARD", "amount_minor": 12000}]},
    ).is_success
    assert client.patch(API + path, json={**edit, "version": 5}).status_code == 409
    with Session(engine()) as db:
        current = db.get(m.Sale, row["id"])
        assert (current.total_minor, current.paid_minor, current.version) == (32000, 32000, 5)
        assert reconcile_finance(db)["issues"] == []
    competing = sale(client, branch, service)
    competing_path = f"sales/{competing['id']}"
    edit_result, charge = race(
        client,
        lambda other: other.patch(
            API + "/tenant/" + competing_path,
            json={
                "version": 1,
                "lines": [
                    {"line_id": competing["lines"][0]["id"], "service_id": service, "quantity": 2}
                ],
            },
        ),
        lambda other: write(
            other,
            competing_path + "/checkout",
            {
                "version": 1,
                "payments": [{"method": "CARD", "amount_minor": 12950}],
            },
        ),
    )
    assert sorted([edit_result.status_code, charge.status_code]) == [200, 409]
    with Session(engine()) as db:
        current = db.get(m.Sale, competing["id"])
        assert (current.total_minor, current.paid_minor, current.version) == (
            (25900, 0, 2) if edit_result.is_success else (12950, 12950, 2)
        )


def test_split_deposit_refund_and_restore(client, monkeypatch, tmp_path):
    from sqlalchemy import create_engine

    from app.core.config import settings
    from app.modules.backups.models import BackupRecord
    from app.modules.backups.service import restore_isolated

    monkeypatch.setenv("BACKUP_DIR", str(tmp_path / "archives"))
    settings.cache_clear()
    assert login(client).is_success
    branch, service, people = setup(client, 1)
    row, deposit = appointment_funds(client, branch, service, people[0])
    identifier = row["id"]
    path = f"sales/{identifier}"
    edit = client.patch(
        API + "/tenant/" + path, json={"version": 1, "lines": [{"service_id": service}]}
    )
    assert edit.is_success, edit.text
    historical = next(item for item in edit.json()["lines"] if item["step_id"])
    assert historical["id"] == row["lines"][0]["id"] and historical["unit_minor"] == 12950
    body = {"version": 2, "deposit_id": deposit, "amount_minor": 4500}
    key = str(uuid4())
    first, second = race(
        client,
        lambda other: write(other, path + "/apply-deposit", body, key),
        lambda other: write(other, path + "/apply-deposit", body),
    )
    assert sorted([first.status_code, second.status_code]) == [200, 409]
    if first.is_success:
        assert (
            write(client, path + "/apply-deposit", {**body, "amount_minor": 4501}, key).status_code
            == 409
        )
    release = approve(
        client,
        identifier,
        {
            "kind": "DEPOSIT_RELEASE",
            "version": 3,
            "source_id": client.get(API + "/tenant/" + path).json()["deposit_applications"][0][
                "id"
            ],
            "amount_minor": 500,
            "reason": "Liberación de parte del anticipo",
        },
    )
    results = race(
        client,
        lambda other: write(other, path + "/fund-corrections", release),
        lambda other: write(other, path + "/fund-corrections", release),
    )
    assert sorted(item.status_code for item in results) == [201, 409]
    assert write(
        client, path + "/apply-deposit", {"version": 4, "deposit_id": deposit, "amount_minor": 1000}
    ).is_success
    assert (
        client.get(API + "/tenant/" + path).json()["available_deposits"][0]["amount_minor"] == 1000
    )
    assert write(
        client,
        path + "/checkout",
        {"version": 5, "payments": [{"method": "CARD", "amount_minor": 20900}]},
    ).is_success

    def refund_request(line, version):
        return {
            "version": version,
            "method": "CARD",
            "reason": "Devolución documentada",
            "lines": [{"line_id": line["id"], "quantity": 1}],
        }

    lines = edit.json()["lines"]
    refund, application = race(
        client,
        lambda other: write(other, path + "/refund", refund_request(lines[0], 6)),
        lambda other: write(
            other, path + "/apply-deposit", {"version": 6, "deposit_id": deposit, "amount_minor": 1}
        ),
    )
    assert refund.is_success and application.status_code == 409
    refunds = race(
        client,
        lambda other: write(other, path + "/refund", refund_request(lines[1], 7)),
        lambda other: write(other, path + "/refund", refund_request(lines[1], 7)),
    )
    assert sorted(result.status_code for result in refunds) == [200, 409]
    refunded = client.get(API + "/tenant/" + path).json()["refunds"]
    assert (
        sum(
            fund["amount_minor"]
            for item in refunded
            for fund in item["funds"]
            if fund["kind"] == "DEPOSIT"
        )
        == 5000
    )
    payment = client.get(API + "/tenant/" + path).json()["payments"][0]
    document = approve(
        client,
        identifier,
        {
            "kind": "PAYMENT_DOCUMENT",
            "version": 8,
            "source_id": payment["id"],
            "reference": "BANCO-CORREGIDO-RESTORE",
            "reason": "Referencia histórica documentada",
        },
    )
    replay_key = str(uuid4())
    corrected = write(client, path + "/fund-corrections", document, replay_key)
    assert corrected.status_code == 201, corrected.text
    assert login(client, "plataforma").is_success
    backup = client.post(API + "/platform/backups")
    assert backup.status_code == 201, backup.text
    with Session(engine()) as db:
        restore_isolated(db.get(BackupRecord, backup.json()["id"]), tmp_path / "restored")
    restored = create_engine("sqlite:///" + (tmp_path / "restored" / "restored.sqlite3").as_posix())
    with Session(restored) as db:
        assert db.get(m.Sale, identifier).refunded_minor == 25900
        assert db.get(m.FinancialApproval, release["approval_id"]).status == "CONSUMED"
        assert (
            db.get(m.FundCorrection, corrected.json()["id"]).snapshot["reference"]
            == "BANCO-CORREGIDO-RESTORE"
        )
        assert reconcile_finance(db)["issues"] == []
        from types import SimpleNamespace

        from app.modules.pos.router import execute
        from app.modules.pos.schemas import FundCorrection

        restored_sale = db.get(m.Sale, identifier)
        context = SimpleNamespace(
            id=restored_sale.tenant_id,
            identity=SimpleNamespace(user=SimpleNamespace(id=restored_sale.actor_id)),
        )

        def unexpected():
            raise AssertionError("El reintento volvió a ejecutar la corrección.")

        replay = execute(
            db,
            context,
            "fund_correction",
            replay_key,
            FundCorrection(**document),
            unexpected,
            identifier,
        )
        assert replay == corrected.json()
    restored.dispose()


def test_payment_document_and_reassignment_preserve_sources(client):
    assert login(client).is_success
    branch, service, _ = setup(client, 1)
    customer = save(
        client, "customers", {"name": "Cliente corrección", "code": "CORR52", "branch_id": branch}
    )
    origin, destination = [
        sale(client, branch, service, customer_id=customer["id"]) for _ in range(2)
    ]
    for current in (origin, destination):
        result = write(
            client,
            f"sales/{current['id']}/checkout",
            {
                "version": 1,
                "partial": True,
                "payments": [
                    {"method": "TRANSFER", "amount_minor": 2500, "reference": "BANCO-ORIGINAL"}
                ],
            },
        )
        assert result.is_success, result.text
        current["payment_id"] = result.json()["payments"][0]["id"]
    path = f"sales/{origin['id']}/fund-corrections"
    document = approve(
        client,
        origin["id"],
        {
            "kind": "PAYMENT_DOCUMENT",
            "source_id": origin["payment_id"],
            "version": 2,
            "reference": "BANCO-CORREGIDO",
            "reason": "Referencia documentada",
        },
    )
    assert write(client, path, document).status_code == 201
    reassignment = approve(
        client,
        origin["id"],
        {
            "kind": "PAYMENT_REASSIGN",
            "source_id": origin["payment_id"],
            "version": 3,
            "target_sale_id": destination["id"],
            "target_version": 2,
            "amount_minor": 1000,
            "reason": "Pago aplicado a cuenta equivocada",
        },
    )
    assert write(client, path, reassignment).status_code == 201
    with Session(engine()) as db:
        assert db.get(m.Sale, origin["id"]).paid_minor == 1500
        assert db.get(m.Sale, destination["id"]).paid_minor == 3500
        original = db.get(m.Payment, origin["payment_id"])
        assert (original.amount_minor, original.reference) == (2500, "BANCO-ORIGINAL")
        assert not list(db.scalars(select(m.Movement)))
        assert not reconcile_finance(db)["issues"]
    assert login(client, "propietario.glamour-nails").is_success
    assert client.get(API + "/tenant/" + path).status_code == 404
    assert write(client, path, reassignment).status_code == 404


def test_reconciliation_competes_with_application_without_overspending(client):
    assert login(client).is_success
    branch, service, people = setup(client, 1)
    row, deposit = appointment_funds(client, branch, service, people[0])
    path = f"sales/{row['id']}"
    recognition = client.get(API + "/tenant/" + path).json()["available_deposits"][0][
        "recognition_id"
    ]
    correction = approve(
        client,
        row["id"],
        {
            "kind": "DEPOSIT_RECONCILIATION",
            "source_id": recognition,
            "version": 1,
            "amount_minor": 4000,
            "reason": "Importe confirmado en el comprobante",
        },
    )
    results = race(
        client,
        lambda other: write(other, path + "/fund-corrections", correction),
        lambda other: write(
            other,
            path + "/apply-deposit",
            {"version": 1, "deposit_id": deposit, "amount_minor": 4000},
        ),
    )
    assert sorted(result.status_code for result in results) in ([200, 409], [201, 409])
    with Session(engine()) as db:
        persisted = db.get(m.Sale, row["id"])
        assert persisted.version == 2
        assert persisted.deposit_minor == (0 if results[0].is_success else 4000)
        assert db.get(m.FinancialApproval, correction["approval_id"]).status == (
            "CONSUMED" if results[0].is_success else "APPROVED"
        )
        assert not reconcile_finance(db)["issues"]


def test_reassignment_competes_with_abono_and_preserves_both_accounts(client):
    assert login(client).is_success
    branch, service, _ = setup(client, 1)
    customer = save(
        client,
        "customers",
        {"name": "Cliente con dos cuentas", "code": "DOS52", "branch_id": branch},
    )
    origin, destination = [
        sale(client, branch, service, customer_id=customer["id"]) for _ in range(2)
    ]
    for row in (origin, destination):
        result = write(
            client,
            f"sales/{row['id']}/checkout",
            {
                "version": 1,
                "partial": True,
                "payments": [{"method": "TRANSFER", "amount_minor": 2500}],
            },
        )
        assert result.is_success, result.text
        row["payment"] = result.json()["payments"][0]["id"]
    bound = approve(
        client,
        origin["id"],
        {
            "kind": "PAYMENT_REASSIGN",
            "source_id": origin["payment"],
            "version": 2,
            "target_sale_id": destination["id"],
            "target_version": 2,
            "amount_minor": 1000,
            "reason": "Abono asignado al documento equivocado",
        },
    )
    corrected, paid = race(
        client,
        lambda other: write(other, f"sales/{origin['id']}/fund-corrections", bound),
        lambda other: write(
            other,
            f"sales/{destination['id']}/payments",
            {"version": 2, "partial": True, "payments": [{"method": "CARD", "amount_minor": 1000}]},
        ),
    )
    assert corrected.is_success != paid.is_success
    with Session(engine()) as db:
        assert db.get(m.Sale, destination["id"]).paid_minor == 3500
        assert db.get(m.Sale, origin["id"]).paid_minor == (1500 if corrected.is_success else 2500)
        assert len(list(db.scalars(select(m.FundCorrection)))) == int(corrected.is_success)
        assert not reconcile_finance(db)["issues"]


def test_demo_editable_and_partial_examples_are_idempotent(client):
    from app.modules.appointments.demo import seed_demo_appointments
    from app.modules.commercial.demo import seed_demo_commercial
    from app.modules.operations.demo import seed_demo_operations
    from app.modules.pos.demo import seed_demo_finance

    with Session(engine().execution_options(write=True)) as db, db.begin():
        seed_demo_commercial(db)
        seed_demo_operations(db)
        seed_demo_appointments(db)
        seed_demo_finance(db)
        query = select(m.Sale).where(
            m.Sale.notes.in_(("Cuenta editable de demostración", "Pago parcial de demostración"))
        )
        original = {row.id: (row.status, row.paid_minor) for row in db.scalars(query)}
        assert len(original) == 4 and {value[0] for value in original.values()} == {
            "OPEN",
            "PARTIALLY_PAID",
        }
        corrections = {row.id for row in db.scalars(select(m.FundCorrection))}
        assert len(corrections) == 2
        seed_demo_finance(db)
        assert {row.id: (row.status, row.paid_minor) for row in db.scalars(query)} == original
        assert {row.id for row in db.scalars(select(m.FundCorrection))} == corrections
        assert not reconcile_finance(db)["issues"]
