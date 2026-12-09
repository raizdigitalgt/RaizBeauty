from collections import Counter
from datetime import timedelta
from uuid import uuid4

from fastapi import HTTPException, Request
from sqlalchemy import select

from app.database.base import utcnow
from app.dependencies.access import DB
from app.modules.appointments.service import fingerprint
from app.modules.commercial.service import enforce_operation
from app.modules.inventory import ledger as stock
from app.modules.inventory import models as m
from app.modules.inventory import schemas as s
from app.modules.inventory.router import Key, router, run
from app.modules.operations import models as o
from app.modules.operations.service import authorize, get_branch
from app.modules.pos import models as p
from app.modules.pos.service import estimated_cost
from app.shared.api import required


def existing(db, ctx, kind, source):
    return db.scalar(ctx.query(m.Fulfillment).filter_by(kind=kind, source_id=source))


def make_fulfillment(db, ctx, request, kind, source, branch, snapshot):
    row = m.Fulfillment(
        tenant_id=ctx.id,
        branch_id=branch,
        kind=kind,
        source_id=source,
        actor_id=ctx.identity.user.id,
        snapshot=snapshot,
    )
    db.add(row)
    stock.event(db, ctx, request, row, kind.lower())
    return row


def planned_recipe(db, ctx, service, variant, addons, multiplier):
    rows = {}
    for line in sorted(
        service.data.get("materials", []), key=lambda row: bool(row.get("variant_code"))
    ):
        if line.get("variant_code") in {None, variant}:
            rows[line["material_id"]] = line
    components = [(line, multiplier, "service") for line in rows.values()]
    for choice in addons:
        addon = stock.scoped(db, ctx, o.Addon, choice["id"])
        components.extend(
            (line, choice["quantity"] * multiplier, addon.id)
            for line in addon.data.get("materials", [])
            if line.get("variant_code") in {None, variant}
        )
    recipe = []
    for line, quantity, origin in components:
        entry = db.scalar(ctx.query(m.Item).filter_by(material_id=line["material_id"]))
        planned = (line["quantity_milli"] * quantity * (10000 + line["waste_bps"]) + 5000) // 10000
        estimated = db.get(o.Material, line["material_id"])
        recipe.append(
            {
                "material_id": line["material_id"],
                "item_id": entry.id if entry else None,
                "source": origin,
                "unit_id": entry.unit_id if entry else None,
                "quantity_milli": planned,
                "waste_bps": line["waste_bps"],
                "estimated_minor": (
                    (estimated.data["cost_minor"] * planned + 500) // 1000
                    if estimated and estimated.tenant_id == ctx.id
                    else None
                ),
            }
        )
    return recipe


def consume(db, ctx, row, wh, actual=None, note=None):
    snapshot = dict(row.snapshot)
    actual = actual or {}
    if set(actual).difference(range(len(snapshot["recipe"]))):
        stock.conflict("El consumo real contiene un componente que no pertenece a la receta.")
    stock.opening(db, ctx, row.branch_id)
    if wh.kind == "QUARANTINE":
        stock.conflict("Selecciona un almacén operativo para el consumo.")
    moves = []
    for index, line in enumerate(snapshot["recipe"]):
        quantity = actual.get(index, line["quantity_milli"])
        if not quantity:
            continue
        entry = (
            stock.item(db, ctx, line["item_id"], wh.branch_id)
            if line["item_id"]
            else required(db.scalar(ctx.query(m.Item).filter_by(material_id=line["material_id"])))
        )
        if line["unit_id"] and entry.unit_id != line["unit_id"]:
            stock.conflict("La unidad del material cambió desde la realización.")
        stock.item(db, ctx, entry.id, wh.branch_id)
        moves.extend(
            stock.dispatch(
                db,
                ctx,
                wh,
                entry,
                quantity,
                kind="CONSUMPTION",
                origin=row.id,
                key=index,
                note=note or "Consumo de servicio realizado",
            )
        )
    row.snapshot = {
        **snapshot,
        "status": "RECORDED",
        "warehouse_id": wh.id,
        "actual_minor": -sum(move.value_minor for move in moves),
        "actual_milli": [
            actual.get(index, line["quantity_milli"])
            for index, line in enumerate(snapshot["recipe"])
        ],
    }


