from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from uuid import uuid4

from conftest import API, login
from sqlalchemy.orm import Session
from test_appointments import independent
from test_pos import write
from test_tenants import get, post

from app.database.connection import engine
from app.modules.inventory.diagnostics import reconcile_inventory
from app.modules.inventory.ledger import local_day
from app.modules.tenants.models import Branch


def change(client, path, body, *, method="POST", key=None, status=200):
    response = client.request(
        method,
        API + "/tenant/inventory/" + path,
        json=body,
        headers={"Idempotency-Key": key or str(uuid4())},
    )
    assert response.status_code == status, response.text
    return response.json()


def start(client, *, lot_required=False, quantity=5000, value=500):
    assert login(client).status_code == 200
    branch = get(client, "/auth/me").json()["branch_id"]
    with Session(engine()) as db:
        today = local_day(db.get(Branch, branch))
    wh = change(client, "warehouses", {"branch_id": branch, "code": "STORE", "name": "Principal"})
    unit = change(client, "catalog/entries", {"kind": "UNIT", "name": "Unidades", "code": "UNI"})
    product = post(
        client,
        "/tenant/pos/products",
        {
            "name": "Producto stock",
            "sku": "STOCK",
            "code": "STOCK",
            "price_minor": 1000,
        },
    ).json()
    item = change(
        client,
        "catalog/items",
        {
            "product_id": product["id"],
            "unit_id": unit["id"],
            "lot_required": lot_required,
        },
    )
    lines = (
        [
            {
                "warehouse_id": wh["id"],
                "item_id": item["id"],
                "quantity_milli": quantity,
                "value_minor": value,
            }
        ]
        if quantity
        else []
    )
    if lot_required:
        lines[0].update(lot_code="EXP", expires_on=(today - timedelta(days=1)).isoformat())
    path = "openings/" + branch
    draft = change(
        client,
        path,
        {"effective_on": str(today), "lines": lines, "note": "Conteo inicial"},
        method="PUT",
    )
    assert not draft["confirmed_at"]
    assert get(client, "/tenant/inventory/stock?branch_id=" + branch).json() == []
    confirmed = change(
        client,
        path + "/confirm",
        {"version": 1, "note": "Verificado"},
        key="confirm-inventory-opening",
    )
    assert confirmed == change(
        client,
        path + "/confirm",
        {"version": 1, "note": "Verificado"},
        key="confirm-inventory-opening",
    )
    change(client, path + "/confirm", {"version": 1, "note": "Verificado"}, status=409)
    return branch, wh["id"], item["id"], product["id"], today


def balance(client, branch, warehouse):
    return next(
        row
        for row in get(client, "/tenant/inventory/stock?branch_id=" + branch).json()
        if row["warehouse_id"] == warehouse
    )


def order(client, wh, item):
    provider = change(client, "suppliers", {"code": "PROV", "name": "Proveedor ficticio"})
    purchase = change(
        client,
        "purchases",
        {
            "supplier_id": provider["id"],
            "warehouse_id": wh,
            "lines": [{"item_id": item, "quantity_milli": 4000, "value_minor": 900}],
            "note": "Compra de prueba",
        },
    )
    path = "purchases/" + purchase["id"]
    body = {"version": 1, "note": "Enviar a revisión"}
    change(client, path + "/status/submit", body)
    body["version"] = 2
    change(client, path + "/status/approve", body, status=409)
    assert login(client, "admin.bella-studio").status_code == 200
    change(client, path + "/status/approve", body)
    return path


