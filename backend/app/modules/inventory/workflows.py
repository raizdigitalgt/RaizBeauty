from sqlalchemy import func, select

from app.modules.inventory import ledger as stock
from app.modules.inventory import models as m
from app.modules.inventory import schemas as s
from app.modules.pos.service import attach_financial_proof, proportional


def document(db, ctx, request, wh, kind, data, **links):
    row = m.Document(
        tenant_id=ctx.id,
        branch_id=wh.branch_id,
        kind=kind,
        status="DRAFT",
        actor_id=ctx.identity.user.id,
        data=data,
        **links,
    )
    db.add(row)
    stock.event(db, ctx, request, row, kind.lower() + ".create")
    return stock.details(row)


def change(db, ctx, request, row, action, status, data, *, snapshot=None):
    row.version += 1
    row.status, row.data = status, data
    entry = m.DocumentEvent(
        document_id=row.id,
        tenant_id=ctx.id,
        branch_id=row.branch_id,
        version=row.version,
        actor_id=ctx.identity.user.id,
        action=action,
        data=snapshot or {},
    )
    db.add(entry)
    stock.event(db, ctx, request, row, row.kind.lower() + "." + action, version=row.version)
    return entry


def check(row, body, statuses):
    if row.version != body.version or row.status not in statuses:
        stock.conflict("El documento cambió o su estado no admite la operación.")


def separate_reviewer(ctx, row):
    if row.actor_id == ctx.identity.user.id:
        stock.conflict("La revisión requiere un usuario distinto de quien creó el documento.")


def normalize_lines(db, ctx, wh, lines, *, include_lot=False):
    normalized = []
    seen = set()
    for line in lines:
        entry = stock.item(db, ctx, line.item_id, wh.branch_id)
        values = line.model_dump(mode="json")
        values.update(
            quantity_milli=stock.normalized_quantity(entry, line.quantity_milli, line.unit_id),
            unit_id=None,
        )
        key = (line.item_id, line.lot_code if include_lot else None)
        if key in seen:
            stock.conflict("El documento contiene una línea duplicada.")
        seen.add(key)
        normalized.append(values)
    return normalized


def receive_purchase(db, ctx, request, row, body):
    check(row, body, {"APPROVED", "PARTIAL"})
    stock.opening(db, ctx, row.branch_id)
    data = dict(row.data)
    wh = stock.warehouse(db, ctx, data["warehouse_id"], row.branch_id)
    if data["currency"] != ctx.tenant.currency:
        stock.conflict("La moneda de la compra difiere de la apertura.")
    received = dict(data["received"])
    ordered = {line["item_id"]: line["quantity_milli"] for line in data["lines"]}
    lines = normalize_lines(db, ctx, wh, body.lines, include_lot=True)
    for line in lines:
        item_id = line["item_id"]
        received[item_id] = received.get(item_id, 0) + line["quantity_milli"]
        if received[item_id] > ordered.get(item_id, 0):
            stock.conflict("La recepción supera las cantidades aprobadas.")
    existing = db.scalar(
        ctx.query(m.Payable).filter_by(supplier_id=row.supplier_id, invoice=body.invoice)
    )
    if existing:
        stock.conflict("Ya se registró esta factura del proveedor.")
    amounts = [line["value_minor"] for line in lines]
    additions = proportional(
        body.freight_minor
        + body.other_cost_minor
        + body.insurance_minor
        + body.nonrecoverable_tax_minor,
        amounts,
    )
    total = sum(amounts) + sum(additions)
    if total <= 0:
        stock.conflict("La factura requiere un importe positivo.")
    data["received"] = received
    status = "RECEIVED" if received == ordered else "PARTIAL"
    event = change(
        db,
        ctx,
        request,
        row,
        "receive",
        status,
        data,
        snapshot={
            **body.model_dump(mode="json", exclude={"attachment"}),
            "has_attachment": bool(body.attachment),
            "allocated_minor": additions,
            "total_minor": total,
        },
    )
    attach_financial_proof(db, ctx, "INV_RECEIPT", event.id, body.attachment)
    for index, (line, charge) in enumerate(zip(lines, additions, strict=True)):
        line["value_minor"] += charge
        stock.receive(
            db,
            ctx,
            wh,
            s.ValuedLine.model_validate(line),
            kind="PURCHASE",
            origin=event.id,
            key=index,
            note=body.note,
        )
    payable = m.Payable(
        tenant_id=ctx.id,
        branch_id=row.branch_id,
        supplier_id=row.supplier_id,
        document_id=row.id,
        receipt_id=event.id,
        invoice=body.invoice,
        currency=data["currency"],
        total_minor=total,
        due_on=body.due_on,
    )
    db.add(payable)
    db.flush()
    return {
        "order": stock.details(row),
        "receipt": stock.details(event),
        "payable": stock.details(payable),
    }


