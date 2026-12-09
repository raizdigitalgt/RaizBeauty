from datetime import timedelta
from io import BytesIO
from zipfile import ZipFile

from conftest import API, login
from test_inventory import balance, change, product_sale, start
from test_pos import write
from test_tenants import get

from app.database.base import utcnow


def test_blind_reading_uses_capture_snapshot_and_hides_values(client):
    branch, wh, item, product, _ = start(client)
    count = change(
        client,
        "counts",
        {
            "warehouse_id": wh,
            "mode": "BLIND",
            "note": "Inventario periódico",
            "lines": [{"item_id": item, "counted_milli": 0}],
        },
    )
    assert count["data"]["lines"][0]["counted_milli"] is None
    path = f"counts/{count['id']}"
    change(client, path + "/submit", {"version": 1, "note": "Revisión"}, status=409)
    reading = change(
        client,
        path + "/readings",
        {
            "version": 1,
            "note": "Captura física",
            "readings": [{"item_id": item, "counted_milli": 4000}],
        },
        method="PUT",
    )
    assert reading["data"]["lines"][0]["counted_milli"] == 4000
    assert "expected_milli" not in reading["data"]["lines"][0]
    sale = product_sale(client, branch, product)
    change(
        client,
        f"sales/{sale['id']}/lines/{sale['lines'][0]['id']}/deliver",
        {"warehouse_id": wh, "note": "Venta posterior al conteo"},
    )
    change(client, path + "/submit", {"version": 2, "note": "Enviar a revisión"})
    history_path = "/tenant/inventory/documents/" + count["id"] + "/history"
    hidden = get(client, history_path).json()
    assert "expected_milli" not in hidden["document"]["data"]["lines"][0]
    assert hidden["events"] == []
    change(client, path + "/confirm", {"version": 3, "note": "Revisión inválida"}, status=409)
    assert login(client, "admin.bella-studio").status_code == 200
    assert (
        get(client, history_path).json()["document"]["data"]["lines"][0]["expected_milli"] == 5000
    )
    change(client, path + "/confirm", {"version": 3, "note": "Revisión independiente"})
    assert balance(client, branch, wh)["quantity_milli"] == 3000


def test_historical_stock_and_export_follow_cutoff(client):
    branch, wh, item, product, _ = start(client, quantity=5000, value=499)
    archive = utcnow()
    sale = product_sale(client, branch, product)
    change(
        client,
        f"sales/{sale['id']}/lines/{sale['lines'][0]['id']}/deliver",
        {"warehouse_id": wh, "note": "Entrega posterior al corte"},
    )
    root = API + "/tenant/inventory/reports/historical"
    params = {"branch_id": branch, "cutoff": archive.isoformat()}
    response = client.get(root, params=params)
    assert response.status_code == 200, response.text
    before = response.json()
    assert before["total_by_currency"] == {"GTQ": 499}
    assert before["positions"][0]["quantity_milli"] == 5000
    assert before["positions"][0]["average_cost_minor_per_unit"] == 100
    after = client.get(
        root, params={**params, "start": archive.isoformat(), "cutoff": utcnow().isoformat()}
    ).json()
    assert (after["positions"][0]["initial_milli"], after["positions"][0]["exits_milli"]) == (
        5000,
        1000,
    )
    assert after["positions"][0]["item_id"] == item
    for fmt in ("pdf", "csv", "xlsx"):
        exported = client.post(root + "/" + fmt, params=params)
        assert exported.status_code == 200, exported.text
        if fmt == "xlsx":
            with ZipFile(BytesIO(exported.content)) as workbook:
                sheet = workbook.read("xl/sheet.xml")
                assert b'<c t="n"><v>5000</v>' in sheet
                assert b"<autoFilter" in sheet and b"<f>" not in sheet
        elif fmt == "pdf":
            assert exported.content.startswith(b"%PDF")
        else:
            assert "499" in exported.text
    assert login(client, "propietario.glamour-nails").status_code == 200
    assert client.get(root, params=params).status_code == 404


def test_profitability_reports_pending_then_historical_cost(client):
    branch, wh, _, product, _ = start(client, quantity=5000, value=500)
    sale = product_sale(client, branch, product)
    assert (
        write(
            client,
            f"sales/{sale['id']}/checkout",
            {"version": 1, "payments": [{"method": "CARD", "amount_minor": 1000}]},
        ).status_code
        == 200
    )
    root = API + "/tenant/inventory/reports/profitability"
    first = utcnow()
    params = {
        "branch_id": branch,
        "cutoff": first.isoformat(),
        "start": (first - timedelta(days=1)).isoformat(),
        "group_by": "product",
    }
    response = client.get(root, params=params)
    assert response.status_code == 200, response.text
    pending = response.json()["total_by_currency"]["GTQ"]
    assert pending["pending_cost_lines"] == 1 and pending["contribution_minor"] is None
    change(
        client,
        f"sales/{sale['id']}/lines/{sale['lines'][0]['id']}/deliver",
        {"warehouse_id": wh, "note": "Entregado después de pagar"},
    )
    assert client.get(root, params=params).json()["total_by_currency"]["GTQ"] == pending
    result = client.get(root, params={**params, "cutoff": utcnow().isoformat()}).json()
    assert result["total_by_currency"]["GTQ"]["contribution_minor"] == 900
    assert result["rows"][0]["cost_status"] == "CONFIRMED"


