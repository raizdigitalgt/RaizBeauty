from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Header, Query, Request
from pydantic import AwareDatetime
from sqlalchemy import or_, select

from app.database.base import utcnow
from app.dependencies.access import DB
from app.modules.appointments import models as a
from app.modules.appointments.service import idempotent
from app.modules.operations import models as o
from app.modules.operations.router import policy
from app.modules.operations.service import all_branches, authorize, get_branch, offer_for, require
from app.modules.pos import models as m
from app.modules.pos import schemas as s
from app.modules.pos.checkout import apply_deposit, checkout, finish, refund, version
from app.modules.pos.service import (
    METHODS,
    OPEN,
    balance,
    cart,
    event,
    fail,
    financial_policy,
    find,
    from_appointment,
    method,
    number,
    scoped,
    view_sale,
)
from app.shared.api import required
from app.shared.documents import money, pdf

router = APIRouter(prefix="/tenant", tags=["Punto de venta y finanzas"])
Key = Annotated[str, Header(alias="Idempotency-Key", min_length=12, max_length=100)]


def execute(db, ctx, operation, key, body, action, identifier=None):
    content = body.model_dump(mode="json") if body else {}
    return idempotent(
        db,
        ctx.id,
        ctx.identity.user.id,
        operation,
        key,
        {"id": str(identifier) if identifier else None, "body": content},
        action,
    )


@router.get("/pos/catalog")
def catalog(
    db: DB,
    branch_id: UUID,
    q: str = Query("", max_length=100),
    page: int = Query(1, ge=1, le=1000),
    ctx=authorize("pos.view"),
):
    branch = get_branch(db, ctx, branch_id)
    term = q.strip().casefold()
    results = [
        {
            "id": row.id,
            "name": row.name,
            "kind": "SERVICE",
            "price_minor": offer.get("price_minor")
            if offer.get("price_minor") is not None
            else row.data["price_minor"],
            "variants": [
                {"code": item["code"], "name": item["name"]}
                for item in row.data["variants"]
                if item["state"] == "ACTIVE"
            ],
        }
        for row in db.scalars(ctx.query(o.Service).filter_by(state="ACTIVE"))
        if (offer := offer_for(row, branch.id)) is not None
        and (term in row.name.casefold() or term in row.code.casefold())
    ]
    results.extend(
        {"id": row.id, "name": row.name, "kind": "PRODUCT", "price_minor": row.data["price_minor"]}
        for row in db.scalars(ctx.query(m.Product))
        if row.data["state"] == "ACTIVE"
        and row.data["sellable"]
        and (not row.data["branches"] or branch.id in row.data["branches"])
        and any(
            term in item.casefold() for item in (row.name, row.code, row.sku, row.data["barcode"])
        )
    )
    results.sort(key=lambda row: (row["name"].casefold(), row["id"]))
    return {
        "items": results[(page - 1) * 30 : page * 30],
        "has_more": len(results) > page * 30,
        "currency": ctx.tenant.currency,
    }


@router.get("/pos/products")
def products(db: DB, branch_id: UUID, ctx=authorize("pos.products.manage")):
    branch = get_branch(db, ctx, branch_id)
    return [
        {"id": row.id, "code": row.code, "sku": row.sku, "name": row.name, **row.data}
        for row in db.scalars(ctx.query(m.Product).order_by(m.Product.name))
        if not row.data["branches"] or branch.id in row.data["branches"]
    ]


def save_product(db, ctx, request, body, row):
    all_branches(ctx)
    for branch in body.branches:
        get_branch(db, ctx, branch)
    row.code, row.sku, row.name = body.code, body.sku, body.name
    row.data = body.model_dump(mode="json", exclude={"code", "sku", "name"})
    db.add(row)
    db.flush()
    event(db, request, ctx, row, "product_saved")
    db.commit()
    return {"id": row.id}


@router.post("/pos/products", status_code=201)
def create_product(body: s.Product, db: DB, request: Request, ctx=authorize("pos.products.manage")):
    return save_product(db, ctx, request, body, m.Product(tenant_id=ctx.id))


