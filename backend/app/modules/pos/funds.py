from uuid import UUID

from fastapi import Request
from sqlalchemy import func, select

from app.dependencies.access import DB
from app.modules.appointments import models as a
from app.modules.operations.service import authorize, require
from app.modules.pos import models as m
from app.modules.pos import schemas as s
from app.modules.pos.approvals import consume
from app.modules.pos.checkout import version
from app.modules.pos.router import Key, execute, router
from app.modules.pos.service import (
    attach_financial_proof,
    balance,
    deposit_allocated,
    event,
    fail,
    find,
    live_session,
    movement,
    recognized_deposit,
    remaining_deposit,
)
from app.shared.api import required
from app.shared.files import download_file

PAYMENT_CHANGES = {"PAYMENT_REVERSE", "PAYMENT_REASSIGN"}


def correction_details(db, ctx, sale, body):
    target = None
    identifier = str(body.source_id)
    if body.kind != "PAYMENT_REASSIGN" and (body.target_sale_id or body.target_version):
        fail("El destino corresponde únicamente a una reasignación.", 422)
    if body.cash_session_id and body.kind != "DEPOSIT_RETURN":
        fail("La caja corresponde únicamente a una devolución de anticipo.", 422)
    if body.kind not in {"PAYMENT_DOCUMENT", "DEPOSIT_RETURN"} and (
        body.reference is not None or body.attachment
    ):
        fail("Los campos documentales requieren una corrección documental.", 422)
    if body.kind == "DEPOSIT_RELEASE":
        require(db, ctx, "sales.deposits.reconcile")
        source = required(
            db.scalar(select(m.DepositApplication).filter_by(id=identifier, sale_id=sale.id))
        )
        prior = db.scalar(
            select(func.coalesce(func.sum(m.FundCorrection.amount_minor), 0)).filter_by(
                application_id=source.id
            )
        )
        limit = source.amount_minor - prior
    elif body.kind in {"DEPOSIT_RECONCILIATION", "DEPOSIT_RETURN"}:
        require(db, ctx, "sales.deposits.reconcile")
        source = required(
            db.scalar(select(m.DepositRecognition).filter_by(id=identifier, tenant_id=ctx.id))
        )
        deposit = required(
            db.scalar(
                select(a.Deposit).filter_by(
                    id=source.deposit_id,
                    appointment_id=sale.appointment_id,
                    tenant_id=ctx.id,
                    status="CONFIRMED",
                )
            )
        )
        available = remaining_deposit(db, deposit)
        limit = (
            available
            if body.kind == "DEPOSIT_RETURN"
            else recognized_deposit(db, deposit) - deposit_allocated(db, deposit)
        )
        if body.kind == "DEPOSIT_RETURN":
            require(db, ctx, "sales.refund")
            if deposit.method == "CASH":
                live_session(db, ctx, sale.branch_id, body.cash_session_id, sale.currency)
            elif body.cash_session_id or not body.reference:
                fail("Registra la referencia externa para una devolución electrónica.", 422)
    else:
        source = required(
            db.scalar(
                select(m.Payment).filter_by(id=identifier, sale_id=sale.id, status="CONFIRMED")
            )
        )
        prior = db.scalar(
            select(func.coalesce(func.sum(m.FundCorrection.amount_minor), 0)).where(
                m.FundCorrection.payment_id == source.id, m.FundCorrection.kind.in_(PAYMENT_CHANGES)
            )
        )
        limit = source.amount_minor - prior
        if body.kind == "PAYMENT_DOCUMENT":
            if body.amount_minor or (body.reference is None and not body.attachment):
                fail("Indica una referencia o adjunto sin cambiar importes.", 422)
        elif source.session_id:
            fail("El efectivo requiere una devolución o compensación de caja.")
    if body.kind != "PAYMENT_DOCUMENT" and not 0 < body.amount_minor <= limit:
        fail("La corrección excede los fondos elegibles.", 422)
    if body.kind in PAYMENT_CHANGES | {"DEPOSIT_RELEASE"} and (
        sale.status not in {"PARTIALLY_PAID", "CREDIT"} or sale.tip_minor or sale.refunded_minor
    ):
        fail("La cuenta tiene dependencias financieras incompatibles.")
    if body.kind in PAYMENT_CHANGES and body.amount_minor > sale.paid_minor:
        fail("El importe supera el total asignado a esta cuenta.")
    if body.kind == "DEPOSIT_RELEASE" and body.amount_minor > sale.deposit_minor:
        fail("El importe supera el anticipo asignado a esta cuenta.")
    if body.kind == "PAYMENT_REASSIGN":
        if not body.target_sale_id or not body.target_version:
            fail("Selecciona una cuenta de destino y su versión.", 422)
        target = find(db, ctx, m.Sale, body.target_sale_id)
        if (
            target.id == sale.id
            or target.branch_id != sale.branch_id
            or target.currency != sale.currency
            or not sale.customer_id
            or sale.customer_id != target.customer_id
            or target.status not in {"CREDIT", "PARTIALLY_PAID"}
            or target.version != body.target_version
        ):
            fail("La cuenta de destino no es compatible o cambió de versión.")
        held = db.scalar(
            select(func.coalesce(func.sum(m.Payment.amount_minor), 0)).filter_by(
                sale_id=target.id, status="PENDING"
            )
        )
        if body.amount_minor >= balance(db, target) - held:
            fail("La reasignación debe dejar saldo suficiente en el destino.")
    return (
        source,
        target,
        {
            "source_id": source.id,
            "target_sale_id": target.id if target else None,
            "amount_minor": body.amount_minor,
            "currency": sale.currency,
            "kind": body.kind,
            "reason": body.reason,
            "reference": body.reference,
            "original_reference": source.reference if isinstance(source, m.Payment) else None,
            "has_attachment": bool(body.attachment),
        },
    )


