from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select

from app.database.base import utcnow
from app.dependencies.access import DB, require_platform, require_tenant
from app.modules.audit.service import audit
from app.modules.billing.models import BillingDocument, Payment, Refund
from app.modules.billing.schemas import Issue, PaymentInput, Proof, RefundInput
from app.modules.billing.service import (
    confirm_payment,
    create_payment,
    document_view,
    issue,
    paid_amount,
    refund_total,
)
from app.modules.commercial.models import Subscription
from app.modules.commercial.schemas import Transition
from app.modules.commercial.service import locked_tenant, model_view
from app.modules.communications.service import queue_tenant
from app.modules.notifications.service import notify_owners
from app.modules.settings.models import PlatformSettings
from app.shared.api import Page, required
from app.shared.documents import csv_export, money, pdf
from app.shared.files import delete_file, download_file

platform = APIRouter(prefix="/platform", tags=["Cobros SaaS"])
tenant = APIRouter(prefix="/tenant", tags=["Cobros del negocio"])
Pagination = Annotated[Page, Depends()]


def document_record(db, query):
    row = required(db.scalar(query))
    locked_tenant(db, row.tenant_id)
    db.refresh(row)
    return row


def payment_and_document(db, identifier):
    row = required(db.get(Payment, str(identifier)))
    document = document_record(
        db, select(BillingDocument).where(BillingDocument.id == row.document_id)
    )
    db.refresh(row)
    return row, document


def payment_view(db, row):
    return {**model_view(row), "refunded_minor": refund_total(db, row.id)}


def save(db, request, actor, action, entity, row, details=None):
    audit(
        db,
        request,
        action,
        entity,
        actor=actor,
        tenant=row.tenant_id,
        record=row.id,
        details=details,
    )
    db.commit()


def document_pdf(db, row):
    data = document_view(db, row)
    return pdf(
        [
            *document_brand(db, "DOCUMENTO INTERNO DE COBRO"),
            data["number_label"],
            f"Vence {row.due_at.date()}  |  {data['state']}",
            *[
                item["concept"] + "  " + row.currency + " " + money(item["amount_minor"])
                for item in row.items
            ],
            f"Subtotal {money(row.subtotal_minor)} · Descuento {money(row.discount_minor)} · Impuesto {money(row.tax_minor)}",
            f"Total {row.currency} {money(row.total_minor)} · Pagado {money(data['paid_minor'])} · Saldo {money(data['balance_minor'])}",
        ],
        data["number_label"],
    )


def document_brand(db, kind):
    row = db.scalar(select(PlatformSettings).where(PlatformSettings.key == "general"))
    company = row.value if row else {}
    title = company.get("platform_name", "Raíz Beauty")
    contact = " · ".join(
        filter(
            None,
            (
                company.get("commercial_name"),
                company.get("support_email"),
                company.get("support_phone"),
            ),
        )
    )
    return [f"{title}  |  {kind}  |  Sin validez fiscal", *([contact] if contact else [])]


def payment_pdf(db, row):
    if row.state != "CONFIRMED":
        raise HTTPException(409, "El pago no tiene un comprobante vigente.")
    return pdf(
        [
            *document_brand(db, "COMPROBANTE INTERNO"),
            f"Referencia {row.reference}",
            row.concept,
            f"Fecha {row.paid_at.date()}",
            f"Total {row.currency} {money(row.amount_minor)}",
        ],
        "pago-" + row.id,
    )


@platform.get("/billing")
def documents(
    db: DB,
    page: Pagination,
    tenant_id: UUID | None = None,
    _account=require_platform("platform.billing.view"),
):
    query = select(BillingDocument).order_by(BillingDocument.number.desc())
    if tenant_id:
        query = query.where(BillingDocument.tenant_id == str(tenant_id))
    return page.run(db, query, lambda row: document_view(db, row))


@platform.post("/billing", status_code=201)
def add_document(
    body: Issue, db: DB, request: Request, account=require_platform("platform.billing.manage")
):
    row = required(db.get(Subscription, str(body.subscription_id)))
    locked_tenant(db, row.tenant_id)
    db.refresh(row)
    document = issue(db, row, body=body)
    save(db, request, account.user.id, "platform.billing_created", "billing_document", document)
    return document_view(db, document)


@platform.get("/billing/{identifier}")
def get_document(identifier: UUID, db: DB, _account=require_platform("platform.billing.view")):
    return document_view(db, required(db.get(BillingDocument, str(identifier))))


@platform.get("/billing/{identifier}/pdf")
def get_pdf(identifier: UUID, db: DB, _account=require_platform("platform.billing.view")):
    return document_pdf(db, required(db.get(BillingDocument, str(identifier))))


