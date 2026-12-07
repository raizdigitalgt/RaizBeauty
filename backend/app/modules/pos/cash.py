from uuid import UUID, uuid4

from fastapi import Request
from sqlalchemy import select

from app.database.base import utcnow
from app.dependencies.access import DB
from app.modules.operations.service import authorize, get_branch, require
from app.modules.pos import models as m
from app.modules.pos import schemas as s
from app.modules.pos.checkout import receipt
from app.modules.pos.router import Key, execute, router
from app.modules.pos.service import cash_balance, event, fail, find, live_session, movement, scoped
from app.modules.tenants.models import TenantMembership


def denominations(body):
    if body.denominations and (
        any(
            value <= 0 or quantity < 0 or quantity > 1000000
            for value, quantity in body.denominations.items()
        )
        or sum(value * count for value, count in body.denominations.items()) != body.amount_minor
    ):
        fail("Las denominaciones no cuadran con el importe.", 422)
    return {str(value): quantity for value, quantity in body.denominations.items()}


@router.get("/cash-registers")
def registers(db: DB, branch_id: UUID, ctx=authorize("cash_register.view")):
    branch = get_branch(db, ctx, branch_id)
    rows = db.scalars(
        scoped(ctx, m.Register).filter_by(branch_id=branch.id).order_by(m.Register.name)
    )
    return [
        {"id": row.id, "name": row.name, "code": row.code, "active": row.data["active"]}
        for row in rows
        if not row.data["user_ids"]
        or ctx.identity.user.id in row.data["user_ids"]
        or "tenant.cash_register.manage" in ctx.permissions
    ]


@router.post("/cash-registers", status_code=201)
def create_register(
    body: s.Register, db: DB, request: Request, ctx=authorize("cash_register.manage")
):
    branch = get_branch(db, ctx, body.branch_id)
    users = {str(item) for item in body.user_ids}
    if users != set(
        db.scalars(
            ctx.query(TenantMembership)
            .with_only_columns(TenantMembership.user_id)
            .where(TenantMembership.user_id.in_(users), TenantMembership.active.is_(True))
        )
    ):
        fail("Selecciona usuarios activos del salón.", 422)
    row = m.Register(
        tenant_id=ctx.id,
        branch_id=branch.id,
        code=body.code,
        name=body.name,
        data={"active": body.active, "user_ids": sorted(users)},
    )
    db.add(row)
    db.flush()
    event(db, request, ctx, row, "register_created")
    db.commit()
    return {"id": row.id}


@router.post("/cash-registers/{identifier}/open", status_code=201)
def open_register(
    identifier: UUID,
    body: s.Open,
    db: DB,
    request: Request,
    key: Key,
    ctx=authorize("cash_register.open"),
):
    register = find(db, ctx, m.Register, identifier)

    def save():
        if not register.data["active"] or (
            register.data["user_ids"] and ctx.identity.user.id not in register.data["user_ids"]
        ):
            fail("La caja no está disponible.", 403)
        if db.scalar(select(m.CashSession.id).filter_by(register_id=register.id, closed_at=None)):
            fail("La caja ya tiene una sesión abierta.")
        units = denominations(body)
        row = m.CashSession(
            tenant_id=ctx.id,
            branch_id=register.branch_id,
            register_id=register.id,
            actor_id=ctx.identity.user.id,
            currency=ctx.tenant.currency,
        )
        db.add(row)
        db.flush()
        movement(db, ctx, row, "OPENING", body.amount_minor, row.id, body.note)
        event(
            db,
            request,
            ctx,
            row,
            "cash_opened",
            amount_minor=body.amount_minor,
            denominations=units,
        )
        return {"id": row.id, "register_id": register.id, "expected_minor": body.amount_minor}

    return execute(db, ctx, "cash_open", key, body, save, identifier)


@router.get("/cash-sessions/current")
def current(db: DB, branch_id: UUID, ctx=authorize("cash_register.view")):
    branch = get_branch(db, ctx, branch_id)
    rows = db.scalars(scoped(ctx, m.CashSession).filter_by(branch_id=branch.id, closed_at=None))
    output = []
    for row in rows:
        register = db.get(m.Register, row.register_id)
        if not register.data["user_ids"] or ctx.identity.user.id in register.data["user_ids"]:
            output.append(
                {
                    "id": row.id,
                    "name": register.name,
                    "register_id": register.id,
                    "expected_minor": cash_balance(db, row),
                    "currency": row.currency,
                }
            )
    return output


