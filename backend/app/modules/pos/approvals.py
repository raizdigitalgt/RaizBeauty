from datetime import timedelta
from uuid import UUID

from fastapi import Request
from pydantic import ValidationError
from sqlalchemy import func, select

from app.database.base import utcnow
from app.dependencies.access import DB
from app.modules.appointments.service import fingerprint
from app.modules.operations.service import authorize, get_branch, require
from app.modules.pos import models as m
from app.modules.pos import schemas as s
from app.modules.pos.checkout import OPEN, checkout, finish, refund, version
from app.modules.pos.router import Key, execute, router
from app.modules.pos.service import (
    attach_financial_proof,
    balance,
    cart,
    event,
    fail,
    financial_policy,
    find,
    scoped,
    view_sale,
)
from app.shared.api import required
from app.shared.files import download_file

OPERATIONS = {
    "DISCOUNT": (s.Edit, "sales.discount"),
    "REFUND": (s.Refund, "sales.refund"),
    "VOID": (s.Adjustment, "sales.void"),
    "DUE": (s.DueChange, "receivables.manage"),
    "CREDIT": (s.Checkout, "receivables.manage"),
    "RECEIVABLE_ADJUSTMENT": (s.ReceivableAdjustment, "receivables.manage"),
    "PRICE": (s.PriceChange, "sales.price.request"),
    "FUND_CORRECTION": (s.FundCorrection, "sales.payments.confirm"),
}


def status(row):
    if row.status in {"PENDING", "APPROVED"} and row.expires_at <= utcnow():
        return "EXPIRED"
    return row.status


def view(row):
    return {
        "id": row.id,
        "sale_id": row.sale_id,
        "cash_session_id": row.cash_session_id,
        "finance_entry_id": row.finance_entry_id,
        "branch_id": row.branch_id,
        "operation": row.operation,
        "version": row.version,
        "status": status(row),
        "requester_id": row.requester_id,
        "reviewer_id": row.reviewer_id,
        "description": row.description,
        "created_at": row.created_at,
        "expires_at": row.expires_at,
    }


def digest(body):
    data = body.model_dump(mode="json", exclude={"approval_id"})
    if isinstance(body, s.Edit):
        for line in [
            *data["lines"],
            *(line for pack in data["packages"] for line in pack["selections"]),
        ]:
            if line["line_id"] is None:
                line.pop("line_id")
    return fingerprint(data)


def approval_version(target):
    if isinstance(target, m.CashSession):
        return (target.closing_review or {}).get("version", 0)
    return target.version if isinstance(target, m.Sale) else 1


def target_field(target):
    if isinstance(target, m.CashSession):
        return "cash_session_id"
    return "sale_id" if isinstance(target, m.Sale) else "finance_entry_id"


def new_approval(db, ctx, target, operation, body, description):
    row = m.FinancialApproval(
        tenant_id=ctx.id,
        branch_id=target.branch_id,
        requester_id=ctx.identity.user.id,
        operation=operation,
        fingerprint=digest(body),
        version=approval_version(target),
        description=description,
        expires_at=utcnow() + timedelta(minutes=30),
        **{target_field(target): target.id},
    )
    db.add(row)
    db.flush()
    return row


def consume(db, ctx, target, operation, body, *, mandatory=False):
    if body.approval_id is None:
        if mandatory:
            fail("Esta operación requiere autorización financiera.")
        return None
    row = find(db, ctx, m.FinancialApproval, body.approval_id)
    if (
        status(row) != "APPROVED"
        or getattr(row, target_field(target)) != target.id
        or row.branch_id != target.branch_id
        or row.operation != operation
        or row.requester_id != ctx.identity.user.id
        or row.version != approval_version(target)
        or row.fingerprint != digest(body)
    ):
        fail("La autorización no corresponde a esta operación o dejó de estar vigente.")
    row.status = "CONSUMED"
    return row