@platform.post("/billing/{identifier}/issue")
def publish_document(
    identifier: UUID, db: DB, request: Request, account=require_platform("platform.billing.manage")
):
    row = document_record(db, select(BillingDocument).where(BillingDocument.id == str(identifier)))
    if row.state != "DRAFT":
        raise HTTPException(409, "Solo puedes emitir documentos en borrador.")
    row.state, row.issued_at = "ISSUED", utcnow()
    save(db, request, account.user.id, "platform.billing_issued", "billing_document", row)
    return document_view(db, row)


@platform.post("/billing/{identifier}/void")
def void_document(
    identifier: UUID,
    body: Transition,
    db: DB,
    request: Request,
    account=require_platform("platform.billing.manage"),
):
    row = document_record(db, select(BillingDocument).where(BillingDocument.id == str(identifier)))
    if row.applied_at or paid_amount(db, row):
        raise HTTPException(409, "Resuelve los pagos y la renovación antes de anular el documento.")
    row.state = "VOIDED"
    save(
        db,
        request,
        account.user.id,
        "platform.billing_voided",
        "billing_document",
        row,
        {"reason": body.reason},
    )
    return document_view(db, row)


@platform.get("/payments")
def payments(
    db: DB,
    page: Pagination,
    tenant_id: UUID | None = None,
    _account=require_platform("platform.payments.view"),
):
    query = select(Payment).order_by(Payment.created_at.desc())
    if tenant_id:
        query = query.where(Payment.tenant_id == str(tenant_id))
    return page.run(db, query, lambda row: payment_view(db, row))


@platform.post("/payments", status_code=201)
def record_payment(
    body: PaymentInput,
    db: DB,
    request: Request,
    account=require_platform("platform.payments.create"),
):
    document = document_record(
        db, select(BillingDocument).where(BillingDocument.id == str(body.document_id))
    )
    row = create_payment(db, document, body, account.user.id)
    save(db, request, account.user.id, "platform.payment_recorded", "payment", row)
    return payment_view(db, row)


@platform.post("/payments/{identifier}/confirm")
def confirm(
    identifier: UUID,
    db: DB,
    request: Request,
    account=require_platform("platform.payments.confirm"),
):
    row, document = payment_and_document(db, identifier)
    if confirm_payment(db, row, document, account.user.id):
        queue_tenant(
            db,
            row.tenant_id,
            "payment_confirmed",
            row.id,
            values={
                "monto": f"{row.amount_minor // 100}.{row.amount_minor % 100:02d}",
                "moneda": document.currency,
                "comprobante": f"RB-{document.number:07d}",
            },
        )
        notify_owners(
            db,
            row.tenant_id,
            "Pago confirmado",
            f"Se confirmó el pago del documento RB-{document.number:07d}.",
            "FINANCIAL",
            "/app/suscripcion",
        )
        if document.applied_at:
            audit(
                db,
                request,
                "platform.renewal_applied",
                "billing_document",
                actor=account.user.id,
                tenant=row.tenant_id,
                record=document.id,
            )
        save(db, request, account.user.id, "platform.payment_confirmed", "payment", row)
    return payment_view(db, row)


@platform.post("/payments/{identifier}/reject")
def reject(
    identifier: UUID,
    body: Transition,
    db: DB,
    request: Request,
    account=require_platform("platform.payments.confirm"),
):
    row, document = payment_and_document(db, identifier)
    if row.state != "PENDING":
        raise HTTPException(409, "Solo puedes rechazar un pago pendiente.")
    row.state = "REJECTED"
    queue_tenant(
        db,
        row.tenant_id,
        "payment_rejected",
        row.id,
        values={"comprobante": f"RB-{document.number:07d}"},
    )
    notify_owners(
        db,
        row.tenant_id,
        "Pago rechazado",
        "Consulta el comprobante en tu suscripción.",
        "FINANCIAL",
        "/app/suscripcion",
    )
    save(
        db,
        request,
        account.user.id,
        "platform.payment_rejected",
        "payment",
        row,
        {"reason": body.reason},
    )
    return payment_view(db, row)


@platform.post("/payments/{identifier}/void")
def void_payment(
    identifier: UUID,
    body: Transition,
    db: DB,
    request: Request,
    account=require_platform("platform.payments.void"),
):
    row, _document = payment_and_document(db, identifier)
    if row.state not in {"PENDING", "CONFIRMED"} or refund_total(db, row.id):
        raise HTTPException(409, "Este pago no se puede anular.")
    row.state = "VOIDED"
    save(
        db,
        request,
        account.user.id,
        "platform.payment_voided",
        "payment",
        row,
        {"reason": body.reason},
    )
    return payment_view(db, row)