def paid_minor(db, payable):
    return db.scalar(
        select(func.coalesce(func.sum(m.SupplierPayment.amount_minor), 0)).filter_by(
            tenant_id=payable.tenant_id,
            payable_id=payable.id,
        )
    )


def payable_view(db, row, today):
    from app.modules.inventory.vendor_returns import credit_minor

    paid = paid_minor(db, row)
    credit = credit_minor(db, row)
    balance = row.total_minor - paid - credit
    overdue = max((today - row.due_on).days, 0)
    if not overdue:
        bucket = "CURRENT"
    elif overdue <= 30:
        bucket = "1-30"
    elif overdue <= 60:
        bucket = "31-60"
    elif overdue <= 90:
        bucket = "61-90"
    else:
        bucket = "90+"
    return {
        **stock.details(row),
        "paid_minor": paid,
        "credit_minor": credit,
        "balance_minor": balance,
        "aging": bucket,
        "status": "PAID"
        if balance == 0
        else "OVERDUE"
        if overdue
        else "PARTIAL"
        if paid or credit
        else "PENDING",
    }


def send_transfer(db, ctx, request, row, body):
    check(row, body, {"APPROVED"} if row.data.get("approval_required") else {"DRAFT", "APPROVED"})
    data = dict(row.data)
    wh = stock.warehouse(db, ctx, data["warehouse_id"], row.branch_id)
    target = stock.warehouse(db, ctx, data["destination_id"], row.destination_branch_id)
    stock.opening(db, ctx, wh.branch_id)
    stock.opening(db, ctx, target.branch_id)
    if wh.kind == "QUARANTINE" or target.kind == "QUARANTINE":
        stock.conflict("Usa un ajuste autorizado para el inventario en cuarentena.")
    transit = []
    for index, line in enumerate(data["lines"]):
        entry = stock.item(db, ctx, line["item_id"], wh.branch_id)
        stock.item(db, ctx, entry.id, target.branch_id)
        for move in stock.dispatch(
            db,
            ctx,
            wh,
            entry,
            line["quantity_milli"],
            kind="TRANSFER_OUT",
            origin=row.id,
            key=index,
            note=body.note,
            lot_code=line["lot_code"],
        ):
            lot = stock.scoped(db, ctx, m.Lot, move.lot_id) if move.lot_id else None
            transit.append(
                {
                    "item_id": entry.id,
                    "lot_code": lot.code if lot else None,
                    "expires_on": lot.expires_on.isoformat() if lot and lot.expires_on else None,
                    "quantity_milli": -move.quantity_milli,
                    "value_minor": -move.value_minor,
                    "source_movement_id": move.id,
                }
            )
    data["transit"] = transit
    change(db, ctx, request, row, "dispatch", "IN_TRANSIT", data, snapshot={"note": body.note})
    return stock.details(row)


def receive_transfer(db, ctx, request, row, body):
    check(row, body, {"IN_TRANSIT", "PARTIAL"})
    data = dict(row.data)
    wh = stock.warehouse(db, ctx, data["destination_id"], row.destination_branch_id)
    stock.opening(db, ctx, wh.branch_id)
    transit = [dict(line) for line in data["transit"]]
    requested = normalize_lines(db, ctx, wh, body.lines, include_lot=True)
    received = []
    for line in requested:
        remaining = line["quantity_milli"]
        for chunk in transit:
            if chunk["item_id"] != line["item_id"] or chunk["lot_code"] != line["lot_code"]:
                continue
            quantity = min(remaining, chunk["quantity_milli"])
            if not quantity:
                continue
            value = chunk["value_minor"] * quantity // chunk["quantity_milli"]
            received.append({**chunk, "quantity_milli": quantity, "value_minor": value})
            chunk["quantity_milli"] -= quantity
            chunk["value_minor"] -= value
            remaining -= quantity
        if remaining:
            stock.conflict("La cantidad o lote supera las unidades en tránsito.")
    data["transit"] = [chunk for chunk in transit if chunk["quantity_milli"]]
    event = change(
        db,
        ctx,
        request,
        row,
        "receive",
        "PARTIAL" if data["transit"] else "RECEIVED",
        data,
        snapshot={"note": body.note, "lines": received},
    )
    for index, chunk in enumerate(received):
        info = {key: value for key, value in chunk.items() if key != "source_movement_id"}
        stock.receive(
            db,
            ctx,
            wh,
            s.ValuedLine.model_validate(info),
            kind="TRANSFER_IN",
            origin=event.id,
            key=index,
            note=body.note,
        )
    return stock.details(row)