def test_opening_purchases_receipts_landed_cost_and_payable(client):
    branch, wh, item, _, today = start(client)
    path = order(client, wh, item)
    receipt = {
        "version": 3,
        "note": "Dos unidades recibidas",
        "invoice": "F-1",
        "due_on": str(today),
        "freight_minor": 101,
        "lines": [{"item_id": item, "quantity_milli": 2000, "value_minor": 400}],
    }
    first = change(client, path + "/receipts", receipt, key="receive-first-purchase")
    assert first["order"]["status"] == "PARTIAL"
    assert change(client, path + "/receipts", receipt, key="receive-first-purchase") == first
    change(client, path + "/receipts", receipt, status=409)
    second = change(client, path + "/receipts", {**receipt, "version": 4, "invoice": "F-2"})
    assert second["order"]["status"] == "RECEIVED"
    stock = balance(client, branch, wh)
    assert (stock["quantity_milli"], stock["value_minor"]) == (9000, 1502)
    url = "payables/" + first["payable"]["id"] + "/payments"
    data = {"reference": "T-1", "amount_minor": 201, "method": "TRANSFER"}
    assert change(client, url, data)["balance_minor"] == 300
    change(client, url, {**data, "reference": "T-2", "amount_minor": 301}, status=409)
    assert (
        change(client, url, {**data, "reference": "T-2", "amount_minor": 300})["status"] == "PAID"
    )
    assert balance(client, branch, wh) == stock
    with Session(engine()) as db:
        assert reconcile_inventory(db)["issues"] == []


def test_transfer_cost_conservation_and_count_requires_review(client):
    branch, origin, item, _, _ = start(client, quantity=5000, value=501)
    target = change(
        client, "warehouses", {"branch_id": branch, "code": "OTHER", "name": "Segundo"}
    )["id"]
    lines = [{"item_id": item, "quantity_milli": 3000}]
    row = change(
        client,
        "transfers",
        {
            "warehouse_id": origin,
            "destination_id": target,
            "note": "Mover a tienda",
            "lines": lines,
        },
    )
    path = "transfers/" + row["id"]
    change(client, path + "/dispatch", {"version": 1, "note": "En tránsito"})
    assert balance(client, branch, origin)["value_minor"] == 200
    lines[0]["quantity_milli"] = 1000
    assert (
        change(client, path + "/receipts", {"version": 2, "note": "Parcial", "lines": lines})[
            "status"
        ]
        == "PARTIAL"
    )
    lines[0]["quantity_milli"] = 2000
    assert (
        change(client, path + "/receipts", {"version": 3, "note": "Final", "lines": lines})[
            "status"
        ]
        == "RECEIVED"
    )
    assert balance(client, branch, target)["value_minor"] == 301
    count = change(
        client,
        "counts",
        {
            "warehouse_id": target,
            "note": "Revisar faltante",
            "lines": [{"item_id": item, "counted_milli": 2000}],
        },
    )
    count_path = "counts/" + count["id"]
    change(client, count_path + "/submit", {"version": 1, "note": "Enviar conteo"})
    change(client, count_path + "/confirm", {"version": 2, "note": "Aprobar conteo"}, status=409)
    assert login(client, "admin.bella-studio").status_code == 200
    change(client, count_path + "/confirm", {"version": 2, "note": "Aprobar conteo"})
    assert balance(client, branch, target)["quantity_milli"] == 2000
    with Session(engine()) as db:
        assert reconcile_inventory(db)["issues"] == []