def describe(db, ctx, sale, operation, body, request):
    result = {"currency": sale.currency, "amount_minor": sale.total_minor}
    if operation in {"DISCOUNT", "REFUND", "CREDIT"}:
        with db.begin_nested() as preview:
            if operation == "DISCOUNT":
                cart(db, ctx, sale, get_branch(db, ctx, sale.branch_id), body, approved=True)
                result["amount_minor"] = sale.discount_minor
                result["net_minor"] = sale.total_minor
                result["reasons"] = [
                    discount.reason
                    for discount in [body.discount, *(line.discount for line in body.lines)]
                    if discount
                ]
            elif operation == "REFUND":
                previous = sale.refunded_minor
                refund(db, ctx, sale, body, request)
                result["amount_minor"] = sale.refunded_minor - previous
            else:
                result["amount_minor"] = checkout(
                    db, ctx, sale, body, request, approval_preview=True
                )["balance_minor"]
            preview.rollback()
    if hasattr(body, "reason"):
        result["reason"] = body.reason
    if operation == "RECEIVABLE_ADJUSTMENT":
        validate_adjustment(db, sale, body)
        result["amount_minor"] = body.amount_minor
    if operation == "PRICE":
        from app.modules.pos.pricing import price_details

        _, result = price_details(db, sale, body)
    if operation == "FUND_CORRECTION":
        from app.modules.pos.funds import correction_details

        _, _, result = correction_details(db, ctx, sale, body)
    if operation in {"DUE", "CREDIT"}:
        due = body.due_on if operation == "DUE" else body.credit_due
        if not due:
            fail("Especifica una fecha de vencimiento.", 422)
        result["due_on"] = due.isoformat()
    return result


@router.get("/financial-approvals")
def approvals(db: DB, sale_id: UUID | None = None, ctx=authorize("pos.view")):
    query = scoped(ctx, m.FinancialApproval)
    if "tenant.sales.approvals.review" not in ctx.permissions:
        query = query.where(m.FinancialApproval.requester_id == ctx.identity.user.id)
    if sale_id:
        query = query.where(m.FinancialApproval.sale_id == str(sale_id))
    return [
        view(row)
        for row in db.scalars(query.order_by(m.FinancialApproval.created_at.desc()).limit(200))
    ]


@router.post("/financial-approvals/sales/{identifier}", status_code=201)
def request_approval(
    identifier: UUID,
    body: s.ApprovalRequest,
    db: DB,
    request: Request,
    key: Key,
    ctx=authorize("pos.view"),
):
    schema, permission = OPERATIONS[body.operation]
    require(db, ctx, permission)
    sale = find(db, ctx, m.Sale, identifier)
    try:
        proposed = schema.model_validate(body.payload)
    except ValidationError:
        fail("Los datos de la operación no son válidos.", 422)

    def save():
        version(sale, proposed.version)
        summary = describe(db, ctx, sale, body.operation, proposed, request)
        row = new_approval(db, ctx, sale, body.operation, proposed, summary)
        event(db, request, ctx, row, "approval_requested", operation=body.operation)
        return view(row)

    return execute(db, ctx, "financial_approval", key, body, save, sale.id)


@router.post("/financial-approvals/{identifier}/decision")
def decide(
    identifier: UUID,
    body: s.ApprovalDecision,
    db: DB,
    request: Request,
    key: Key,
    ctx=authorize("pos.view"),
):
    row = find(db, ctx, m.FinancialApproval, identifier)
    own = row.requester_id == ctx.identity.user.id
    if body.decision != "CANCELLED":
        require(db, ctx, "sales.approvals.review")
        permission = {
            "DISCOUNT": "sales.discount.approve",
            "PRICE": "sales.price.approve",
            "CASH_CLOSE": "cash_register.difference.approve",
            "COMPENSATION": "finance.compensation.approve",
        }.get(row.operation)
        require(db, ctx, permission or OPERATIONS[row.operation][1])
        if own:
            fail("La solicitud requiere la sesión de otro usuario.", 403)
        if row.operation == "CREDIT":
            roles = financial_policy(db, ctx.id).credit_approval_roles
            if roles and not ctx.roles.intersection(roles):
                fail("Tu rol no puede autorizar excepciones de crédito.", 403)
        if row.operation == "PRICE" and row.description["difference_minor"] < 0:
            require(db, ctx, "sales.discount.approve")
        if row.operation == "FUND_CORRECTION" and row.description["kind"].startswith("DEPOSIT_"):
            require(db, ctx, "sales.deposits.reconcile")
            if row.description["kind"] == "DEPOSIT_RETURN":
                require(db, ctx, "sales.refund")
        if row.operation == "CASH_CLOSE":
            roles = financial_policy(db, ctx.id).cash_approval_roles
            if roles and not ctx.roles.intersection(roles):
                fail("Tu rol no puede aprobar diferencias de caja.", 403)
    elif not own:
        fail("Solo el solicitante puede cancelar la solicitud.", 403)

    def save():
        if status(row) != "PENDING":
            fail("La solicitud dejó de estar pendiente.")
        if row.sale_id:
            target = find(db, ctx, m.Sale, row.sale_id)
        elif row.cash_session_id:
            target = find(db, ctx, m.CashSession, row.cash_session_id)
        else:
            target = find(db, ctx, m.FinanceEntry, row.finance_entry_id)
        if approval_version(target) != row.version:
            fail("La operación cambió desde la solicitud.")
        row.status = body.decision
        row.reviewer_id = None if own else ctx.identity.user.id
        event(db, request, ctx, row, "approval_decided", decision=body.decision, reason=body.reason)
        return view(row)

    return execute(db, ctx, "financial_approval_decision", key, body, save, row.id)


