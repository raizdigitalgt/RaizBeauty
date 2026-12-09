from fastapi import Request
from sqlalchemy import func, select

from app.dependencies.access import DB
from app.modules.inventory import ledger as stock
from app.modules.inventory import models as m
from app.modules.inventory import schemas as s
from app.modules.inventory import workflows as flow
from app.modules.inventory.documents import get_document
from app.modules.inventory.router import Key, router, run
from app.modules.operations.service import authorize, get_branch
from app.shared.api import required


@router.post("/purchases/{identifier}/returns")
def return_to_supplier(
    identifier: str,
    body: s.SupplierReturn,
    key: Key,
    db: DB,
    request: Request,
    ctx=authorize("inventory.receive"),
):
    row = get_document(db, ctx, identifier, "PURCHASE")

    def execute():
        flow.check(row, body, {"PARTIAL", "RECEIVED"})
        stock.opening(db, ctx, row.branch_id)
        receipt = stock.scoped(db, ctx, m.DocumentEvent, body.receipt_id, branch=True)
        if receipt.document_id != row.id or receipt.action != "receive":
            stock.conflict("Selecciona una recepción de la orden.")
        wh = stock.warehouse(db, ctx, row.data["warehouse_id"], row.branch_id)
        inbound = stock.scoped(db, ctx, m.StockMove, body.movement_id, branch=True)
        if (
            inbound.kind != "PURCHASE"
            or inbound.origin_id != receipt.id
            or inbound.warehouse_id != wh.id
        ):
            stock.conflict("El movimiento no pertenece a la recepción seleccionada.")
        previous = db.scalars(
            ctx.query(m.DocumentEvent).filter_by(document_id=row.id, action="vendor_return")
        )
        already = sum(
            event.data["quantity_milli"]
            for event in previous
            if event.data["movement_id"] == inbound.id
        )
        if already + body.quantity_milli > inbound.quantity_milli:
            stock.conflict("La devolución supera el saldo de la recepción.")
        entry = stock.item(db, ctx, inbound.item_id, wh.branch_id)
        lot = stock.scoped(db, ctx, m.Lot, inbound.lot_id) if inbound.lot_id else None
        event = flow.change(
            db,
            ctx,
            request,
            row,
            "vendor_return",
            row.status,
            row.data,
            snapshot=body.model_dump(mode="json"),
        )
        movements = stock.dispatch(
            db,
            ctx,
            wh,
            entry,
            body.quantity_milli,
            kind="SUPPLIER_RETURN",
            origin=event.id,
            key=0,
            note=body.note,
            exact_lot=True,
            lot_code=lot.code if lot else None,
            allow_blocked=True,
        )
        return {
            "purchase": stock.details(row),
            "return": stock.details(event),
            "value_minor": -sum(move.value_minor for move in movements),
        }

    return run(db, ctx, "purchase.vendor_return", key, body, execute, row.id)


@router.post("/purchases/{identifier}/supplier-credits")
def record_supplier_credit(
    identifier: str,
    body: s.SupplierCredit,
    key: Key,
    db: DB,
    request: Request,
    ctx=authorize("inventory.pay"),
):
    row = get_document(db, ctx, identifier, "PURCHASE")

    def execute():
        flow.check(row, body, {"PARTIAL", "RECEIVED"})
        returned = stock.scoped(db, ctx, m.DocumentEvent, body.return_id, branch=True)
        if returned.document_id != row.id or returned.action != "vendor_return":
            stock.conflict("Indica una devolución física de la orden.")
        credits = db.scalars(
            ctx.query(m.DocumentEvent).filter_by(document_id=row.id, action="vendor_credit")
        )
        if any(
            entry.data["return_id"] == returned.id or entry.data["reference"] == body.reference
            for entry in credits
        ):
            stock.conflict("La devolución o referencia ya tiene un crédito registrado.")
        payable = required(
            db.scalar(
                ctx.query(m.Payable).filter_by(
                    document_id=row.id,
                    receipt_id=returned.data["receipt_id"],
                )
            )
        )
        today = stock.local_day(get_branch(db, ctx, row.branch_id))
        if body.amount_minor > flow.payable_view(db, payable, today)["balance_minor"]:
            stock.conflict("El crédito supera el saldo pendiente de la cuenta.")
        flow.change(
            db,
            ctx,
            request,
            row,
            "vendor_credit",
            row.status,
            row.data,
            snapshot={**body.model_dump(mode="json"), "payable_id": payable.id},
        )
        return flow.payable_view(db, payable, today)

    return run(db, ctx, "purchase.vendor_credit", key, body, execute, row.id)


def credit_minor(db, payable):
    return db.scalar(
        select(
            func.coalesce(
                func.sum(
                    m.DocumentEvent.data["amount_minor"].as_integer(),
                ),
                0,
            )
        )
        .filter_by(
            tenant_id=payable.tenant_id,
            document_id=payable.document_id,
            action="vendor_credit",
        )
        .where(m.DocumentEvent.data["payable_id"].as_string() == payable.id)
    )