def register_service(
    db,
    ctx,
    request,
    branch,
    kind,
    source,
    service,
    snapshot,
    quantity,
    performed_at,
    specialist_id,
    wh=None,
):
    recipe = planned_recipe(
        db, ctx, service, snapshot.get("variant_code"), snapshot.get("addons", []), quantity
    )
    if not recipe:
        return None
    row = make_fulfillment(
        db,
        ctx,
        request,
        kind,
        source,
        branch,
        {
            "status": "PENDING",
            "performed_at": performed_at.isoformat(),
            "specialist_id": specialist_id,
            "service_id": service.id,
            "recipe": recipe,
            "recipe_fingerprint": fingerprint(recipe),
            "estimated_minor": snapshot.get(
                "cost_minor", estimated_cost(db, service, snapshot.get("variant_code"))
            )
            * quantity,
        },
    )
    if wh:
        try:
            with db.begin_nested():
                consume(db, ctx, row, wh)
        except HTTPException as error:
            if error.status_code not in {404, 409}:
                raise
            row.snapshot = {**row.snapshot, "reason": error.detail}
    return row


def appointment_completed(db, ctx, request, appointment, step):
    row = db.scalar(ctx.query(m.Opening).filter_by(branch_id=appointment.branch_id))
    if not row or not row.confirmed_at or step.actual_end < row.confirmed_at:
        return
    try:
        enforce_operation(db, ctx.id, "tenant.inventory.view")
    except HTTPException as error:
        if error.status_code == 403:
            return
        raise
    service = stock.scoped(db, ctx, o.Service, step.service_id)
    wh = db.scalar(
        ctx.query(m.Warehouse)
        .filter_by(
            branch_id=appointment.branch_id,
            kind="SERVICE",
            active=True,
        )
        .order_by(m.Warehouse.created_at, m.Warehouse.id)
        .limit(1)
    )
    register_service(
        db,
        ctx,
        request,
        appointment.branch_id,
        "APPOINTMENT_SERVICE",
        step.id,
        service,
        step.snapshot,
        1,
        step.actual_end,
        step.performed_by,
        wh,
    )


def sale_line(db, ctx, sale_id, identifier):
    sale = stock.scoped(db, ctx, p.Sale, sale_id, branch=True)
    line = required(db.scalar(select(p.Line).filter_by(id=identifier, sale_id=sale.id)))
    return sale, line


@router.get("/sales/{sale_id}/status")
def sale_stock_status(sale_id: str, db: DB, ctx=authorize("inventory.fulfill")):
    sale = stock.scoped(db, ctx, p.Sale, sale_id, branch=True)
    opening = db.scalar(ctx.query(m.Opening).filter_by(branch_id=sale.branch_id))
    if not opening or not opening.confirmed_at or sale.created_at < opening.confirmed_at:
        return {"active": False, "lines": {}, "warehouses": []}
    operations = {}
    for line in db.scalars(select(p.Line).filter_by(sale_id=sale.id)):
        fulfillment = existing(
            db,
            ctx,
            "DELIVERY"
            if line.product_id
            else "APPOINTMENT_SERVICE"
            if line.step_id
            else "POS_SERVICE",
            line.step_id or line.id,
        )
        reserved = reservation(db, ctx, line)
        operations[line.id] = {
            "tracked": bool(
                line.service_id
                or db.scalar(ctx.query(m.Item).filter_by(product_id=line.product_id))
            ),
            "status": fulfillment.snapshot.get("status", "RECORDED") if fulfillment else None,
            "actual_minor": fulfillment.snapshot.get("actual_minor") if fulfillment else None,
            "estimated_minor": line.snapshot.get("cost_minor", 0) * line.quantity,
            "reserved": bool(
                reserved and reserved.status == "ACTIVE" and reserved.expires_at > utcnow()
            ),
        }
    return {
        "active": True,
        "lines": operations,
        "warehouses": [
            {"id": wh.id, "name": wh.name, "kind": wh.kind}
            for wh in db.scalars(
                ctx.query(m.Warehouse).filter_by(branch_id=sale.branch_id, active=True)
            )
        ],
    }