@router.post("/sales/{identifier}/fund-corrections", status_code=201)
def correct_funds(
    identifier: UUID,
    body: s.FundCorrection,
    db: DB,
    request: Request,
    key: Key,
    ctx=authorize("sales.payments.confirm"),
):
    sale = find(db, ctx, m.Sale, identifier)

    return execute(
        db,
        ctx,
        "fund_correction",
        key,
        body,
        lambda: apply_correction(db, ctx, sale, body, request),
        sale.id,
    )


def apply_correction(db, ctx, sale, body, request):
    version(sale, body.version)
    source, target, summary = correction_details(db, ctx, sale, body)
    approval = consume(db, ctx, sale, "FUND_CORRECTION", body, mandatory=True)
    if approval.description != summary:
        fail("La corrección cambió desde la aprobación.")
    row = m.FundCorrection(
        sale_id=sale.id,
        target_sale_id=target.id if target else None,
        approval_id=approval.id,
        payment_id=source.id if isinstance(source, m.Payment) else None,
        application_id=source.id if isinstance(source, m.DepositApplication) else None,
        recognition_id=source.id if isinstance(source, m.DepositRecognition) else None,
        kind=body.kind,
        amount_minor=body.amount_minor,
        snapshot={
            **summary,
            "version": body.version,
        },
    )
    db.add(row)
    db.flush()
    if body.kind in PAYMENT_CHANGES:
        sale.paid_minor -= body.amount_minor
    if target:
        target.paid_minor += body.amount_minor
        target.version += 1
    if body.kind == "DEPOSIT_RELEASE":
        sale.deposit_minor -= body.amount_minor
    if body.kind == "DEPOSIT_RETURN" and body.cash_session_id:
        drawer = live_session(db, ctx, sale.branch_id, body.cash_session_id, sale.currency)
        movement(db, ctx, drawer, "DEPOSIT_RETURN", -body.amount_minor, row.id)
    attach_financial_proof(db, ctx, "CORRECTION", row.id, body.attachment)
    sale.version += 1
    event(
        db,
        request,
        ctx,
        sale,
        "fund_corrected",
        correction_id=row.id,
        approval_id=approval.id,
        **summary,
    )
    return {"id": row.id, **row.snapshot}


@router.get("/sales/{identifier}/fund-corrections")
def corrections(identifier: UUID, db: DB, ctx=authorize("sales.payments.confirm")):
    sale = find(db, ctx, m.Sale, identifier)
    return [
        {"id": row.id, "approval_id": row.approval_id, "created_at": row.created_at, **row.snapshot}
        for row in db.scalars(
            select(m.FundCorrection)
            .where(
                (m.FundCorrection.sale_id == sale.id) | (m.FundCorrection.target_sale_id == sale.id)
            )
            .order_by(m.FundCorrection.created_at, m.FundCorrection.id)
        )
    ]


@router.get("/sales/{identifier}/fund-corrections/{correction_id}/attachment")
def correction_attachment(
    identifier: UUID, correction_id: UUID, db: DB, ctx=authorize("sales.payments.confirm")
):
    sale = find(db, ctx, m.Sale, identifier)
    row = required(
        db.scalar(select(m.FundCorrection).filter_by(id=str(correction_id), sale_id=sale.id))
    )
    proof = required(
        db.scalar(ctx.query(m.FinancialAttachment).filter_by(kind="CORRECTION", source_id=row.id))
    )
    return download_file(db, ctx.id, proof.file_id)