@router.put("/pos/products/{identifier}")
def edit_product(
    identifier: UUID,
    body: s.Product,
    db: DB,
    request: Request,
    ctx=authorize("pos.products.manage"),
):
    return save_product(
        db,
        ctx,
        request,
        body,
        required(db.scalar(ctx.query(m.Product).filter_by(id=str(identifier)))),
    )


@router.get("/sales")
@router.get("/pos/pending-accounts")
@router.get("/receivables")
def sales(
    db: DB,
    request: Request,
    branch_id: UUID,
    customer_id: UUID | None = None,
    status: str | None = None,
    specialist_id: UUID | None = None,
    start: AwareDatetime | None = None,
    end: AwareDatetime | None = None,
    q: str = Query("", max_length=100),
    page: int = Query(1, ge=1),
    ctx=authorize("sales.view"),
):
    branch = get_branch(db, ctx, branch_id)
    path = request.url.path
    query = scoped(ctx, m.Sale).filter_by(branch_id=branch.id)
    if path.endswith("/receivables"):
        require(db, ctx, "receivables.view")
        query = query.where(m.Sale.due_on.is_not(None))
    if path.endswith("/pending-accounts"):
        query = query.where(m.Sale.status.in_(OPEN))
    if status:
        query = query.filter_by(status=status)
    if start:
        query = query.where(m.Sale.created_at >= start)
    if end:
        query = query.where(m.Sale.created_at < end)
    if customer_id:
        query = query.filter_by(customer_id=str(customer_id))
    if specialist_id:
        query = query.where(
            m.Sale.id.in_(select(m.Line.sale_id).where(m.Line.specialist_id == str(specialist_id)))
        )
    if q:
        term = "%" + q + "%"
        query = query.where(
            or_(
                m.Sale.code.ilike(term),
                m.Sale.customer_id.in_(
                    ctx.query(o.Customer)
                    .with_only_columns(o.Customer.id)
                    .where(o.Customer.name.ilike(term))
                ),
            )
        )
    rows = list(
        db.scalars(
            query.order_by(m.Sale.created_at.desc(), m.Sale.id).offset((page - 1) * 30).limit(31)
        )
    )
    return {"items": [view_sale(db, row) for row in rows[:30]], "has_more": len(rows) > 30}


@router.get("/customers/{identifier}/sales")
def customer_sales(
    identifier: UUID, db: DB, page: int = Query(1, ge=1), ctx=authorize("sales.view")
):
    from app.modules.operations.service import record

    require(db, ctx, "customers.view")
    customer = record(db, ctx.id, o.Customer, identifier, ctx)
    rows = list(
        db.scalars(
            scoped(ctx, m.Sale)
            .filter_by(customer_id=customer.id)
            .order_by(m.Sale.created_at.desc())
            .offset((page - 1) * 25)
            .limit(26)
        )
    )
    return {"items": [view_sale(db, row) for row in rows[:25]], "has_more": len(rows) > 25}


@router.get("/pos/appointment-account/{identifier}")
def appointment_account(identifier: UUID, db: DB, ctx=authorize("sales.view")):
    appointment = find(db, ctx, a.Appointment, identifier)
    row = db.scalar(scoped(ctx, m.Sale).filter_by(appointment_id=appointment.id))
    return view_sale(db, row) if row else None


@router.post("/sales", status_code=201)
def create(body: s.Create, db: DB, request: Request, key: Key, ctx=authorize("sales.create")):
    branch = get_branch(db, ctx, body.branch_id)

    def save():
        row = m.Sale(
            tenant_id=ctx.id,
            branch_id=branch.id,
            actor_id=ctx.identity.user.id,
            origin="DIRECT",
            code=number(db, ctx.id, branch.id, "CTA"),
            currency=ctx.tenant.currency,
        )
        db.add(row)
        db.flush()
        cart(db, ctx, row, branch, body)
        db.flush()
        event(db, request, ctx, row, "account_created")
        return view_sale(db, row, detail=True)

    return execute(db, ctx, "sale_create", key, body, save)


@router.post("/sales/from-appointment/{identifier}")
def recover(identifier: UUID, db: DB, ctx=authorize("sales.create")):
    appointment = find(db, ctx, a.Appointment, identifier)
    row = from_appointment(db, appointment, ctx.identity.user.id)
    if row is None:
        fail("La cita no tiene servicios realizados.", 422)
    db.commit()
    return view_sale(db, row, detail=True)