@router.get("/cash-sessions/{identifier}")
def cash_detail(identifier: UUID, db: DB, ctx=authorize("cash_register.view")):
    row = find(db, ctx, m.CashSession, identifier)
    register = db.get(m.Register, row.register_id)
    if register.data["user_ids"] and ctx.identity.user.id not in register.data["user_ids"]:
        require(db, ctx, "cash_register.audit")
    return {
        "session": row,
        "expected_minor": cash_balance(db, row),
        "movements": list(
            db.scalars(
                select(m.Movement).filter_by(session_id=row.id).order_by(m.Movement.created_at)
            )
        ),
        "counts": list(
            db.scalars(
                select(m.CashCount).filter_by(session_id=row.id).order_by(m.CashCount.created_at)
            )
        ),
    }


@router.get("/cash-sessions/{identifier}/receipt")
def closing_receipt(identifier: UUID, db: DB, ctx=authorize("cash_register.audit")):
    from app.shared.api import required

    row = find(db, ctx, m.CashSession, identifier)
    return required(db.scalar(scoped(ctx, m.Receipt).filter_by(source_id=row.id, kind="CJA")))


@router.post("/cash-sessions/{identifier}/movements")
def manual_movement(
    identifier: UUID,
    body: s.Movement,
    db: DB,
    request: Request,
    key: Key,
    ctx=authorize("cash_register.movements.create"),
):
    row = find(db, ctx, m.CashSession, identifier)

    def save():
        live_session(db, ctx, row.branch_id, row.id, row.currency)
        sign = -1 if body.kind in {"WITHDRAWAL", "ADJUSTMENT_OUT"} else 1
        item = movement(db, ctx, row, body.kind, sign * body.amount_minor, note=body.note)
        db.flush()
        event(
            db,
            request,
            ctx,
            row,
            "cash_movement",
            movement_id=item.id,
            amount_minor=item.amount_minor,
        )
        return {"id": item.id, "expected_minor": cash_balance(db, row)}

    return execute(db, ctx, "cash_movement", key, body, save, identifier)


@router.post("/cash-sessions/{identifier}/count")
@router.post("/cash-sessions/{identifier}/close")
def count(
    identifier: UUID,
    body: s.Count,
    db: DB,
    request: Request,
    key: Key,
    ctx=authorize("cash_register.count"),
):
    final = request.url.path.endswith("/close")
    if final:
        require(db, ctx, "cash_register.close")
    row = find(db, ctx, m.CashSession, identifier)

    def save():
        live_session(db, ctx, row.branch_id, row.id, row.currency)
        expected = cash_balance(db, row)
        difference = body.amount_minor - expected
        if difference and final and not body.note.strip():
            fail("Explica la diferencia para cerrar la caja.", 422)
        item = m.CashCount(
            session_id=row.id,
            actor_id=ctx.identity.user.id,
            final=final,
            expected_minor=expected,
            counted_minor=body.amount_minor,
            snapshot={"denominations": denominations(body), "note": body.note},
        )
        db.add(item)
        db.flush()
        result = {
            "count_id": item.id,
            "expected_minor": expected,
            "counted_minor": body.amount_minor,
            "difference_minor": difference,
            "currency": row.currency,
        }
        if final:
            row.closed_at = utcnow()
            row.closing = result
            result = {**result, "receipt_code": receipt(db, ctx, row, "CJA", result).code}
        event(db, request, ctx, row, "cash_closed" if final else "cash_counted", **result)
        return result

    return execute(db, ctx, "cash_close" if final else "cash_count", key, body, save, identifier)


@router.post("/cash-transfers")
def transfer(
    body: s.Transfer, db: DB, request: Request, key: Key, ctx=authorize("cash_register.transfer")
):
    origin = find(db, ctx, m.CashSession, body.source)
    target = find(db, ctx, m.CashSession, body.destination)

    def save():
        if origin.id == target.id or origin.currency != target.currency:
            fail("Selecciona dos cajas distintas en la misma moneda.", 422)
        live_session(db, ctx, origin.branch_id, origin.id, origin.currency)
        live_session(db, ctx, target.branch_id, target.id, origin.currency)
        reference = str(uuid4())
        movement(db, ctx, origin, "TRANSFER_OUT", -body.amount_minor, reference, body.note)
        movement(db, ctx, target, "TRANSFER_IN", body.amount_minor, reference, body.note)
        event(
            db,
            request,
            ctx,
            origin,
            "cash_transferred",
            reference=reference,
            destination=target.id,
            amount_minor=body.amount_minor,
        )
        return {"reference": reference}

    return execute(db, ctx, "cash_transfer", key, body, save)
