from uuid import UUID

from fastapi import Request
from sqlalchemy import select

from app.dependencies.access import DB
from app.modules.operations.service import authorize, require
from app.modules.pos import models as m
from app.modules.pos import schemas as s
from app.modules.pos.approvals import consume
from app.modules.pos.checkout import version
from app.modules.pos.router import Key, execute, router
from app.modules.pos.service import event, fail, financial_policy, find, view_sale
from app.shared.api import required


def price_details(db, sale, body):
    if sale.status != "OPEN" or sale.finalized_at or sale.paid_minor or sale.deposit_minor:
        fail("La cuenta tiene operaciones financieras o dejó de estar abierta.")
    line = required(db.scalar(select(m.Line).filter_by(id=str(body.line_id), sale_id=sale.id)))
    if line.step_id or line.snapshot.get("package_id"):
        fail("El precio histórico de una cita o de un paquete permanece fijo.")
    if body.unit_minor == line.unit_minor or body.unit_minor * line.quantity < line.discount_minor:
        fail("El nuevo precio debe ser distinto y cubrir el descuento existente.", 422)
    return line, {
        "line_id": line.id,
        "currency": sale.currency,
        "original_minor": line.unit_minor,
        "requested_minor": body.unit_minor,
        "difference_minor": body.unit_minor - line.unit_minor,
        "amount_minor": abs(body.unit_minor - line.unit_minor) * line.quantity,
        "reason": body.reason,
        "kind": body.kind,
    }


@router.post("/sales/{identifier}/price")
def change_price(
    identifier: UUID,
    body: s.PriceChange,
    db: DB,
    request: Request,
    key: Key,
    ctx=authorize("sales.price.request"),
):
    sale = find(db, ctx, m.Sale, identifier)

    def save():
        version(sale, body.version)
        line, details = price_details(db, sale, body)
        if details["difference_minor"] < 0:
            require(db, ctx, "sales.discount")
            excluded = {str(item) for item in financial_policy(db, ctx.id).discount_excluded_items}
            if (line.service_id or line.product_id) in excluded:
                fail("El concepto está excluido de reducciones de precio.", 422)
        approval = consume(db, ctx, sale, "PRICE", body, mandatory=True)
        if approval.description != details:
            fail("El importe original cambió desde la solicitud.")
        line.unit_minor = body.unit_minor
        delta = details["difference_minor"] * line.quantity
        line.total_minor += delta
        sale.total_minor += delta
        line.snapshot = {
            **line.snapshot,
            "price_approval_id": approval.id,
            "original_unit_minor": line.snapshot.get(
                "original_unit_minor", details["original_minor"]
            ),
        }
        sale.version += 1
        event(
            db,
            request,
            ctx,
            sale,
            "price_changed",
            approval_id=approval.id,
            version=body.version,
            **details,
        )
        return view_sale(db, sale, detail=True)

    return execute(db, ctx, "sale_price_change", key, body, save, sale.id)
