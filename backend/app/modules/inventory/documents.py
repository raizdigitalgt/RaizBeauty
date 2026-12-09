from typing import Literal

from fastapi import HTTPException, Request
from sqlalchemy import or_

from app.dependencies.access import DB
from app.modules.commercial.service import visible_permissions
from app.modules.inventory import ledger as stock
from app.modules.inventory import models as m
from app.modules.inventory import schemas as s
from app.modules.inventory import workflows as flow
from app.modules.inventory.router import Key, router, run, upsert
from app.modules.operations.service import all_branches, authorize, get_branch, require
from app.modules.pos.models import FinancialAttachment
from app.modules.pos.service import attach_financial_proof, live_session, movement
from app.shared.api import required
from app.shared.files import download_file


def get_document(db, ctx, identifier, kind):
    row = stock.scoped(db, ctx, m.Document, identifier, branch=True)
    if row.kind != kind:
        raise HTTPException(404, "Documento no encontrado.")
    if row.destination_branch_id:
        get_branch(db, ctx, row.destination_branch_id)
    return row


@router.get("/documents")
def documents(branch_id: str, db: DB, ctx=authorize("inventory.view")):
    branch = get_branch(db, ctx, branch_id)
    allowed = {row.id for row in ctx.branches}
    statement = ctx.query(m.Document).where(
        or_(m.Document.branch_id == branch.id, m.Document.destination_branch_id == branch.id),
        m.Document.branch_id.in_(allowed),
        or_(
            m.Document.destination_branch_id.is_(None),
            m.Document.destination_branch_id.in_(allowed),
        ),
    )
    permissions, _ = visible_permissions(db, ctx.id, ctx.permissions)
    if "tenant.inventory.purchases" not in permissions:
        statement = statement.where(m.Document.kind != "PURCHASE")
    rows = db.scalars(
        statement.order_by(m.Document.created_at.desc(), m.Document.id.desc()).limit(200)
    )
    return [
        stock.details(row)
        for row in rows
        if not row.destination_branch_id or row.destination_branch_id in allowed
    ]


@router.get("/suppliers")
def suppliers(db: DB, ctx=authorize("inventory.suppliers")):
    return [
        stock.details(row) for row in db.scalars(ctx.query(m.Supplier).order_by(m.Supplier.name))
    ]


@router.put("/suppliers/{identifier}/catalog")
def supplier_catalog(
    identifier: str,
    body: s.SupplierCatalog,
    key: Key,
    db: DB,
    request: Request,
    ctx=authorize("inventory.suppliers"),
):
    all_branches(ctx)
    row = stock.scoped(db, ctx, m.Supplier, identifier)

    def execute():
        identifiers = set()
        for offer in body.items:
            item = stock.scoped(db, ctx, m.Item, offer.item_id)
            if offer.unit_id != item.unit_id and offer.unit_id not in item.conversions:
                stock.conflict("La unidad del proveedor no está configurada en el producto.")
            if bool(offer.quoted_on) != (offer.quoted_minor is not None):
                stock.conflict("Indica el importe y la fecha de la cotización.")
            identity = (offer.item_id, offer.unit_id)
            if identity in identifiers:
                stock.conflict("La presentación ya está registrada para este proveedor.")
            identifiers.add(identity)
        row.data = {**row.data, "catalog": body.model_dump(mode="json")["items"]}
        stock.event(db, ctx, request, row, "supplier.catalog")
        return stock.details(row)

    return run(db, ctx, "supplier.catalog", key, body, execute, row.id)


@router.post("/suppliers")
def save_supplier(
    body: s.SupplierInput, key: Key, db: DB, request: Request, ctx=authorize("inventory.suppliers")
):
    all_branches(ctx)
    payload = body.model_dump()
    values = {field: payload.pop(field) for field in ("name", "active")}
    values.update(code=payload.pop("code").upper(), data=payload)
    current = db.scalar(ctx.query(m.Supplier).filter_by(code=values["code"]))
    if current:
        payload["catalog"] = current.data.get("catalog", [])
    return run(
        db,
        ctx,
        "supplier.save",
        key,
        body,
        lambda: upsert(
            db,
            ctx,
            request,
            m.Supplier,
            values,
            {"code": values["code"]},
            "supplier.save",
        ),
    )


@router.post("/purchases")
def create_purchase(
    body: s.PurchaseInput, key: Key, db: DB, request: Request, ctx=authorize("inventory.purchases")
):
    def execute():
        supplier = stock.scoped(db, ctx, m.Supplier, body.supplier_id)
        if not supplier.active:
            stock.conflict("El proveedor está inactivo.")
        wh = stock.warehouse(db, ctx, body.warehouse_id)
        stock.opening(db, ctx, wh.branch_id)
        values = body.model_dump(mode="json", exclude={"supplier_id"})
        values.update(
            lines=flow.normalize_lines(db, ctx, wh, body.lines),
            received={},
            currency=ctx.tenant.currency,
        )
        return flow.document(db, ctx, request, wh, "PURCHASE", values, supplier_id=supplier.id)

    return run(db, ctx, "purchase.create", key, body, execute)