def count_lines(db, ctx, wh, lines):
    seen = set()
    result = []
    for line in lines:
        entry = stock.item(db, ctx, line.item_id, wh.branch_id)
        if entry.lot_required and not line.lot_code:
            stock.conflict("El conteo requiere identificar el lote.")
        key = (entry.id, line.lot_code)
        if key in seen:
            stock.conflict("El conteo repite un producto y lote.")
        seen.add(key)
        current = counted_stock(db, ctx, wh, entry, line.lot_code)
        result.append({**line.model_dump(mode="json"), "expected_milli": current})
    return result


def counted_stock(db, ctx, wh, entry, lot_code):
    for lot_id, quantity in stock.lots_on_hand(db, wh, entry.id):
        lot = stock.scoped(db, ctx, m.Lot, lot_id) if lot_id else None
        if lot_code == (lot.code if lot else None):
            return quantity
    return 0


def count_actor(ctx, row):
    return row.data.get("assignee_id") or row.actor_id


def may_read_count(ctx, row):
    return (
        row.kind != "COUNT"
        or row.data.get("mode") != "BLIND"
        or ctx.identity.user.id in {row.actor_id, count_actor(ctx, row)}
        or (row.status in {"PENDING", "CONFIRMED"} and "tenant.inventory.adjust" in ctx.permissions)
    )


def count_view(ctx, row):
    if row.kind != "COUNT" or row.data.get("mode") != "BLIND":
        return stock.details(row)
    if (
        row.status in {"PENDING", "CONFIRMED"}
        and "tenant.inventory.adjust" in ctx.permissions
        and ctx.identity.user.id not in {row.actor_id, count_actor(ctx, row)}
    ):
        return stock.details(row)
    return {
        **stock.details(row),
        "data": {
            **row.data,
            "lines": [
                {
                    key: line.get(key)
                    for key in (
                        "item_id",
                        "lot_code",
                        "expires_on",
                        "counted_milli",
                        "captured_at",
                    )
                }
                for line in row.data["lines"]
            ],
        },
    }


def confirm_count(db, ctx, request, row, body):
    from app.modules.operations.router import policy

    check(row, body, {"PENDING"})
    separate_reviewer(ctx, row)
    if count_actor(ctx, row) == ctx.identity.user.id:
        stock.conflict("El responsable del conteo requiere un supervisor independiente.")
    stock.opening(db, ctx, row.branch_id)
    wh = stock.warehouse(db, ctx, row.data["warehouse_id"], row.branch_id)
    config = policy(db, ctx.id, "branch:inventory:count:" + row.branch_id)
    settings = s.CountPolicy.model_validate(config.data) if config else s.CountPolicy()
    for index, line in enumerate(row.data["lines"]):
        entry = stock.item(db, ctx, line["item_id"], row.branch_id)
        current = counted_stock(db, ctx, wh, entry, line["lot_code"])
        if not line.get("captured_at") and line["expected_milli"] != current:
            stock.conflict("Las existencias cambiaron durante el conteo. Registra un nuevo conteo.")
        delta = line["counted_milli"] - line["expected_milli"]
        if current + delta < 0:
            stock.conflict("El ajuste excede las existencias actuales. Realiza un reconteo.")
        value = getattr(body, "confirmed_values", {}).get(index, line["new_value_minor"])
        estimated_value = value if delta > 0 else 0
        if delta < 0:
            quantity, cost = stock.totals(db, wh, entry.id)
            if quantity:
                estimated_value = (2 * -delta * cost + quantity) // (2 * quantity)
        if not row.data.get("has_attachment") and (
            settings.quantity_tolerance_milli is not None
            and abs(delta) > settings.quantity_tolerance_milli
            or settings.value_tolerance_minor is not None
            and estimated_value > settings.value_tolerance_minor
        ):
            stock.conflict(
                "La diferencia supera la tolerancia y requiere evidencia adjunta al conteo."
            )
        if delta > 0 and row.data.get("mode") == "BLIND" and index not in body.confirmed_values:
            stock.conflict("El supervisor debe documentar el valor del sobrante.")
        if delta > 0:
            stock.receive(
                db,
                ctx,
                wh,
                s.ValuedLine(
                    item_id=entry.id,
                    quantity_milli=delta,
                    value_minor=value,
                    lot_code=line["lot_code"],
                    expires_on=line["expires_on"],
                ),
                kind="COUNT_IN",
                origin=row.id,
                key=index,
                note=body.note,
            )
        elif delta < 0:
            stock.dispatch(
                db,
                ctx,
                wh,
                entry,
                -delta,
                kind="COUNT_OUT",
                origin=row.id,
                key=index,
                note=body.note,
                lot_code=line["lot_code"],
                exact_lot=True,
                allow_blocked=True,
            )
    change(
        db,
        ctx,
        request,
        row,
        "confirm",
        "CONFIRMED",
        row.data,
        snapshot={
            "note": body.note,
            "approved_version": body.version,
            "confirmed_values": getattr(body, "confirmed_values", {}),
        },
    )
    return count_view(ctx, row)
