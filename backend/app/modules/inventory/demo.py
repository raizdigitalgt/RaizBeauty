from datetime import timedelta
from types import SimpleNamespace

from fastapi import HTTPException
from sqlalchemy import select

from app.database.base import utcnow
from app.dependencies.access import TenantContext
from app.modules.commercial.service import enforce_operation, subscription
from app.modules.inventory import ledger as stock
from app.modules.inventory import models as m
from app.modules.inventory import schemas as s
from app.modules.inventory import workflows as flow
from app.modules.operations import models as o
from app.modules.pos.models import Product, Sale
from app.modules.pos.reconciliation import reconcile_finance
from app.modules.tenants.models import Branch, Tenant, TenantMembership
from app.modules.users.models import User

DEMO_ITEMS = (
    "Champú neutro",
    "Acondicionador",
    "Mascarilla capilar",
    "Protector térmico",
    "Sérum capilar",
    "Tinte castaño",
    "Tinte negro",
    "Tinte rubio",
    "Oxidante",
    "Polvo decolorante",
    "Crema de peinar",
    "Aceite para cutícula",
    "Esmalte natural",
    "Esmalte rosa",
    "Base de uñas",
    "Top coat",
    "Removedor",
    "Algodón",
    "Guantes",
    "Papel aluminio",
    "Toallas desechables",
    "Cera depilatoria",
    "Loción hidratante",
    "Gel limpiador",
    "Protector solar",
)