def sale_allowed(db, ctx, sale, *, historical_check=True):
    opening = stock.opening(db, ctx, sale.branch_id)
    if sale.currency != opening.currency or (
        historical_check and sale.created_at < opening.confirmed_at
    ):
        stock.conflict("La cuenta es anterior a la apertura o tiene otra moneda.")
    if sale.status in {"VOIDED", "ON_HOLD", "REFUNDED", "PARTIALLY_REFUNDED"}:
        stock.conflict("El estado de la cuenta no admite una nueva entrega o realización.")


def reservation(db, ctx, line):
    return db.scalar(ctx.query(m.Reservation).filter_by(sale_line_id=line.id))


@router.post("/sales/{sale_id}/lines/{identifier}/reserve")
def reserve(
    sale_id: str,
    identifier: str,
    body: s.ReservationInput,
    key: Key,
    db: DB,
    request: Request,
    ctx=authorize("inventory.fulfill"),
):
    sale, line = sale_line(db, ctx, sale_id, identifier)

    def execute():
        sale_allowed(db, ctx, sale)
        if not line.product_id or existing(db, ctx, "DELIVERY", line.id):
            stock.conflict("La línea no admite una reserva.")
        wh = stock.warehouse(db, ctx, body.warehouse_id, sale.branch_id)
        entry = required(db.scalar(ctx.query(m.Item).filter_by(product_id=line.product_id)))
        stock.item(db, ctx, entry.id, sale.branch_id)
        row = reservation(db, ctx, line)
        if row and row.status == "ACTIVE" and row.expires_at > utcnow():
            stock.conflict("La línea ya tiene una reserva vigente.")
        today = stock.local_day(get_branch(db, ctx, sale.branch_id))
        eligible = sum(quantity for _, quantity in stock.usable_lots(db, ctx, wh, entry.id, today))
        quantity = line.quantity * 1000
        if quantity > eligible - stock.reserved_amount(db, wh, entry.id):
            stock.conflict("El almacén no dispone de unidades suficientes para la reserva.")
        if not row:
            row = m.Reservation(tenant_id=ctx.id, branch_id=sale.branch_id, sale_line_id=line.id)
            db.add(row)
        row.warehouse_id, row.item_id, row.quantity_milli = wh.id, entry.id, quantity
        row.actor_id, row.status = ctx.identity.user.id, "ACTIVE"
        row.expires_at = utcnow() + timedelta(minutes=body.minutes)
        stock.event(db, ctx, request, row, "reservation.active", reason=body.note)
        return stock.details(row)

    return run(db, ctx, "sale.reserve", key, body, execute, line.id)


@router.post("/sales/{sale_id}/lines/{identifier}/release")
def release_reservation(
    sale_id: str,
    identifier: str,
    body: s.Note,
    key: Key,
    db: DB,
    request: Request,
    ctx=authorize("inventory.fulfill"),
):
    _, line = sale_line(db, ctx, sale_id, identifier)

    def execute():
        row = required(reservation(db, ctx, line))
        if row.status != "ACTIVE":
            stock.conflict("La reserva no está activa.")
        row.status = "RELEASED"
        stock.event(db, ctx, request, row, "reservation.released", reason=body.note)
        return stock.details(row)

    return run(db, ctx, "sale.release", key, body, execute, line.id)


@router.post("/sales/{sale_id}/lines/{identifier}/deliver")
def deliver(
    sale_id: str,
    identifier: str,
    body: s.DeliveryInput,
    key: Key,
    db: DB,
    request: Request,
    ctx=authorize("inventory.fulfill"),
):
    sale, line = sale_line(db, ctx, sale_id, identifier)

    def execute():
        sale_allowed(db, ctx, sale)
        if not line.product_id or existing(db, ctx, "DELIVERY", line.id):
            stock.conflict("La línea no es un producto pendiente de entrega.")
        wh = stock.warehouse(db, ctx, body.warehouse_id, sale.branch_id)
        if wh.kind == "QUARANTINE":
            stock.conflict("No se permite entregar desde cuarentena.")
        entry = required(db.scalar(ctx.query(m.Item).filter_by(product_id=line.product_id)))
        stock.item(db, ctx, entry.id, sale.branch_id)
        reserved = reservation(db, ctx, line)
        if reserved and reserved.status == "ACTIVE" and reserved.expires_at > utcnow():
            if reserved.warehouse_id != wh.id:
                stock.conflict("Entrega desde el almacén reservado o libera primero la reserva.")
            reserved.status = "CONSUMED"
            stock.event(db, ctx, request, reserved, "reservation.consumed")
        row = make_fulfillment(
            db,
            ctx,
            request,
            "DELIVERY",
            line.id,
            sale.branch_id,
            {"sale_id": sale.id, "note": body.note},
        )
        moves = stock.dispatch(
            db,
            ctx,
            wh,
            entry,
            line.quantity * 1000,
            kind="DELIVERY",
            origin=row.id,
            key=0,
            note=body.note,
        )
        row.snapshot = {
            **row.snapshot,
            "actual_minor": -sum(move.value_minor for move in moves),
            "quantity_milli": line.quantity * 1000,
            "item_id": entry.id,
            "estimated_minor": line.snapshot.get("cost_minor", 0) * line.quantity,
        }
        return stock.details(row)

    return run(db, ctx, "sale.deliver", key, body, execute, line.id)