@router.get("/sales/{identifier}")
def detail(identifier: UUID, db: DB, ctx=authorize("sales.view")):
    row = find(db, ctx, m.Sale, identifier)
    result = view_sale(db, row, detail=True)
    result["available_deposits"] = []
    if row.appointment_id:
        deposits = db.scalars(
            select(a.Deposit)
            .filter_by(appointment_id=row.appointment_id, tenant_id=ctx.id, status="CONFIRMED")
            .where(
                ~select(m.DepositApplication.id)
                .where(m.DepositApplication.deposit_id == a.Deposit.id)
                .exists()
            )
        )
        result["available_deposits"] = [
            {
                "id": item.id,
                "amount_minor": item.amount_minor,
                "recognized": bool(
                    db.scalar(
                        select(m.DepositRecognition.id).filter_by(
                            deposit_id=item.id, tenant_id=ctx.id
                        )
                    )
                ),
            }
            for item in deposits
        ]
    return result


@router.get("/sales/{identifier}/history")
def history(identifier: UUID, db: DB, ctx=authorize("sales.view")):
    from app.modules.audit.models import AuditLog

    row = find(db, ctx, m.Sale, identifier)
    return [
        {"action": item.action, "created_at": item.created_at, "details": item.details}
        for item in db.scalars(
            select(AuditLog)
            .where(
                AuditLog.tenant_id == ctx.id,
                AuditLog.entity == "sales",
                AuditLog.record_id == row.id,
            )
            .order_by(AuditLog.created_at, AuditLog.id)
        )
    ]


@router.get("/sales/{identifier}/payments/{payment_id}/attachment")
def payment_attachment(
    identifier: UUID, payment_id: UUID, db: DB, ctx=authorize("sales.payments.confirm")
):
    from app.shared.files import download_file

    row = find(db, ctx, m.Sale, identifier)
    item = required(db.scalar(select(m.Payment).filter_by(id=str(payment_id), sale_id=row.id)))
    return download_file(db, ctx.id, required(item.file_id))


@router.patch("/sales/{identifier}")
def update(identifier: UUID, body: s.Edit, db: DB, request: Request, ctx=authorize("sales.create")):
    row = find(db, ctx, m.Sale, identifier)
    version(row, body.version)
    before = row.total_minor
    cart(db, ctx, row, get_branch(db, ctx, row.branch_id), body)
    row.version += 1
    event(
        db,
        request,
        ctx,
        row,
        "cart_updated",
        before_minor=before,
        after_minor=row.total_minor,
        discount_minor=row.discount_minor,
    )
    db.commit()
    return view_sale(db, row, detail=True)


@router.post("/sales/{identifier}/checkout")
@router.post("/sales/{identifier}/payments")
@router.post("/receivables/{identifier}/payments")
def collect(
    identifier: UUID,
    body: s.Checkout,
    db: DB,
    request: Request,
    key: Key,
    ctx=authorize("sales.checkout"),
):
    row = find(db, ctx, m.Sale, identifier)
    if row.due_on:
        require(db, ctx, "receivables.collect")
    return execute(
        db, ctx, "sale_checkout", key, body, lambda: checkout(db, ctx, row, body, request), row.id
    )


@router.post("/sales/{identifier}/apply-deposit")
def add_deposit(
    identifier: UUID,
    body: s.ApplyDeposit,
    db: DB,
    request: Request,
    key: Key,
    ctx=authorize("sales.checkout"),
):
    row = find(db, ctx, m.Sale, identifier)

    def save():
        version(row, body.version)
        apply_deposit(db, ctx, row, body.deposit_id, request)
        row.finalized_at = row.finalized_at or utcnow()
        finish(db, ctx, row, request)
        return view_sale(db, row, detail=True)

    return execute(db, ctx, "sale_deposit", key, body, save, row.id)