def test_supplier_balance_at_cutoff(client):
    from test_inventory import order

    branch, wh, item, _, today = start(client)
    root = API + "/tenant/inventory/reports/supplier-statement"
    purchase = order(client, wh, item)
    receipt = change(
        client,
        purchase + "/receipts",
        {
            "version": 3,
            "note": "Factura para estado de cuenta",
            "invoice": "CORTE-1",
            "due_on": today.isoformat(),
            "lines": [{"item_id": item, "quantity_milli": 1000, "value_minor": 217}],
        },
    )
    payable = receipt["payable"]["id"]
    first = utcnow()
    change(
        client,
        f"payables/{payable}/payments",
        {"amount_minor": 100, "method": "CARD", "reference": "CORTE-PAGO"},
    )
    params = {"branch_id": branch, "cutoff": first.isoformat()}
    report = client.get(root, params=params).json()
    assert report["rows"][0]["balance_minor"] == 217
    assert report["rows"][0]["events"] == []
    report = client.get(root, params={**params, "cutoff": utcnow().isoformat()}).json()
    assert report["rows"][0]["balance_minor"] == 117
    assert report["rows"][0]["events"][0]["reference"] == "CORTE-PAGO"
    assert client.post(root + "/xlsx", params=params).status_code == 200


def test_multisite_history_keeps_stock_by_branch(client):
    from sqlalchemy.orm import Session

    from app.database.connection import engine
    from app.modules.commercial.demo import seed_demo_commercial
    from app.modules.inventory.demo import seed_demo_inventory

    with Session(engine().execution_options(write=True)) as db, db.begin():
        seed_demo_commercial(db)
        assert seed_demo_inventory(db)
    assert login(client).status_code == 200
    root = API + "/tenant/inventory/reports/historical"
    params = {"cutoff": utcnow().isoformat()}
    report = client.get(root, params=params)
    assert report.status_code == 200, report.text
    result = report.json()
    assert len(result["branches"]) == 2
    assert (
        sum(row["value_minor"] for row in result["by_branch"]) == result["total_by_currency"]["GTQ"]
    )
    branch_id = next(iter(result["branches"]))
    only_one = client.get(root, params={**params, "branch_id": branch_id}).json()
    assert only_one["total_by_currency"]["GTQ"] < result["total_by_currency"]["GTQ"]
    assert login(client, "recepcion.bella-studio").status_code == 200
    assert client.get(root, params=params).status_code == 403


def test_two_count_approvals_apply_one_adjustment(client):
    from test_inventory import concurrent_inventory_writes

    branch, wh, item, _, _ = start(client)
    count = change(
        client,
        "counts",
        {
            "warehouse_id": wh,
            "note": "Captura para revisión concurrente",
            "lines": [{"item_id": item, "counted_milli": 4000}],
        },
    )
    endpoint = f"counts/{count['id']}"
    change(client, endpoint + "/submit", {"version": 1, "note": "Revisar conteo"})
    assert login(client, "admin.bella-studio").status_code == 200
    data = {"version": 2, "note": "Confirmación"}
    results = concurrent_inventory_writes(client, [(endpoint + "/confirm", data)] * 2)
    assert sorted(result.status_code for result in results) == [200, 409]
    stock = balance(client, branch, wh)
    assert (stock["quantity_milli"], stock["value_minor"]) == (4000, 400)


def test_transfer_approval_is_bound_to_version(client):
    branch, wh, item, _, _ = start(client)
    dest = change(client, "warehouses", {"branch_id": branch, "code": "NEXT", "name": "Destino"})
    transfer = change(
        client,
        "transfers",
        {
            "warehouse_id": wh,
            "destination_id": dest["id"],
            "approval_required": True,
            "note": "Traslado sujeto a revisión",
            "lines": [{"item_id": item, "quantity_milli": 1000}],
        },
    )
    route = f"transfers/{transfer['id']}"
    change(client, route + "/dispatch", {"version": 1, "note": "Prematuro"}, status=409)
    change(client, route + "/status/submit", {"version": 1, "note": "Revisar traslado"})
    change(
        client, route + "/status/approve", {"version": 2, "note": "Autorización propia"}, status=409
    )
    assert login(client, "admin.bella-studio").status_code == 200
    change(client, route + "/status/approve", {"version": 2, "note": "Autorización independiente"})
    change(client, route + "/dispatch", {"version": 3, "note": "Salida autorizada"})
    assert balance(client, branch, wh)["quantity_milli"] == 4000
    moves = get(client, f"/tenant/inventory/kardex?branch_id={branch}&kind=TRANSFER_OUT").json()
    origin = get(client, "/tenant/inventory/kardex/" + moves[0]["id"] + "/origin").json()["origin"]
    assert origin["document"]["id"] == transfer["id"]
    assert origin["movements"][0]["quantity_milli"] == -1000


def test_count_tolerance_requires_evidence_and_independent_review(client):
    branch, wh, item, _, _ = start(client)
    url = "counts/policy?branch_id=" + branch
    change(
        client, url, {"quantity_tolerance_milli": 500, "value_tolerance_minor": 50}, method="PUT"
    )
    assigned = get(client, "/tenant/inventory/counts/assignees?branch_id=" + branch).json()
    assert "Propietario Bella Studio" in {row["name"] for row in assigned}
    row = change(
        client,
        "counts",
        {
            "warehouse_id": wh,
            "note": "Falta de una unidad",
            "lines": [{"item_id": item, "counted_milli": 4000}],
        },
    )
    path = f"counts/{row['id']}"
    change(client, path + "/submit", {"version": 1, "note": "Revisar diferencia"})
    assert login(client, "admin.bella-studio").status_code == 200
    change(
        client, path + "/confirm", {"version": 2, "note": "Validación sin evidencia"}, status=409
    )
    assert balance(client, branch, wh)["quantity_milli"] == 5000