@router.post("/sales/{sale_id}/lines/{identifier}/perform")
def perform(
    sale_id: str,
    identifier: str,
    body: s.DeliveryInput,
    key: Key,
    db: DB,
    request: Request,
    ctx=authorize("inventory.fulfill"),
):
    sale, line = sale_line(db, ctx, sale_id, identifier)

    def execute():
        sale_allowed(db, ctx, sale)
        if not line.service_id or line.step_id or existing(db, ctx, "POS_SERVICE", line.id):
            stock.conflict("La línea no corresponde a un servicio directo pendiente.")
        wh = stock.warehouse(db, ctx, body.warehouse_id, sale.branch_id)
        service = stock.scoped(db, ctx, o.Service, line.service_id)
        row = register_service(
            db,
            ctx,
            request,
            sale.branch_id,
            "POS_SERVICE",
            line.id,
            service,
            line.snapshot,
            line.quantity,
            utcnow(),
            line.specialist_id,
            wh,
        )
        if not row:
            row = make_fulfillment(
                db,
                ctx,
                request,
                "POS_SERVICE",
                line.id,
                sale.branch_id,
                {"status": "RECORDED", "actual_minor": 0, "estimated_minor": 0},
            )
        return stock.details(row)

    return run(db, ctx, "sale.perform", key, body, execute, line.id)


@router.get("/fulfillments")
def fulfillments(branch_id: str, db: DB, ctx=authorize("inventory.fulfill")):
    branch = get_branch(db, ctx, branch_id)
    return [
        stock.details(row)
        for row in db.scalars(
            ctx.query(m.Fulfillment)
            .filter_by(
                branch_id=branch.id,
            )
            .order_by(m.Fulfillment.created_at.desc())
            .limit(200)
        )
    ]


@router.post("/consumptions/{identifier}/record")
def record_consumption(
    identifier: str,
    body: s.ConsumptionInput,
    key: Key,
    db: DB,
    request: Request,
    ctx=authorize("inventory.fulfill"),
):
    row = stock.scoped(db, ctx, m.Fulfillment, identifier, branch=True)

    def execute():
        if (
            row.kind not in {"APPOINTMENT_SERVICE", "POS_SERVICE"}
            or row.snapshot["status"] != "PENDING"
        ):
            stock.conflict("El consumo ya está registrado o no está pendiente.")
        wh = stock.warehouse(db, ctx, body.warehouse_id, row.branch_id)
        if body.actual_milli:
            from app.modules.operations.service import require

            require(db, ctx, "inventory.adjust")
        consume(db, ctx, row, wh, body.actual_milli, body.note)
        stock.event(db, ctx, request, row, "consumption.record", reason=body.note)
        return stock.details(row)

    return run(db, ctx, "consumption.record", key, body, execute, row.id)