@router.post("/sales/{identifier}/reconcile-deposit")
def reconcile(
    identifier: UUID,
    body: s.ApplyDeposit,
    db: DB,
    request: Request,
    key: Key,
    reason: str = Query(min_length=5, max_length=200),
    ctx=authorize("sales.deposits.reconcile"),
):
    row = find(db, ctx, m.Sale, identifier)

    def save():
        version(row, body.version)
        if row.status not in OPEN or not row.appointment_id:
            fail("La cuenta no admite conciliación.")
        deposit = required(
            db.scalar(
                select(a.Deposit).filter_by(
                    id=str(body.deposit_id),
                    appointment_id=row.appointment_id,
                    tenant_id=ctx.id,
                    status="CONFIRMED",
                )
            )
        )
        if db.scalar(select(m.DepositRecognition.id).filter_by(deposit_id=deposit.id)):
            fail("El anticipo ya está conciliado.")
        db.add(
            m.DepositRecognition(
                tenant_id=ctx.id,
                deposit_id=deposit.id,
                actor_id=ctx.identity.user.id,
                amount_minor=deposit.amount_minor,
                note=reason,
            )
        )
        event(
            db,
            request,
            ctx,
            row,
            "deposit_reconciled",
            deposit_id=deposit.id,
            amount_minor=deposit.amount_minor,
        )
        return {"deposit_id": deposit.id, "recognized": True}

    return execute(db, ctx, "reconcile_deposit", key, body, save, row.id)


@router.post("/sales/{identifier}/payments/{payment_id}/confirm")
def confirm_payment(
    identifier: UUID,
    payment_id: UUID,
    body: s.Version,
    db: DB,
    request: Request,
    key: Key,
    ctx=authorize("sales.payments.confirm"),
):
    row = find(db, ctx, m.Sale, identifier)

    def save():
        version(row, body.version)
        payment = required(
            db.scalar(select(m.Payment).filter_by(id=str(payment_id), sale_id=row.id))
        )
        if (
            payment.status != "PENDING"
            or row.status not in OPEN
            or payment.amount_minor > balance(row)
        ):
            fail("El pago no se puede confirmar.")
        payment.status, payment.confirmed_at = "CONFIRMED", utcnow()
        row.paid_minor += payment.amount_minor
        event(
            db,
            request,
            ctx,
            row,
            "payment_confirmed",
            payment_id=payment.id,
            amount_minor=payment.amount_minor,
        )
        finish(db, ctx, row, request)
        return view_sale(db, row, detail=True)

    return execute(db, ctx, "confirm_payment", key, body, save, payment_id)


@router.post("/sales/{identifier}/refund")
def return_sale(
    identifier: UUID,
    body: s.Refund,
    db: DB,
    request: Request,
    key: Key,
    ctx=authorize("sales.refund"),
):
    row = find(db, ctx, m.Sale, identifier)
    return execute(
        db, ctx, "sale_refund", key, body, lambda: refund(db, ctx, row, body, request), row.id
    )


@router.post("/sales/{identifier}/void")
def void(
    identifier: UUID,
    body: s.Adjustment,
    db: DB,
    request: Request,
    key: Key,
    ctx=authorize("sales.void"),
):
    row = find(db, ctx, m.Sale, identifier)

    def save():
        version(row, body.version)
        if row.status not in OPEN or row.paid_minor or row.deposit_minor or row.tip_minor:
            fail("Utiliza una devolución para corregir una cuenta que recibió dinero.")
        for payment in db.scalars(select(m.Payment).filter_by(sale_id=row.id, status="PENDING")):
            payment.status = "VOIDED"
        row.status, row.version = "VOIDED", row.version + 1
        event(db, request, ctx, row, "voided", reason=body.reason)
        return view_sale(db, row)

    return execute(db, ctx, "sale_void", key, body, save, row.id)


@router.post("/sales/{identifier}/{operation}")
def hold(
    identifier: UUID,
    operation: Literal["hold", "resume"],
    body: s.Version,
    db: DB,
    request: Request,
    ctx=authorize("sales.create"),
):
    row = find(db, ctx, m.Sale, identifier)
    version(row, body.version)
    before, after = ("OPEN", "ON_HOLD") if operation == "hold" else ("ON_HOLD", "OPEN")
    if row.status != before:
        fail("La cuenta no admite esta acción.")
    row.status, row.version = after, row.version + 1
    event(db, request, ctx, row, operation)
    db.commit()
    return view_sale(db, row, detail=True)