@router.post("/purchases/{identifier}/status/{action}")
def purchase_state(
    identifier: str,
    action: Literal["submit", "approve", "reject", "cancel"],
    body: s.Confirmation,
    key: Key,
    db: DB,
    request: Request,
    ctx=authorize("inventory.view"),
):
    require(
        db, ctx, "inventory.approve" if action in {"approve", "reject"} else "inventory.purchases"
    )
    row = get_document(db, ctx, identifier, "PURCHASE")

    def execute():
        statuses, target = {
            "submit": ({"DRAFT"}, "PENDING"),
            "approve": ({"PENDING"}, "APPROVED"),
            "reject": ({"PENDING"}, "REJECTED"),
            "cancel": ({"DRAFT", "PENDING", "APPROVED"}, "CANCELLED"),
        }[action]
        flow.check(row, body, statuses)
        if action in {"approve", "reject"}:
            flow.separate_reviewer(ctx, row)
        flow.change(db, ctx, request, row, action, target, row.data, snapshot={"note": body.note})
        return stock.details(row)

    return run(db, ctx, "purchase." + action, key, body, execute, row.id)


@router.post("/purchases/{identifier}/receipts")
def purchase_receipt(
    identifier: str,
    body: s.ReceiptInput,
    key: Key,
    db: DB,
    request: Request,
    ctx=authorize("inventory.receive"),
):
    row = get_document(db, ctx, identifier, "PURCHASE")
    return run(
        db,
        ctx,
        "purchase.receive",
        key,
        body,
        lambda: flow.receive_purchase(db, ctx, request, row, body),
        row.id,
    )


@router.get("/payables")
def payables(branch_id: str, db: DB, ctx=authorize("inventory.pay")):
    branch = get_branch(db, ctx, branch_id)
    today = stock.local_day(branch)
    return [
        flow.payable_view(db, row, today)
        for row in db.scalars(
            ctx.query(m.Payable)
            .filter_by(branch_id=branch.id)
            .order_by(m.Payable.due_on, m.Payable.id)
        )
    ]


@router.post("/payables/{identifier}/payments")
def pay(
    identifier: str,
    body: s.PaymentInput,
    key: Key,
    db: DB,
    request: Request,
    ctx=authorize("inventory.pay"),
):
    row = stock.scoped(db, ctx, m.Payable, identifier, branch=True)

    def execute():
        session = None
        if body.method == "CASH":
            require(db, ctx, "cash_register.movements.create")
            session = live_session(db, ctx, row.branch_id, body.cash_session_id, row.currency)
        elif body.cash_session_id:
            stock.conflict("La caja solo corresponde a pagos con efectivo de una sesión.")
        today = stock.local_day(get_branch(db, ctx, row.branch_id))
        if body.amount_minor > flow.payable_view(db, row, today)["balance_minor"]:
            stock.conflict("El pago supera el saldo de la factura.")
        if db.scalar(
            ctx.query(m.SupplierPayment).filter_by(payable_id=row.id, reference=body.reference)
        ):
            stock.conflict("La referencia ya existe para esta factura.")
        payment = m.SupplierPayment(
            tenant_id=ctx.id,
            branch_id=row.branch_id,
            payable_id=row.id,
            actor_id=ctx.identity.user.id,
            **body.model_dump(exclude={"attachment"}),
        )
        db.add(payment)
        stock.event(db, ctx, request, payment, "payable.pay", amount_minor=body.amount_minor)
        attach_financial_proof(db, ctx, "INV_PAYMENT", payment.id, body.attachment)
        if session:
            movement(
                db, ctx, session, "SUPPLIER_PAYMENT", -body.amount_minor, payment.id, body.reference
            )
        return flow.payable_view(db, row, today)

    return run(db, ctx, "payable.pay", key, body, execute, row.id)


@router.post("/transfers")
def create_transfer(
    body: s.TransferInput, key: Key, db: DB, request: Request, ctx=authorize("inventory.transfer")
):
    def execute():
        source = stock.warehouse(db, ctx, body.warehouse_id)
        target = stock.warehouse(db, ctx, body.destination_id)
        if source.id == target.id:
            stock.conflict("Selecciona almacenes diferentes.")
        stock.opening(db, ctx, source.branch_id)
        stock.opening(db, ctx, target.branch_id)
        values = body.model_dump(mode="json")
        values["lines"] = flow.normalize_lines(db, ctx, source, body.lines, include_lot=True)
        return flow.document(
            db, ctx, request, source, "TRANSFER", values, destination_branch_id=target.branch_id
        )

    return run(db, ctx, "transfer.create", key, body, execute)


@router.post("/transfers/{identifier}/dispatch")
def dispatch_transfer(
    identifier: str,
    body: s.Confirmation,
    key: Key,
    db: DB,
    request: Request,
    ctx=authorize("inventory.transfer"),
):
    row = get_document(db, ctx, identifier, "TRANSFER")
    return run(
        db,
        ctx,
        "transfer.dispatch",
        key,
        body,
        lambda: flow.send_transfer(db, ctx, request, row, body),
        row.id,
    )