@router.post("/sales/{sale_id}/lines/{identifier}/returns")
def physical_return(
    sale_id: str,
    identifier: str,
    body: s.ReturnInput,
    key: Key,
    db: DB,
    request: Request,
    ctx=authorize("inventory.fulfill"),
):
    sale, line = sale_line(db, ctx, sale_id, identifier)

    def execute():
        delivery = required(existing(db, ctx, "DELIVERY", line.id))
        stock.opening(db, ctx, sale.branch_id)
        refund = (
            required(db.scalar(select(p.Refund).filter_by(sale_id=sale.id, id=body.reference)))
            if body.reference
            else None
        )
        eligible = (
            next(
                (
                    value["quantity"] * 1000
                    for value in refund.snapshot["lines"]
                    if value["id"] == line.id
                ),
                0,
            )
            if refund
            else line.quantity * 1000
        )
        previous = [
            r
            for r in db.scalars(
                ctx.query(m.Fulfillment).filter_by(
                    kind="PHYSICAL_RETURN",
                    branch_id=sale.branch_id,
                )
            )
            if r.snapshot["line_id"] == line.id
        ]
        if (
            body.quantity_milli % 1000
            or body.quantity_milli > eligible
            or (refund and any(row.snapshot["refund_id"] == refund.id for row in previous))
        ):
            stock.conflict("La devolución requiere una línea reembolsada con unidades pendientes.")
        wh = stock.warehouse(db, ctx, body.warehouse_id, sale.branch_id)
        if (body.condition == "SELLABLE" and wh.kind == "QUARANTINE") or (
            body.condition == "DAMAGED" and wh.kind != "QUARANTINE"
        ):
            stock.conflict("La condición física no corresponde al almacén seleccionado.")
        row = make_fulfillment(
            db,
            ctx,
            request,
            "PHYSICAL_RETURN",
            refund.id + ":" + line.id if refund else str(uuid4()),
            sale.branch_id,
            {
                "line_id": line.id,
                "refund_id": refund.id if refund else None,
                "quantity_milli": body.quantity_milli,
                "condition": body.condition,
                "note": body.note,
            },
        )
        moves = list(
            db.scalars(
                ctx.query(m.StockMove)
                .filter_by(kind="DELIVERY", origin_id=delivery.id)
                .order_by(m.StockMove.created_at, m.StockMove.id)
            )
        )
        used = Counter()
        for earlier in previous:
            used.update(earlier.snapshot.get("allocations", {}))
        portions = []
        remaining = body.quantity_milli
        for move in moves:
            portion = min(-move.quantity_milli - used[move.id], remaining)
            if portion:
                portions.append((move, portion))
                remaining -= portion
        if remaining:
            stock.conflict("La devolución supera la entrega física original.")
        row.snapshot = {**row.snapshot, "allocations": {move.id: qty for move, qty in portions}}
        if body.condition == "DISCARDED":
            return stock.details(row)
        entry = stock.item(db, ctx, delivery.snapshot["item_id"], sale.branch_id)
        today = stock.local_day(get_branch(db, ctx, sale.branch_id))
        total_cost = 0
        for move, quantity in portions:
            lot = stock.scoped(db, ctx, m.Lot, move.lot_id) if move.lot_id else None
            if (
                lot
                and body.condition == "SELLABLE"
                and (lot.blocked or (lot.expires_on and lot.expires_on < today))
            ):
                stock.conflict("El lote devuelto requiere cuarentena.")
            cost = -move.value_minor * (used[move.id] + quantity) // -move.quantity_milli - (
                -move.value_minor * used[move.id] // -move.quantity_milli
            )
            total_cost += cost
            stock.record(
                db,
                ctx,
                wh,
                entry,
                lot,
                quantity,
                cost,
                kind="RETURN",
                origin=row.id,
                line=move.id,
                note=body.note,
            )
        row.snapshot = {**row.snapshot, "actual_minor": total_cost}
        return stock.details(row)

    return run(db, ctx, "sale.return", key, body, execute, line.id)


def frozen_lines(db, sale):
    sale_lines = select(p.Line.id).where(p.Line.sale_id == sale.id)
    return db.scalar(
        select(m.Fulfillment.id)
        .where(
            m.Fulfillment.tenant_id == sale.tenant_id,
            m.Fulfillment.branch_id == sale.branch_id,
            m.Fulfillment.kind.in_(("DELIVERY", "POS_SERVICE")),
            m.Fulfillment.source_id.in_(sale_lines),
        )
        .limit(1)
    ) or db.scalar(
        select(m.Reservation.id)
        .filter_by(tenant_id=sale.tenant_id, status="ACTIVE")
        .where(
            m.Reservation.sale_line_id.in_(sale_lines),
            m.Reservation.expires_at > utcnow(),
        )
        .limit(1)
    )
