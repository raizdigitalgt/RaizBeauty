from datetime import date
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import func, select

from app.database.base import utcnow
from app.modules.audit.service import audit
from app.modules.inventory import models as m
from app.modules.operations.service import branch_ids, get_branch
from app.modules.pos.models import Product
from app.modules.pos.service import proportional
from app.shared.api import required


def conflict(message):
    raise HTTPException(409, message)


def scoped(db, ctx, model, identifier, *, branch=False):
    query = ctx.query(model).filter_by(id=identifier)
    if branch:
        query = query.where(model.branch_id.in_(branch_ids(ctx)))
    return required(db.scalar(query))


def details(row):
    return {column.key: getattr(row, column.key) for column in row.__table__.columns}


def event(db, ctx, request, row, action, **data):
    db.flush()
    audit(
        db,
        request,
        "inventory." + action,
        row.__tablename__,
        actor=ctx.identity.user.id,
        tenant=ctx.id,
        branch=getattr(row, "branch_id", None),
        record=row.id,
        details=data,
    )


def local_day(branch):
    return utcnow().astimezone(ZoneInfo(branch.timezone)).date()


def warehouse(db, ctx, identifier, branch_id=None):
    row = scoped(db, ctx, m.Warehouse, identifier, branch=True)
    if not row.active or (branch_id is not None and row.branch_id != branch_id):
        conflict("El almacén no está activo o corresponde a otra sucursal.")
    return row


def opening(db, ctx, branch_id):
    branch = get_branch(db, ctx, branch_id)
    row = db.scalar(ctx.query(m.Opening).filter_by(branch_id=branch.id))
    if not row or not row.confirmed_at or row.effective_on > local_day(branch):
        conflict("La sucursal requiere una apertura de inventario confirmada y vigente.")
    if row.currency != ctx.tenant.currency:
        conflict("La moneda de inventario difiere de la apertura.")
    return row


def item(db, ctx, identifier, branch_id):
    row = scoped(db, ctx, m.Item, identifier)
    product = scoped(db, ctx, Product, row.product_id)
    if product.data.get("branches") and branch_id not in product.data["branches"]:
        conflict("El producto no está habilitado en esta sucursal.")
    return row


def normalized_quantity(item, quantity, unit_id):
    if not unit_id or unit_id == item.unit_id:
        return quantity
    conversion = item.conversions.get(unit_id)
    if not conversion:
        conflict("La unidad no tiene una conversión para este producto.")
    result, remainder = divmod(quantity * conversion["numerator"], conversion["denominator"])
    if remainder or not 0 < result <= 10**12:
        conflict("La conversión no puede representarse en milésimas.")
    return result


def lot_for(db, ctx, item, code, expires, *, create=False):
    if not code:
        if item.lot_required or expires:
            conflict("Indica el lote del producto.")
        return None
    row = db.scalar(ctx.query(m.Lot).filter_by(item_id=item.id, code=code))
    if not row and create:
        row = m.Lot(tenant_id=ctx.id, item_id=item.id, code=code, expires_on=expires)
        db.add(row)
        db.flush()
    if not row or (expires is not None and row.expires_on != expires):
        conflict("El lote y su vencimiento deben coincidir con el registro.")
    return row


def totals(db, wh, item_id):
    return tuple(
        db.execute(
            select(
                func.coalesce(func.sum(m.StockMove.quantity_milli), 0),
                func.coalesce(func.sum(m.StockMove.value_minor), 0),
            ).filter_by(tenant_id=wh.tenant_id, warehouse_id=wh.id, item_id=item_id)
        ).one()
    )


def lots_on_hand(db, wh, item_id):
    return db.execute(
        select(m.StockMove.lot_id, func.sum(m.StockMove.quantity_milli))
        .filter_by(tenant_id=wh.tenant_id, warehouse_id=wh.id, item_id=item_id)
        .group_by(m.StockMove.lot_id)
        .having(func.sum(m.StockMove.quantity_milli) > 0)
    ).all()