@platform.post("/payments/{identifier}/refund")
def refund(
    identifier: UUID,
    body: RefundInput,
    db: DB,
    request: Request,
    account=require_platform("platform.payments.refund"),
):
    row, _document = payment_and_document(db, identifier)
    previous = db.scalar(
        select(Refund).where(Refund.payment_id == row.id, Refund.reference == body.reference)
    )
    if previous:
        if previous.amount_minor != body.amount_minor:
            raise HTTPException(409, "La referencia ya corresponde a otra devolución.")
        return payment_view(db, row)
    remaining = row.amount_minor - refund_total(db, row.id)
    if row.state != "CONFIRMED" or body.amount_minor > remaining:
        raise HTTPException(409, "El importe supera el saldo reembolsable.")
    db.add(
        Refund(
            tenant_id=row.tenant_id,
            payment_id=row.id,
            actor_id=account.user.id,
            **body.model_dump(),
        )
    )
    if body.amount_minor == remaining:
        row.state = "REFUNDED"
    save(
        db,
        request,
        account.user.id,
        "platform.payment_refunded",
        "payment",
        row,
        {"amount_minor": body.amount_minor},
    )
    return payment_view(db, row)


@platform.get("/payments/{identifier}/attachment")
def platform_attachment(
    identifier: UUID, db: DB, _account=require_platform("platform.payments.view")
):
    row = required(db.get(Payment, str(identifier)))
    return download_file(db, row.tenant_id, row.attachment_id)


@platform.delete("/payments/{identifier}/attachment")
def remove_payment_attachment(
    identifier: UUID, db: DB, request: Request, account=require_platform("platform.payments.void")
):
    row, _document = payment_and_document(db, identifier)
    if row.state not in {"REJECTED", "VOIDED"}:
        raise HTTPException(409, "Solo puedes eliminar adjuntos de pagos rechazados o anulados.")
    attachment_id = required(row.attachment_id)
    row.attachment_id = None
    db.flush()
    delete_file(db, row.tenant_id, attachment_id)
    save(db, request, account.user.id, "platform.payment_attachment_removed", "payment", row)
    return {"removed": True}


@platform.get("/payments/{identifier}/pdf")
def platform_receipt(identifier: UUID, db: DB, _account=require_platform("platform.payments.view")):
    return payment_pdf(db, required(db.get(Payment, str(identifier))))


@tenant.get("/billing")
def tenant_documents(db: DB, page: Pagination, context=require_tenant("tenant.billing.view")):
    return page.run(
        db,
        context.query(BillingDocument)
        .where(BillingDocument.state != "DRAFT")
        .order_by(BillingDocument.number.desc()),
        lambda row: document_view(db, row),
    )


@tenant.get("/billing/{identifier}/pdf")
def own_pdf(identifier: UUID, db: DB, context=require_tenant("tenant.billing.view")):
    return document_pdf(
        db,
        required(
            db.scalar(
                context.query(BillingDocument).where(
                    BillingDocument.id == str(identifier), BillingDocument.state != "DRAFT"
                )
            )
        ),
    )


@tenant.get("/billing-export")
def own_export(db: DB, context=require_tenant("tenant.billing.view")):
    rows = []
    for item in db.scalars(
        context.query(BillingDocument)
        .where(BillingDocument.state != "DRAFT")
        .order_by(BillingDocument.number)
    ):
        entry = document_view(db, item)
        rows.append(
            [
                entry["number_label"],
                item.currency,
                item.total_minor,
                entry["paid_minor"],
                entry["balance_minor"],
                entry["state"],
            ]
        )
    return csv_export(
        ["Documento", "Moneda", "Total menor", "Pagado menor", "Saldo menor", "Estado"],
        rows,
        "cobros-del-negocio",
    )


@tenant.get("/payments")
def own_payments(db: DB, page: Pagination, context=require_tenant("tenant.payments.view")):
    return page.run(
        db,
        context.query(Payment).order_by(Payment.created_at.desc()),
        lambda row: {
            **model_view(row, "notes", "actor_id", "attachment_id"),
            "has_attachment": bool(row.attachment_id),
        },
    )


@tenant.get("/payments/{identifier}/pdf")
def own_receipt(identifier: UUID, db: DB, context=require_tenant("tenant.payments.view")):
    return payment_pdf(
        db, required(db.scalar(context.query(Payment).where(Payment.id == str(identifier))))
    )


@tenant.get("/payments/{identifier}/attachment")
def own_payment_attachment(
    identifier: UUID, db: DB, context=require_tenant("tenant.payments.view")
):
    row = required(db.scalar(context.query(Payment).where(Payment.id == str(identifier))))
    return download_file(db, context.id, row.attachment_id)


@tenant.post("/payments/submit-proof", status_code=201)
def submit_proof(
    body: Proof, db: DB, request: Request, context=require_tenant("tenant.payments.submit_proof")
):
    document = required(
        db.scalar(context.query(BillingDocument).where(BillingDocument.id == str(body.document_id)))
    )
    data = PaymentInput(
        **body.model_dump(), concept="Comprobante de transferencia", method="TRANSFER"
    )
    actor = context.identity.user.id
    row = create_payment(db, document, data, actor)
    save(db, request, actor, "tenant.payment_proof_submitted", "payment", row)
    return {"id": row.id, "state": row.state}