@router.post("/transfers/{identifier}/receipts")
def transfer_receipt(
    identifier: str,
    body: s.TransferReceipt,
    key: Key,
    db: DB,
    request: Request,
    ctx=authorize("inventory.transfer"),
):
    row = get_document(db, ctx, identifier, "TRANSFER")
    return run(
        db,
        ctx,
        "transfer.receive",
        key,
        body,
        lambda: flow.receive_transfer(db, ctx, request, row, body),
        row.id,
    )


@router.post("/transfers/{identifier}/resolve")
def resolve_transfer(
    identifier: str,
    body: s.TransferResolution,
    key: Key,
    db: DB,
    request: Request,
    ctx=authorize("inventory.adjust"),
):
    row = get_document(db, ctx, identifier, "TRANSFER")

    def execute():
        flow.check(row, body, {"IN_TRANSIT", "PARTIAL"})
        flow.separate_reviewer(ctx, row)
        stock.opening(db, ctx, row.destination_branch_id)
        remaining = row.data["transit"]
        wh = None
        if body.disposition == "QUARANTINE":
            if not body.warehouse_id:
                stock.conflict("Selecciona un almacén de cuarentena.")
            wh = stock.warehouse(db, ctx, body.warehouse_id, row.destination_branch_id)
            if wh.kind != "QUARANTINE":
                stock.conflict("El almacén debe ser de cuarentena.")
        elif body.warehouse_id:
            stock.conflict("Un faltante no puede ingresar en un almacén.")
        event = flow.change(
            db,
            ctx,
            request,
            row,
            "resolve",
            "RESOLVED",
            {**row.data, "transit": []},
            snapshot={**body.model_dump(mode="json"), "lines": remaining},
        )
        if wh:
            for index, chunk in enumerate(remaining):
                line = {key: value for key, value in chunk.items() if key != "source_movement_id"}
                stock.receive(
                    db,
                    ctx,
                    wh,
                    s.ValuedLine.model_validate(line),
                    kind="TRANSFER_IN",
                    origin=event.id,
                    key=index,
                    note=body.note,
                )
        return stock.details(row)

    return run(db, ctx, "transfer.resolve", key, body, execute, row.id)


@router.post("/counts")
def create_count(
    body: s.CountInput, key: Key, db: DB, request: Request, ctx=authorize("inventory.count")
):
    def execute():
        wh = stock.warehouse(db, ctx, body.warehouse_id)
        stock.opening(db, ctx, wh.branch_id)
        values = body.model_dump(mode="json", exclude={"attachment"})
        values["has_attachment"] = bool(body.attachment)
        values["lines"] = flow.count_lines(db, ctx, wh, body.lines)
        result = flow.document(db, ctx, request, wh, "COUNT", values)
        attach_financial_proof(db, ctx, "INV_COUNT", result["id"], body.attachment)
        return result

    return run(db, ctx, "count.create", key, body, execute)


@router.get("/attachments/{kind}/{identifier}")
def attachment(
    kind: Literal["receipt", "payment", "count"],
    identifier: str,
    db: DB,
    ctx=authorize("inventory.view"),
):
    if kind == "receipt":
        require(db, ctx, "inventory.receive")
        row = stock.scoped(db, ctx, m.DocumentEvent, identifier, branch=True)
        get_document(db, ctx, row.document_id, "PURCHASE")
    elif kind == "payment":
        require(db, ctx, "inventory.pay")
        row = stock.scoped(db, ctx, m.SupplierPayment, identifier, branch=True)
    else:
        require(db, ctx, "inventory.count")
        row = get_document(db, ctx, identifier, "COUNT")
    proof = required(
        db.scalar(
            ctx.query(FinancialAttachment).filter_by(
                kind="INV_" + kind.upper(),
                source_id=row.id,
            )
        )
    )
    return download_file(db, ctx.id, proof.file_id)


@router.post("/counts/{identifier}/submit")
def submit_count(
    identifier: str,
    body: s.Confirmation,
    key: Key,
    db: DB,
    request: Request,
    ctx=authorize("inventory.count"),
):
    row = get_document(db, ctx, identifier, "COUNT")

    def execute():
        flow.check(row, body, {"DRAFT"})
        flow.change(
            db, ctx, request, row, "submit", "PENDING", row.data, snapshot={"note": body.note}
        )
        return stock.details(row)

    return run(db, ctx, "count.submit", key, body, execute, row.id)


@router.post("/counts/{identifier}/confirm")
def close_count(
    identifier: str,
    body: s.Confirmation,
    key: Key,
    db: DB,
    request: Request,
    ctx=authorize("inventory.adjust"),
):
    row = get_document(db, ctx, identifier, "COUNT")
    return run(
        db,
        ctx,
        "count.confirm",
        key,
        body,
        lambda: flow.confirm_count(db, ctx, request, row, body),
        row.id,
    )