def reserved_amount(db, wh, item_id):
    return db.scalar(
        select(func.coalesce(func.sum(m.Reservation.quantity_milli), 0))
        .filter_by(tenant_id=wh.tenant_id, warehouse_id=wh.id, item_id=item_id, status="ACTIVE")
        .where(m.Reservation.expires_at > utcnow())
    )


def usable_lots(db, ctx, wh, item_id, day, *, allow_blocked=False):
    result = []
    if wh.kind == "QUARANTINE" and not allow_blocked:
        return result
    for lot_id, quantity in lots_on_hand(db, wh, item_id):
        lot = scoped(db, ctx, m.Lot, lot_id) if lot_id else None
        if lot and not allow_blocked and (lot.blocked or (lot.expires_on and lot.expires_on < day)):
            continue
        result.append((lot, quantity))
    return result


def record(db, ctx, wh, item, lot, quantity, value, *, kind, origin, line, note):
    balance, inventory_value = totals(db, wh, item.id)
    if balance + quantity < 0 or inventory_value + value < 0:
        conflict("Existencias insuficientes.")
    move = m.StockMove(
        tenant_id=ctx.id,
        branch_id=wh.branch_id,
        warehouse_id=wh.id,
        item_id=item.id,
        lot_id=lot.id if lot else None,
        actor_id=ctx.identity.user.id,
        kind=kind,
        origin_id=origin,
        line_key=str(line),
        currency=ctx.tenant.currency,
        event_key=f"{kind}:{origin}:{line}:{wh.id}:{item.id}:{lot.id if lot else '-'}",
        quantity_milli=quantity,
        value_minor=value,
        balance_milli=balance + quantity,
        balance_minor=inventory_value + value,
        note=note,
    )
    db.add(move)
    db.flush()
    return move


def receive(db, ctx, wh, line, *, kind, origin, key, note):
    entry = item(db, ctx, line.item_id, wh.branch_id)
    quantity = normalized_quantity(entry, line.quantity_milli, line.unit_id)
    lot = lot_for(db, ctx, entry, line.lot_code, line.expires_on, create=True)
    return record(
        db,
        ctx,
        wh,
        entry,
        lot,
        quantity,
        line.value_minor,
        kind=kind,
        origin=origin,
        line=key,
        note=note,
    )


def dispatch(
    db,
    ctx,
    wh,
    entry,
    quantity,
    *,
    kind,
    origin,
    key,
    note,
    lot_code=None,
    allow_blocked=False,
    exact_lot=False,
):
    branch = get_branch(db, ctx, wh.branch_id)
    today = local_day(branch)
    balance, value = totals(db, wh, entry.id)
    candidates = []
    usable = usable_lots(db, ctx, wh, entry.id, today, allow_blocked=allow_blocked)
    reserved = reserved_amount(db, wh, entry.id)
    for lot, stock in usable:
        if (lot_code or exact_lot) and (lot.code if lot else None) != lot_code:
            continue
        candidates.append((lot, stock))
    candidates.sort(
        key=lambda entry: (
            (entry[0].expires_on if entry[0] else None) or date.max,
            entry[0].created_at if entry[0] else utcnow(),
            entry[0].id if entry[0] else "",
        )
    )
    available = min(
        sum(stock for _, stock in candidates), sum(stock for _, stock in usable) - reserved
    )
    if quantity > available:
        conflict(
            f"Existencias insuficientes en {wh.name}. Solicitado: {quantity / 1000:g}. Disponible: {max(0, available) / 1000:g}."
        )
    remaining = quantity
    portions = []
    for lot, stock in candidates:
        portion = min(remaining, stock)
        portions.append((lot, portion))
        remaining -= portion
        if remaining == 0:
            break
    total_value = (2 * quantity * value + balance) // (2 * balance)
    values = proportional(total_value, [portion for _, portion in portions])
    return [
        record(
            db, ctx, wh, entry, lot, -portion, -cost, kind=kind, origin=origin, line=key, note=note
        )
        for (lot, portion), cost in zip(portions, values, strict=True)
    ]