@router.post("/receivables/{identifier}/due-date")
def change_due_date(
    identifier: UUID,
    body: s.DueChange,
    db: DB,
    request: Request,
    key: Key,
    ctx=authorize("receivables.manage"),
):
    sale = find(db, ctx, m.Sale, identifier)

    def save():
        version(sale, body.version)
        if not sale.due_on or sale.status not in OPEN or sale.due_on == body.due_on:
            fail("La cuenta no admite el cambio de vencimiento.")
        consume(db, ctx, sale, "DUE", body, mandatory=True)
        old = sale.due_on
        sale.due_on = body.due_on
        sale.version += 1
        event(
            db,
            request,
            ctx,
            sale,
            "due_changed",
            before=old.isoformat(),
            after=body.due_on.isoformat(),
            reason=body.reason,
        )
        return view_sale(db, sale, detail=True)

    return execute(db, ctx, "receivable_due_change", key, body, save, sale.id)


def validate_adjustment(db, sale, body):
    held = db.scalar(
        select(func.coalesce(func.sum(m.Payment.amount_minor), 0)).filter_by(
            sale_id=sale.id, status="PENDING"
        )
    )
    if (
        not sale.due_on
        or sale.status != "CREDIT"
        or not body.amount_minor
        or balance(db, sale) + body.amount_minor < held
    ):
        fail("El ajuste debe conservar un saldo suficiente para los pagos pendientes.")


@router.post("/receivables/{identifier}/adjustments")
def adjust_receivable(
    identifier: UUID,
    body: s.ReceivableAdjustment,
    db: DB,
    request: Request,
    key: Key,
    ctx=authorize("receivables.manage"),
):
    sale = find(db, ctx, m.Sale, identifier)

    def save():
        version(sale, body.version)
        validate_adjustment(db, sale, body)
        approval = consume(db, ctx, sale, "RECEIVABLE_ADJUSTMENT", body, mandatory=True)
        row = m.ReceivableAdjustment(
            sale_id=sale.id,
            approval_id=approval.id,
            amount_minor=body.amount_minor,
            reason=body.reason,
        )
        db.add(row)
        db.flush()
        attach_financial_proof(db, ctx, "ADJUSTMENT", row.id, body.attachment)
        event(
            db,
            request,
            ctx,
            sale,
            "receivable_adjusted",
            adjustment_id=row.id,
            amount_minor=row.amount_minor,
            reason=row.reason,
        )
        finish(db, ctx, sale, request, earn_commissions=False)
        return view_sale(db, sale, detail=True)

    return execute(db, ctx, "receivable_adjustment", key, body, save, sale.id)


@router.get("/receivables/{identifier}/adjustments/{adjustment_id}/attachment")
def adjustment_attachment(
    identifier: UUID, adjustment_id: UUID, db: DB, ctx=authorize("receivables.view")
):
    sale = find(db, ctx, m.Sale, identifier)
    row = required(
        db.scalar(select(m.ReceivableAdjustment).filter_by(id=str(adjustment_id), sale_id=sale.id))
    )
    proof = required(
        db.scalar(ctx.query(m.FinancialAttachment).filter_by(kind="ADJUSTMENT", source_id=row.id))
    )
    return download_file(db, ctx.id, proof.file_id)
