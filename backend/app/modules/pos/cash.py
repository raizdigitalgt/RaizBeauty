from datetime import date
from uuid import UUID, uuid4

from fastapi import Request
from sqlalchemy import select

from app.database.base import utcnow
from app.dependencies.access import DB
from app.modules.operations.service import authorize, get_branch, require
from app.modules.pos import models as m
from app.modules.pos import schemas as s
from app.modules.pos.approvals import consume, new_approval, status
from app.modules.pos.checkout import receipt
from app.modules.pos.receivables import ExportFormat, export, local_day
from app.modules.pos.router import Key, execute, router
from app.modules.pos.service import (
    cash_balance,
    event,
    fail,
    financial_policy,
    find,
    live_session,
    movement,
    scoped,
)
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
        receipt(db, ctx, row, "APE", {"amount_minor": body.amount_minor, "currency": row.currency})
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
def current(
    db: DB, branch_id: UUID, include_review: bool = False, ctx=authorize("cash_register.view")
):
    branch = get_branch(db, ctx, branch_id)
    rows = db.scalars(scoped(ctx, m.CashSession).filter_by(branch_id=branch.id, closed_at=None))
    output = []
    for row in rows:
        register = db.get(m.Register, row.register_id)
        if (include_review or not row.closing_review) and (
            not register.data["user_ids"] or ctx.identity.user.id in register.data["user_ids"]
        ):
            output.append(
                {
                    "id": row.id,
                    "name": register.name,
                    "register_id": register.id,
                    "expected_minor": cash_balance(db, row),
                    "currency": row.currency,
                    "under_review": bool(row.closing_review),
                }
            )
    return output


@router.get("/cash-sessions/history")
def cash_history(
    db: DB,
    branch_id: UUID,
    actor_id: UUID | None = None,
    start: date | None = None,
    end: date | None = None,
    format: ExportFormat = "json",
    ctx=authorize("cash_register.audit"),
):
    branch = get_branch(db, ctx, branch_id)
    query = scoped(ctx, m.CashSession).filter_by(branch_id=branch.id)
    if actor_id:
        query = query.filter_by(actor_id=str(actor_id))
    items = []
    for row in db.scalars(query.order_by(m.CashSession.created_at.desc())):
        day = local_day(row.closed_at or row.created_at, branch)
        if (start and day < start) or (end and day > end):
            continue
        movements = list(db.scalars(select(m.Movement).filter_by(session_id=row.id)))
        items.append(
            {
                "id": row.id,
                "register": db.get(m.Register, row.register_id).name,
                "actor_id": row.actor_id,
                "opened_at": row.created_at,
                "closed_at": row.closed_at,
                "currency": row.currency,
                "expected_minor": sum(item.amount_minor for item in movements),
                "counted_minor": row.closing["counted_minor"] if row.closing else None,
                "difference_minor": row.closing["difference_minor"] if row.closing else None,
                "incoming_minor": sum(
                    item.amount_minor for item in movements if item.amount_minor > 0
                ),
                "outgoing_minor": -sum(
                    item.amount_minor for item in movements if item.amount_minor < 0
                ),
                "status": "CLOSED"
                if row.closed_at
                else "UNDER_REVIEW"
                if row.closing_review
                else "OPEN",
            }
        )
    if format == "json":
        return {"items": items}
    headers = [
        "Caja",
        "Usuario",
        "Apertura",
        "Cierre",
        "Moneda",
        "Esperado",
        "Contado",
        "Diferencia",
        "Entradas",
        "Salidas",
        "Estado",
    ]
    return export(
        db, ctx, format, headers, [list(item.values())[1:] for item in items], "historial-caja"
    )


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
        live_session(db, ctx, row.branch_id, row.id, row.currency, reviewing=final)
        expected = cash_balance(db, row)
        difference = body.amount_minor - expected
        policy = financial_policy(db, ctx.id)
        if (
            difference
            and final
            and policy.cash_difference_reason_required
            and not body.note.strip()
        ):
            fail("Explica la diferencia para cerrar la caja.", 422)
        previous = row.closing_review
        if final and body.review_version != (previous["version"] if previous else None):
            fail("El arqueo cambió. Actualiza la sesión antes de continuar.")
        if previous and not body.approval_id and previous["actor_id"] != ctx.identity.user.id:
            fail("El responsable del arqueo debe registrar la corrección.", 403)
        units = denominations(body)
        if body.approval_id:
            if not final or not previous:
                fail("La caja no tiene un arqueo pendiente.")
            approval = consume(db, ctx, row, "CASH_CLOSE", body, mandatory=True)
            if expected != previous["expected_minor"]:
                fail("El saldo de caja cambió desde el arqueo.")
            result = {**previous, "approval_id": approval.id, "status": "CLOSED"}
            item = db.get(m.CashCount, previous["count_id"])
            item.final = True
        else:
            if previous:
                old = db.get(m.FinancialApproval, previous["approval_id"])
                if old and status(old) in {"PENDING", "APPROVED"}:
                    old.status = "CANCELLED"
            review = (
                final
                and policy.cash_review_required
                and abs(difference) > policy.cash_tolerance_minor
            )
            item = m.CashCount(
                session_id=row.id,
                actor_id=ctx.identity.user.id,
                final=final and not review,
                expected_minor=expected,
                counted_minor=body.amount_minor,
                snapshot={"denominations": units, "note": body.note},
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
            if review:
                revision = (previous["version"] if previous else 0) + 1
                snapshot = {
                    **result,
                    "version": revision,
                    "status": "UNDER_REVIEW",
                    "denominations": units,
                    "note": body.note,
                    "actor_id": ctx.identity.user.id,
                }
                row.closing_review = snapshot
                signed = body.model_copy(update={"review_version": revision})
                approval = new_approval(
                    db,
                    ctx,
                    row,
                    "CASH_CLOSE",
                    signed,
                    {
                        **snapshot,
                        "register_id": row.register_id,
                        "amount_minor": abs(difference),
                        "reason": body.note,
                    },
                )
                row.closing_review = {**snapshot, "approval_id": approval.id}
                event(db, request, ctx, row, "cash_review_requested", **row.closing_review)
                return row.closing_review
        if final:
            row.closed_at = utcnow()
            row.closing_review = None
            result["review_required"] = bool(body.approval_id)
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