def product_sale(client, branch, product, **values):
    response = write(
        client, "sales", {"branch_id": branch, "lines": [{"product_id": product}], **values}
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_expired_delivery_and_concurrent_oversell(client):
    branch, wh, item, product, today = start(client, lot_required=True, quantity=1000, value=100)
    sale = product_sale(client, branch, product)
    path = f"sales/{sale['id']}/lines/{sale['lines'][0]['id']}/deliver"
    body = {"warehouse_id": wh, "note": "Entrega verificada"}
    change(client, path, body, status=409)
    assert balance(client, branch, wh)["available_milli"] == 0
    purchase = order(client, wh, item)
    change(
        client,
        purchase + "/receipts",
        {
            "version": 3,
            "note": "Recepción vigente",
            "invoice": "F-1",
            "due_on": str(today),
            "lines": [
                {
                    "item_id": item,
                    "quantity_milli": 1000,
                    "value_minor": 121,
                    "lot_code": "VIG",
                    "expires_on": str(today + timedelta(days=3)),
                }
            ],
        },
    )
    other = product_sale(client, branch, product)
    paths = [path, f"sales/{other['id']}/lines/{other['lines'][0]['id']}/deliver"]

    def deliver(which):
        return independent(
            client,
            lambda session: session.post(
                f"{API}/tenant/inventory/{which}",
                json=body,
                headers={"Idempotency-Key": str(uuid4())},
            ),
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(deliver, paths))
    assert sorted(response.status_code for response in results) == [200, 409]
    assert balance(client, branch, wh)["available_milli"] == 0
    assert balance(client, branch, wh)["quantity_milli"] == 1000


def test_scope_and_permissions(client):
    branch, wh, item, _, _ = start(client)
    assert login(client, "propietario.glamour-nails").status_code == 200
    assert get(client, "/tenant/inventory/stock?branch_id=" + branch).status_code in {403, 404}
    change(
        client,
        "transfers",
        {
            "warehouse_id": wh,
            "destination_id": wh,
            "lines": [{"item_id": item, "quantity_milli": 1}],
            "note": "Solicitud ajena",
        },
        status=404,
    )
    assert login(client, "recepcion.bella-studio").status_code == 200
    assert get(client, "/tenant/inventory/stock?branch_id=" + branch).status_code == 403


def test_reservation_credit_installment_and_separate_physical_return(client):
    from test_operations import save

    branch, wh, _, product, today = start(client, quantity=3000, value=333)
    customer = save(
        client, "customers", {"name": "Cliente crédito", "code": "CREDIT6", "branch_id": branch}
    )
    assert (
        client.put(API + "/tenant/pos/settings", json={"credit_enabled": True}).status_code == 200
    )
    sale = product_sale(client, branch, product, customer_id=customer["id"])
    path = f"sales/{sale['id']}/lines/{sale['lines'][0]['id']}"
    body = {"warehouse_id": wh, "note": "Verificación física"}
    change(client, path + "/reserve", body)
    current = balance(client, branch, wh)
    assert (current["quantity_milli"], current["available_milli"], current["reserved_milli"]) == (
        3000,
        2000,
        1000,
    )
    delivered = change(client, path + "/deliver", body, key="single-delivery-test")
    assert delivered["snapshot"]["actual_minor"] == 111
    assert delivered == change(client, path + "/deliver", body, key="single-delivery-test")
    change(client, path + "/deliver", body, status=409)
    due = str(today + timedelta(days=30))
    payment = write(
        client,
        f"sales/{sale['id']}/checkout",
        {
            "version": 1,
            "payments": [],
            "credit_due": due,
        },
    )
    assert payment.status_code == 200, payment.text
    payment = write(
        client,
        f"sales/{sale['id']}/payments",
        {
            "version": 2,
            "payments": [{"method": "CARD", "amount_minor": 1000}],
        },
    )
    assert payment.status_code == 200, payment.text
    assert balance(client, branch, wh)["quantity_milli"] == 2000
    refund = write(
        client,
        f"sales/{sale['id']}/refund",
        {
            "version": 3,
            "method": "CARD",
            "reason": "Solicitud del cliente",
            "lines": [{"line_id": sale["lines"][0]["id"], "quantity": 1}],
        },
    )
    assert refund.status_code == 200, refund.text
    assert balance(client, branch, wh)["quantity_milli"] == 2000
    detail = get(client, f"/tenant/sales/{sale['id']}").json()
    returned = {
        **body,
        "condition": "SELLABLE",
        "quantity_milli": 1000,
        "reference": detail["refunds"][0]["id"],
    }
    response = change(client, path + "/returns", returned)
    assert response["snapshot"]["actual_minor"] == 111
    change(client, path + "/returns", returned, status=409)
    assert balance(client, branch, wh)["value_minor"] == 333


def test_appointment_recipes_variant_addon_and_retry(client):
    from test_appointments import payload, send, setup
    from test_operations import change as replace
    from test_operations import save

    branch, wh, _, product, today = start(client)
    _, service, staff = setup(client, 1)
    entry = save(
        client, "materials", {"name": "Polvo", "code": "POLVO", "unit": "Unidad", "cost_minor": 75}
    )
    # Catalog links are fixed once a physical ledger exists. Use a new item for the recipe.
    configured = get(client, "/tenant/inventory/catalog").json()["items"][0]
    change(
        client,
        "catalog/items",
        {"product_id": product, "material_id": entry["id"], "unit_id": configured["unit_id"]},
        status=409,
    )
    recipe_product = save(
        client,
        "pos/products",
        {
            "name": "Insumo",
            "code": "INSUMO",
            "sku": "INSUMO",
            "price_minor": 100,
        },
    )
    material = change(
        client,
        "catalog/items",
        {
            "product_id": recipe_product["id"],
            "material_id": entry["id"],
            "unit_id": configured["unit_id"],
        },
    )
    purchased = order(client, wh, material["id"])
    change(
        client,
        purchased + "/receipts",
        {
            "version": 3,
            "note": "Compra de insumo",
            "invoice": "MAT-1",
            "due_on": str(today),
            "lines": [{"item_id": material["id"], "quantity_milli": 3000, "value_minor": 240}],
        },
    )
    addon = save(
        client,
        "service-addons",
        {
            "name": "Terminado",
            "duration": 0,
            "max_quantity": 2,
            "materials": [{"material_id": entry["id"], "quantity_milli": 200}],
        },
    )
    replace(
        client,
        f"services/{service}/variants",
        [{"code": "PLUS", "name": "Plus", "price_minor": 100, "duration": 30}],
    )
    replace(client, f"services/{service}/addons", [addon["id"]])
    replace(
        client,
        f"services/{service}/materials",
        [
            {"material_id": entry["id"], "quantity_milli": 400},
            {
                "material_id": entry["id"],
                "quantity_milli": 1000,
                "variant_code": "PLUS",
                "waste_bps": 1000,
            },
        ],
    )
    spec = payload(branch, service, staff[0])
    spec["services"][0].update(variant_code="PLUS", addons=[{"id": addon["id"], "quantity": 2}])
    response = send(client, spec)
    assert response.status_code == 201, response.text
    base = "/tenant/appointments/" + response.json()["id"]
    assert post(client, base + "/check-in", {"version": 1}).status_code == 200
    step = get(client, base).json()["services"][0]["id"]
    assert (
        post(client, base + "/steps/" + step, {"version": 2, "status": "IN_PROGRESS"}).status_code
        == 200
    )
    assert (
        post(client, base + "/steps/" + step, {"version": 3, "status": "COMPLETED"}).status_code
        == 200
    )
    rows = get(client, "/tenant/inventory/fulfillments?branch_id=" + branch).json()
    row = next(row for row in rows if row["source_id"] == step)
    assert row["snapshot"]["status"] == "PENDING"
    assert [line["quantity_milli"] for line in row["snapshot"]["recipe"]] == [1100, 400]
    path = "consumptions/" + row["id"] + "/record"
    data = {"warehouse_id": wh, "note": "Revisado por encargado", "actual_milli": {0: 900}}
    result = change(client, path, data, key="actual-service-material")
    assert result["snapshot"]["actual_milli"] == [900, 400]
    assert result["snapshot"]["actual_minor"] == 104
    assert result == change(client, path, data, key="actual-service-material")
    change(client, path, data, status=409)


def test_demo_idempotent_and_entitlements(client):
    from sqlalchemy import func, select

    from app.modules.commercial.demo import seed_demo_commercial
    from app.modules.inventory.demo import seed_demo_inventory
    from app.modules.inventory.models import Item, Opening, StockMove

    with Session(engine().execution_options(write=True)) as db, db.begin():
        seed_demo_commercial(db)
        assert seed_demo_inventory(db)
        assert not seed_demo_inventory(db)
        assert db.scalar(select(func.count()).select_from(Item)) == 25
        assert db.scalar(select(func.count()).select_from(Opening)) == 2
        assert db.scalar(select(func.count()).select_from(StockMove)) == 57
        assert not reconcile_inventory(db)["issues"]
    assert login(client, "propietario.glamour-nails").status_code == 200
    assert get(client, "/tenant/inventory/catalog").status_code == 403
    assert (
        get(
            client, "/tenant/pos/catalog?branch_id=" + get(client, "/auth/me").json()["branch_id"]
        ).status_code
        == 200
    )


def test_supplier_return_credit_cash_and_report(client):
    from test_pos import opened

    branch, wh, item, _, today = start(client)
    path = order(client, wh, item)
    receipt = change(
        client,
        path + "/receipts",
        {
            "version": 3,
            "note": "Recepción de insumo",
            "invoice": "F-1",
            "due_on": str(today),
            "insurance_minor": 30,
            "nonrecoverable_tax_minor": 20,
            "lines": [{"item_id": item, "quantity_milli": 2000, "value_minor": 350}],
        },
    )
    info = get(client, f"/tenant/inventory/documents/{receipt['order']['id']}/history").json()
    motion = info["movements"][0]
    returned = change(
        client,
        path + "/returns",
        {
            "version": 4,
            "receipt_id": receipt["receipt"]["id"],
            "movement_id": motion["id"],
            "quantity_milli": 1000,
            "note": "Mercancía defectuosa",
        },
    )
    assert balance(client, branch, wh)["quantity_milli"] == 6000
    payable = receipt["payable"]["id"]
    credit = {
        "version": 5,
        "return_id": returned["return"]["id"],
        "reference": "NC-1",
        "amount_minor": 100,
        "note": "Referencia interna de crédito",
    }
    assert change(client, path + "/supplier-credits", credit)["balance_minor"] == 300
    change(client, path + "/supplier-credits", {**credit, "version": 6}, status=409)
    _, cash = opened(client, branch, "P6")
    result = change(
        client,
        "payables/" + payable + "/payments",
        {
            "method": "CASH",
            "amount_minor": 300,
            "reference": "PROV-01",
            "cash_session_id": cash,
        },
    )
    assert result["status"] == "PAID"
    assert get(client, f"/tenant/cash-sessions/{cash}").json()["expected_minor"] == 4700
    summary = get(client, "/tenant/inventory/reports/summary?branch_id=" + branch).json()
    assert summary["valuation_minor"] == balance(client, branch, wh)["value_minor"]
    assert summary["payables_aging_minor"]["CURRENT"] == 0
    export = client.post(API + "/tenant/inventory/reports/kardex.csv", params={"branch_id": branch})
    assert export.status_code == 200 and "SUPPLIER_RETURN" in export.text
    with Session(engine()) as db:
        assert reconcile_inventory(db)["issues"] == []


def test_conversion_permissions_and_resolved_transfer(client):
    branch, origin, item, _, _ = start(client)
    source = get(client, "/tenant/inventory/catalog").json()["items"][0]
    unit = change(client, "catalog/entries", {"kind": "UNIT", "name": "Caja de dos", "code": "BOX"})
    product = post(
        client,
        "/tenant/pos/products",
        {
            "name": "Color",
            "sku": "COLOR",
            "code": "COLOR",
            "price_minor": 300,
        },
    ).json()
    material = change(
        client,
        "catalog/items",
        {
            "product_id": product["id"],
            "unit_id": source["unit_id"],
            "conversions": {unit["id"]: {"numerator": 2, "denominator": 1}},
        },
    )
    path = order(client, origin, material["id"])
    change(
        client,
        path + "/receipts",
        {
            "version": 3,
            "note": "Recepción por caja",
            "invoice": "F-1",
            "due_on": "2027-01-01",
            "lines": [
                {
                    "item_id": material["id"],
                    "quantity_milli": 1000,
                    "unit_id": unit["id"],
                    "value_minor": 133,
                }
            ],
        },
    )
    target = change(
        client, "warehouses", {"branch_id": branch, "code": "OTHER", "name": "Segundo"}
    )["id"]
    cage = change(
        client,
        "warehouses",
        {"branch_id": branch, "code": "CAGE", "name": "Cuarentena", "kind": "QUARANTINE"},
    )["id"]
    row = change(
        client,
        "transfers",
        {
            "warehouse_id": origin,
            "destination_id": target,
            "note": "Despacho por caja",
            "lines": [{"item_id": material["id"], "quantity_milli": 2000}],
        },
    )
    path = "transfers/" + row["id"]
    change(client, path + "/dispatch", {"version": 1, "note": "Salida al destino"})
    resolution = {
        "version": 2,
        "note": "Empaque dañado durante traslado",
        "disposition": "QUARANTINE",
        "warehouse_id": cage,
    }
    change(client, path + "/resolve", resolution, status=409)
    assert login(client).status_code == 200
    assert change(client, path + "/resolve", resolution)["status"] == "RESOLVED"
    position = balance(client, branch, cage)
    assert (position["quantity_milli"], position["available_milli"], position["value_minor"]) == (
        2000,
        0,
        133,
    )
    with Session(engine()) as db:
        assert not reconcile_inventory(db)["issues"]


def test_inventory_worker_expired_lots_and_reservations(client):
    from sqlalchemy import func, select
    from test_operations import save

    from app.database.base import utcnow
    from app.modules.automation.models import JobExecution, ScheduledJob
    from app.modules.automation.worker import dedup
    from app.modules.inventory.automation import inventory_tick
    from app.modules.inventory.models import Reservation
    from app.modules.notifications.models import Notification

    branch, wh, _, _, _ = start(client, lot_required=True)
    config_path = f"settings/{branch}/alerts"
    change(client, config_path, {"recipients": ["invalid-user"]}, method="PUT", status=409)
    assert (
        change(
            client, config_path, {"expiry_notice_days": 15, "minimum_notice_days": 3}, method="PUT"
        )["minimum_notice_days"]
        == 3
    )
    assert get(client, "/tenant/inventory/" + config_path).json()["expiry_notice_days"] == 15
    unit = get(client, "/tenant/inventory/catalog").json()["items"][0]["unit_id"]
    product = save(
        client,
        "pos/products",
        {
            "name": "Crema",
            "code": "CREAM",
            "sku": "CREAM",
            "price_minor": 100,
        },
    )
    item = change(
        client,
        "catalog/items",
        {"product_id": product["id"], "unit_id": unit, "minimum_milli": 4000},
    )
    path = order(client, wh, item["id"])
    change(
        client,
        path + "/receipts",
        {
            "version": 3,
            "note": "Recepción normal",
            "invoice": "F-99",
            "due_on": "2027-01-01",
            "lines": [{"item_id": item["id"], "quantity_milli": 2000, "value_minor": 500}],
        },
    )
    row = product_sale(client, branch, product["id"])
    path = f"sales/{row['id']}/lines/{row['lines'][0]['id']}"
    change(
        client, path + "/reserve", {"warehouse_id": wh, "minutes": 1, "note": "Apartado temporal"}
    )
    suggestions = get(client, "/tenant/inventory/reports/replenishment?branch_id=" + branch).json()
    recommendation = next(row for row in suggestions if row["item_id"] == item["id"])
    assert recommendation["available_milli"] == 1000
    assert recommendation["pending_milli"] == 2000
    assert recommendation["reorder_milli"] == 4000
    assert recommendation["suggested_milli"] == 1000
    with Session(engine().execution_options(write=True)) as db, db.begin():
        now = utcnow() + timedelta(minutes=2)
        job = ScheduledJob(key="test_inventory_alerts", due_at=now, enabled=True)
        db.add(job)
        db.flush()
        inventory_tick(db, job, now, dedup)
        inventory_tick(db, job, now, dedup)
        assert db.scalar(select(Reservation.status)) == "EXPIRED"
        assert (
            db.scalar(
                select(func.count()).select_from(JobExecution).where(JobExecution.job_id == job.id)
            )
            == 2
        )
        assert set(
            db.scalars(select(Notification.title).where(Notification.kind == "INVENTORY"))
        ) == {
            "Lote vencido",
            "Existencias por debajo del mínimo",
        }
    assert (
        sum(
            row["reserved_milli"]
            for row in get(client, "/tenant/inventory/stock?branch_id=" + branch).json()
        )
        == 0
    )


def test_supplier_catalog_and_kardex_filters(client):
    branch, wh, item, _, today = start(client)
    row = change(client, "suppliers", {"name": "Proveedor", "code": "PROV"})
    identifier = row["id"]
    path = "suppliers/" + identifier + "/catalog"
    base = get(client, "/tenant/inventory/catalog").json()["items"][0]["unit_id"]
    offer = {
        "item_id": item,
        "unit_id": base,
        "code": "PROD",
        "quoted_minor": 120,
        "quoted_on": str(today),
    }
    change(client, path, {"items": [offer, offer]}, method="PUT", status=409)
    change(client, path, {"items": [{**offer, "quoted_on": None}]}, method="PUT", status=409)
    change(client, path, {"items": [offer]}, method="PUT")
    vendor = change(client, "suppliers", {"name": "Proveedor actualizado", "code": "PROV"})
    assert vendor["data"]["catalog"][0]["quoted_on"] == str(today)
    endpoint = API + "/tenant/inventory/kardex"
    filters = {"branch_id": branch, "warehouse_id": wh, "item_id": item, "kind": "OPENING"}
    assert (
        len(client.get(endpoint, params={**filters, "start": str(today), "end": str(today)}).json())
        == 1
    )
    assert (
        client.get(endpoint, params={**filters, "start": str(today + timedelta(days=1))}).json()
        == []
    )
    assert (
        client.get(
            endpoint, params={**filters, "start": str(today), "end": str(today - timedelta(days=1))}
        ).status_code
        == 409
    )


def test_inventory_private_receipt_attachment(client):
    from base64 import b64encode

    from app.shared.documents import pdf

    branch, wh, item, _, today = start(client)
    path = order(client, wh, item)
    content = pdf(["Comprobante ficticio"], "receipt").body
    receipt = change(
        client,
        path + "/receipts",
        {
            "version": 3,
            "note": "Recepción documentada",
            "invoice": "PRIVA-1",
            "due_on": str(today),
            "lines": [{"item_id": item, "quantity_milli": 1000, "value_minor": 100}],
            "attachment": {"name": "receipt.pdf", "content": b64encode(content).decode()},
        },
    )
    event = receipt["receipt"]
    assert event["data"]["has_attachment"] and "attachment" not in event["data"]
    endpoint = "/tenant/inventory/attachments/receipt/" + event["id"]
    assert get(client, endpoint).content == content
    assert login(client, "propietario.glamour-nails").status_code == 200
    assert get(client, endpoint).status_code == 404
    assert get(client, "/tenant/inventory/stock?branch_id=" + branch).status_code == 404


def concurrent_inventory_writes(client, requests):
    def attempt(data):
        path, body = data
        return independent(client, lambda other: write(other, "inventory/" + path, body))

    with ThreadPoolExecutor(max_workers=2) as pool:
        return list(pool.map(attempt, requests))


def test_parallel_purchase_receipt_and_payable_payments(client):
    branch, wh, item, _, today = start(client)
    path = order(client, wh, item) + "/receipts"
    data = {
        "version": 3,
        "note": "Recepción en paralelo",
        "invoice": "F-1",
        "due_on": str(today),
        "lines": [{"item_id": item, "quantity_milli": 2000, "value_minor": 400}],
    }
    responses = concurrent_inventory_writes(client, [(path, data), (path, data)])
    assert sorted(row.status_code for row in responses) == [200, 409]
    assert (
        balance(client, branch, wh)["quantity_milli"],
        balance(client, branch, wh)["value_minor"],
    ) == (7000, 900)
    payable = next(row.json()["payable"] for row in responses if row.status_code == 200)
    endpoint = f"payables/{payable['id']}/payments"
    payments = [
        (endpoint, {"amount_minor": 300, "method": "TRANSFER", "reference": reference})
        for reference in ("PAY-1", "PAY-2")
    ]
    responses = concurrent_inventory_writes(client, payments)
    assert sorted(row.status_code for row in responses) == [200, 409]
    statement = get(client, "/tenant/inventory/payables?branch_id=" + branch).json()
    assert len(statement) == 1 and statement[0]["balance_minor"] == 100
    assert balance(client, branch, wh)["value_minor"] == 900


def test_parallel_reservation_dispatch_and_physical_returns(client):
    branch, wh, item, product, _ = start(client, quantity=1000, value=111)
    house = change(client, "warehouses", {"branch_id": branch, "code": "DEST", "name": "Destino"})
    transfer = change(
        client,
        "transfers",
        {
            "warehouse_id": wh,
            "destination_id": house["id"],
            "note": "Última unidad",
            "lines": [{"item_id": item, "quantity_milli": 1000}],
        },
    )
    sale = product_sale(client, branch, product)
    path = f"sales/{sale['id']}/lines/{sale['lines'][0]['id']}"
    note = {"warehouse_id": wh, "note": "Entrega verificada"}
    requests = [
        (path + "/reserve", note),
        (
            f"transfers/{transfer['id']}/dispatch",
            {"version": 1, "note": "Despacho confirmado"},
        ),
    ]
    answers = concurrent_inventory_writes(client, requests)
    assert sorted(row.status_code for row in answers) == [200, 409]
    position = balance(client, branch, wh)
    assert position["available_milli"] == 0
    if answers[0].status_code == 200:
        assert position["quantity_milli"] == position["reserved_milli"] == 1000
    else:
        assert position["quantity_milli"] == position["reserved_milli"] == 0
        transfer_path = f"transfers/{transfer['id']}"
        change(
            client,
            transfer_path + "/receipts",
            {
                "version": 2,
                "note": "Recibido en destino",
                "lines": [{"item_id": item, "quantity_milli": 1000}],
            },
        )
        note["warehouse_id"] = house["id"]
    change(client, path + "/deliver", note)
    doc = {**note, "condition": "SELLABLE", "quantity_milli": 1000}
    answers = concurrent_inventory_writes(
        client, [(path + "/returns", doc), (path + "/returns", doc)]
    )
    assert sorted(row.status_code for row in answers) == [200, 409]
    position = balance(client, branch, note["warehouse_id"])
    assert (position["quantity_milli"], position["value_minor"]) == (1000, 111)


def test_direct_pos_service_realization_without_billing(client):
    from test_operations import sample_service, save

    branch, wh, item, _, today = start(client)
    basic = get(client, "/tenant/inventory/catalog").json()["items"][0]
    material = save(
        client,
        "materials",
        {"name": "Gel directo", "code": "GEL", "unit": "Unidad", "cost_minor": 80},
    )
    product = save(
        client,
        "pos/products",
        {"name": "Gel vinculado", "code": "GELY", "sku": "GELY", "price_minor": 100},
    )
    tracked = change(
        client,
        "catalog/items",
        {"product_id": product["id"], "material_id": material["id"], "unit_id": basic["unit_id"]},
    )
    service = sample_service(
        client, materials=[{"material_id": material["id"], "quantity_milli": 1000}]
    )
    response = write(
        client, "sales", {"branch_id": branch, "lines": [{"service_id": service["id"]}]}
    )
    assert response.status_code == 201, response.text
    sale = response.json()
    data = {"warehouse_id": wh, "note": "Servicio realizado"}
    prefix = f"sales/{sale['id']}"
    line = sale["lines"][0]["id"]
    route = f"{prefix}/lines/{line}/perform"
    pending = change(client, route, data, key="perform-service-no-stock")
    assert pending["snapshot"]["status"] == "PENDING"
    assert "actual_minor" not in pending["snapshot"]
    assert change(client, route, data, key="perform-service-no-stock") == pending
    change(client, route, data, status=409)
    assert balance(client, branch, wh)["item_id"] == item
    path = order(client, wh, tracked["id"])
    change(
        client,
        path + "/receipts",
        {
            "version": 3,
            "note": "Insumo verificado",
            "invoice": "DIR-01",
            "due_on": str(today),
            "lines": [{"item_id": tracked["id"], "quantity_milli": 2000, "value_minor": 170}],
        },
    )
    recorded = change(client, f"consumptions/{pending['id']}/record", data)
    assert recorded["snapshot"]["status"] == "RECORDED"
    assert recorded["snapshot"]["actual_minor"] == 85
    pos = get(client, "/tenant/inventory/" + prefix + "/status").json()
    assert pos["lines"][line]["actual_minor"] == 85
    checkout = write(
        client,
        prefix + "/checkout",
        {"version": 1, "payments": [{"method": "CARD", "amount_minor": sale["total_minor"]}]},
    )
    assert checkout.status_code == 200, checkout.text
    movements = get(client, f"/tenant/inventory/kardex?branch_id={branch}&kind=CONSUMPTION").json()
    assert len(movements) == 1 and movements[0]["value_minor"] == -85