def seed_demo_inventory(db):
    tenant = db.scalar(select(Tenant).filter_by(slug="bella-studio", is_demo=True, status="ACTIVE"))
    if not tenant or not subscription(db, tenant.id):
        return False
    try:
        for action in ("view", "purchases", "suppliers", "pay"):
            enforce_operation(db, tenant.id, "tenant.inventory." + action)
    except HTTPException as error:
        if error.status_code == 403:
            return False
        raise
    branches = list(
        db.scalars(
            select(Branch)
            .filter_by(tenant_id=tenant.id, active=True)
            .order_by(Branch.is_primary.desc(), Branch.id)
        )
    )
    if len(branches) < 2:
        return False
    if db.scalar(select(m.Opening.id).filter_by(tenant_id=tenant.id).limit(1)):
        return False
    incident_ids = {
        issue.get("sale_id", issue["id"]) for issue in reconcile_finance(db, tenant.id)["issues"]
    }
    if any(
        identifier in incident_ids
        for identifier in db.scalars(select(Sale.id).filter_by(tenant_id=tenant.id))
    ):
        return False
    actors = {
        user.username.split(".")[0]: user
        for user in db.scalars(
            select(User)
            .join(TenantMembership, TenantMembership.user_id == User.id)
            .where(
                TenantMembership.tenant_id == tenant.id,
                User.username.in_(("propietario.bella-studio", "admin.bella-studio")),
            )
        )
    }
    if set(actors) != {"propietario", "admin"}:
        return False
    owner, reviewer = actors["propietario"], actors["admin"]
    ctx = TenantContext(
        SimpleNamespace(user=owner),
        tenant,
        SimpleNamespace(all_branches=True),
        set(),
        {"OWNER"},
        branches,
    )
    unit = m.CatalogEntry(tenant_id=tenant.id, kind="UNIT", code="DEMO-UNI", name="Unidad")
    box = m.CatalogEntry(tenant_id=tenant.id, kind="UNIT", code="DEMO-CAJA", name="Caja de 12")
    category = m.CatalogEntry(
        tenant_id=tenant.id, kind="CATEGORY", code="DEMO-CUIDADO", name="Cuidado profesional"
    )
    brand = m.CatalogEntry(tenant_id=tenant.id, kind="BRAND", code="DEMO-MARCA", name="Raíz Demo")
    supplier = m.Supplier(
        tenant_id=tenant.id,
        code="DEMO-PROV",
        name="Suministros de demostración",
        data={"terms_days": 30, "contact": "Contacto ficticio"},
    )
    db.add_all((unit, box, category, brand, supplier))
    db.flush()
    items = []
    linked_material = db.scalar(select(o.Material).filter_by(tenant_id=tenant.id).limit(1))
    for number, name in enumerate(DEMO_ITEMS, 1):
        code = f"DEMO-INV-{number:02d}"
        product = m_product(db, tenant, code, name)
        default = m.Item(
            tenant_id=tenant.id,
            product_id=product.id,
            unit_id=unit.id,
            category_id=category.id,
            brand_id=brand.id,
            lot_required=number == 2,
            material_id=linked_material.id if number == 1 and linked_material else None,
            minimum_milli=2000,
            conversions={box.id: {"numerator": 12, "denominator": 1}},
        )
        items.append(default)
    db.add_all(items)
    db.flush()
    warehouses = []
    for branch in branches:
        wh = m.Warehouse(
            tenant_id=tenant.id,
            branch_id=branch.id,
            code="DEMO-ALM",
            kind="SERVICE",
            name="Almacén de demostración",
        )
        opening = m.Opening(
            tenant_id=tenant.id,
            branch_id=branch.id,
            currency=tenant.currency,
            actor_id=owner.id,
            effective_on=stock.local_day(branch),
            note="Conteo ficticio de apertura de la demostración",
            lines=[],
        )
        db.add_all((wh, opening))
        db.flush()
        lines = [
            s.OpeningLine(
                warehouse_id=wh.id,
                item_id=item.id,
                quantity_milli=6000,
                value_minor=600 * index,
                lot_code="DEMO-A" if item.lot_required else None,
                expires_on=(
                    opening.effective_on + timedelta(days=20) if item.lot_required else None
                ),
            )
            for index, item in enumerate(items, 1)
        ]
        opening.lines = [line.model_dump(mode="json") for line in lines]
        for index, line in enumerate(lines):
            stock.receive(
                db, ctx, wh, line, kind="OPENING", origin=opening.id, key=index, note=opening.note
            )
        opening.confirmed_at, opening.confirmed_by = utcnow(), reviewer.id
        stock.event(db, ctx, None, opening, "opening.confirm", demo=True)
        warehouses.append(wh)

    wh, target = warehouses[:2]
    product_item = items[0]
    today = stock.local_day(branches[0])
    for number, second_quantity in enumerate((2000, 1000), 1):
        purchase_line = s.ValuedLine(item_id=product_item.id, quantity_milli=3000, value_minor=1500)
        row = flow.document(
            db,
            ctx,
            None,
            wh,
            "PURCHASE",
            {
                "warehouse_id": wh.id,
                "note": "Compra de demostración",
                "currency": tenant.currency,
                "lines": [purchase_line.model_dump(mode="json")],
                "received": {},
            },
            supplier_id=supplier.id,
        )
        purchase = db.get(m.Document, row["id"])
        flow.change(db, ctx, None, purchase, "submit", "PENDING", purchase.data)
        ctx.identity.user = reviewer
        flow.change(db, ctx, None, purchase, "approve", "APPROVED", purchase.data)
        for receipt_number, quantity in enumerate((1000, second_quantity), 1):
            flow.receive_purchase(
                db,
                ctx,
                None,
                purchase,
                s.ReceiptInput(
                    version=purchase.version,
                    note="Recepción ficticia",
                    invoice=f"DEMO-{number}-{receipt_number}",
                    due_on=today + timedelta(days=30),
                    freight_minor=25,
                    lines=[
                        s.ValuedLine(
                            item_id=product_item.id,
                            quantity_milli=quantity,
                            value_minor=quantity // 2,
                        )
                    ],
                ),
            )
        ctx.identity.user = owner

    transfer = flow.document(
        db,
        ctx,
        None,
        wh,
        "TRANSFER",
        {
            "warehouse_id": wh.id,
            "destination_id": target.id,
            "note": "Traslado ficticio",
            "lines": [
                s.QuantityLine(item_id=product_item.id, quantity_milli=1000).model_dump(mode="json")
            ],
        },
        destination_branch_id=target.branch_id,
    )
    row = db.get(m.Document, transfer["id"])
    flow.send_transfer(db, ctx, None, row, s.Confirmation(version=row.version, note="Despachado"))
    flow.receive_transfer(
        db,
        ctx,
        None,
        row,
        s.TransferReceipt(
            version=row.version,
            note="Recibido",
            lines=[s.QuantityLine(item_id=product_item.id, quantity_milli=1000)],
        ),
    )
    count = flow.document(
        db,
        ctx,
        None,
        target,
        "COUNT",
        {
            "warehouse_id": target.id,
            "note": "Conteo ficticio",
            "lines": flow.count_lines(
                db, ctx, target, [s.CountLine(item_id=product_item.id, counted_milli=6900)]
            ),
        },
    )
    row = db.get(m.Document, count["id"])
    flow.change(db, ctx, None, row, "submit", "PENDING", row.data)
    ctx.identity.user = reviewer
    flow.confirm_count(
        db, ctx, None, row, s.Confirmation(version=row.version, note="Ajuste ficticio")
    )
    return True


def m_product(db, tenant, code, name):
    row = Product(
        tenant_id=tenant.id,
        code=code,
        sku=code,
        name=name,
        data={
            "barcode": "",
            "category": "Cuidado profesional",
            "description": "",
            "unit": "unidad",
            "state": "ACTIVE",
            "sellable": True,
            "price_minor": 2000,
            "cost_minor": 100,
            "branches": [],
        },
    )
    db.add(row)
    db.flush()
    return row