@router.get("/payment-methods")
def methods(db: DB, branch_id: UUID, ctx=authorize("pos.view")):
    branch = get_branch(db, ctx, branch_id)
    rows = {row.code for row in db.scalars(ctx.query(m.PaymentMethod))}
    result = []
    for code in sorted(rows | set(METHODS)):
        from fastapi import HTTPException

        try:
            result.append(method(db, ctx.id, branch.id, code))
        except HTTPException:
            continue
    return result


@router.post("/payment-methods")
def save_method(
    body: s.Method, db: DB, request: Request, ctx=authorize("pos.payment_methods.manage")
):
    all_branches(ctx)
    for branch in body.branches:
        get_branch(db, ctx, branch)
    if body.kind == "CASH" and body.requires_confirmation:
        fail("El efectivo se confirma al recibirlo.", 422)
    row = db.scalar(ctx.query(m.PaymentMethod).filter_by(code=body.code)) or m.PaymentMethod(
        tenant_id=ctx.id, code=body.code
    )
    row.data = body.model_dump(mode="json", exclude={"code"})
    db.add(row)
    db.flush()
    event(db, request, ctx, row, "payment_method_saved")
    db.commit()
    return {"id": row.id}


@router.get("/pos/settings")
def settings(db: DB, ctx=authorize("pos.settings.manage")):
    return financial_policy(db, ctx.id)


@router.put("/pos/settings")
def update_settings(body: s.Policy, db: DB, request: Request, ctx=authorize("pos.settings.manage")):
    all_branches(ctx)
    row = policy(db, ctx.id, "finance") or o.Policy(tenant_id=ctx.id, name="finance")
    row.data = body.model_dump(mode="json")
    db.add(row)
    db.flush()
    event(db, request, ctx, row, "policy_updated")
    db.commit()
    return body


def sale_receipt(db, ctx, identifier):
    row = find(db, ctx, m.Sale, identifier)
    return required(db.scalar(scoped(ctx, m.Receipt).filter_by(sale_id=row.id, kind="VTA")))


@router.get("/sales/{identifier}/receipt")
def get_receipt(identifier: UUID, db: DB, ctx=authorize("receipts.view")):
    return sale_receipt(db, ctx, identifier)


@router.get("/sales/{identifier}/receipt/pdf")
def receipt_pdf(identifier: UUID, db: DB, ctx=authorize("receipts.print")):
    row = sale_receipt(db, ctx, identifier)
    data = row.snapshot
    return pdf(
        [
            "Comprobante interno no fiscal",
            row.code,
            data["business"],
            *(["NIT " + data["nit"]] if data.get("nit") else []),
            data["branch"],
            data["address"],
            data["phone"],
            data["customer"],
            data["cashier"],
            data["issued_at"],
            *(
                f"{line['quantity']} × {line['name']}  {money(line['total_minor'])}"
                for line in data["lines"]
            ),
            f"Total {data['currency']} {money(data['total_minor'])}",
            f"Descuentos {money(data['discount_minor'])}",
            f"Anticipo {money(data['deposit_minor'])}",
            f"Propina {money(data['tip_minor'])}",
            *(
                f"{payment['method']} {money(payment['amount_minor'])} · Vuelto {money(payment['change_minor'])}"
                for payment in data["payments"]
                if payment["status"] == "CONFIRMED"
            ),
            data["thanks"],
        ],
        row.code,
        letter=True,
    )


@router.post("/sales/{identifier}/receipt/reprint")
def reprint(identifier: UUID, db: DB, request: Request, ctx=authorize("receipts.reprint")):
    row = sale_receipt(db, ctx, identifier)
    event(db, request, ctx, row, "receipt_reprinted")
    db.commit()
    return row


@router.get("/sales/{identifier}/receipts")
def receipts(identifier: UUID, db: DB, ctx=authorize("receipts.view")):
    row = find(db, ctx, m.Sale, identifier)
    return list(
        db.scalars(
            scoped(ctx, m.Receipt)
            .filter_by(sale_id=row.id)
            .order_by(m.Receipt.created_at, m.Receipt.id)
        )
    )
