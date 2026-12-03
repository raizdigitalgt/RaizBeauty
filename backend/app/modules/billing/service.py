from fastapi import HTTPException
from sqlalchemy import func, select

from app.database.base import utcnow
from app.modules.billing.models import BillingDocument, Payment, Refund
from app.modules.commercial.models import Subscription
from app.modules.commercial.service import MONTHS, add_months, model_view, renew_paid
from app.modules.settings.models import PlatformSettings
from app.shared.api import required
from app.shared.files import store_file


def next_number(db):
    # SQLite serializes write requests. The settings-row lock also supports a future PostgreSQL engine.
    row = db.scalar(
        select(PlatformSettings).where(PlatformSettings.key == "billing_sequence").with_for_update()
    )
    if row is None:
        row = PlatformSettings(key="billing_sequence", value={"number": 0})
        db.add(row)
    value = row.value["number"] + 1
    row.value = {"number": value}
    return value


def issue(db, row, *, body=None):
    renewal = body is None
    if renewal and row.state in {"CANCELLED", "SUSPENDED"}:
        raise HTTPException(409, "La suscripción no admite renovación.")
    starts = row.period_end if renewal else body.starts_at or row.period_start
    ends = (
        add_months(starts, MONTHS[row.cycle], row.anchor_day)
        if renewal
        else body.ends_at or row.period_end
    )
    existing = db.scalar(
        select(BillingDocument).where(
            BillingDocument.subscription_id == row.id,
            BillingDocument.period_start == starts,
            BillingDocument.state != "VOIDED",
        )
    )
    if existing:
        if renewal and existing.renewal:
            return existing
        raise HTTPException(409, "Ya existe un documento para ese período.")
    items = [
        {
            "concept": "Renovación SaaS" if renewal else "Suscripción SaaS",
            "amount_minor": row.price_minor,
        }
    ]
    if not renewal and body.items:
        items = [line.model_dump() for line in body.items]
    subtotal = sum(item["amount_minor"] for item in items)
    discount, tax = (0, 0) if renewal else (body.discount_minor, body.tax_minor)
    total = subtotal - discount + tax
    if ends <= starts or discount > subtotal or total <= 0:
        raise HTTPException(422, "Revisa las fechas, el descuento y el total del documento.")
    draft = not renewal and body.draft
    document = BillingDocument(
        tenant_id=row.tenant_id,
        subscription_id=row.id,
        version_id=row.version_id,
        number=next_number(db),
        period_start=starts,
        period_end=ends,
        due_at=starts if renewal else body.due_at or ends,
        items=items,
        currency=row.currency,
        subtotal_minor=subtotal,
        discount_minor=discount,
        tax_minor=tax,
        total_minor=total,
        renewal=renewal,
        state="DRAFT" if draft else "ISSUED",
        issued_at=None if draft else utcnow(),
    )
    db.add(document)
    db.flush()
    return document


def refund_total(db, payment_id):
    return db.scalar(
        select(func.coalesce(func.sum(Refund.amount_minor), 0)).where(
            Refund.payment_id == payment_id
        )
    )


def paid_amount(db, document):
    paid = db.scalar(
        select(func.coalesce(func.sum(Payment.amount_minor), 0)).where(
            Payment.document_id == document.id,
            Payment.state.in_(["CONFIRMED", "REFUNDED"]),
        )
    )
    returned = db.scalar(
        select(func.coalesce(func.sum(Refund.amount_minor), 0))
        .join(
            Payment,
            Refund.payment_id == Payment.id,
        )
        .where(Payment.document_id == document.id, Payment.state.in_(["CONFIRMED", "REFUNDED"]))
    )
    return paid - returned


def doc_state(row, paid, now):
    if row.state in {"DRAFT", "VOIDED"}:
        return row.state
    if paid >= row.total_minor:
        return "PAID"
    if paid:
        return "PARTIALLY_PAID"
    return "OVERDUE" if row.due_at <= now else "ISSUED"


def document_view(db, row):
    paid = paid_amount(db, row)
    state = doc_state(row, paid, utcnow())
    return {
        **model_view(row),
        "state": state,
        "number_label": f"RB-{row.number:07d}",
        "paid_minor": paid,
        "balance_minor": 0 if state in {"DRAFT", "VOIDED"} else row.total_minor - paid,
    }


def create_payment(db, document, data, actor):
    config = db.scalar(select(PlatformSettings).where(PlatformSettings.key == "commercial"))
    if config and data.method not in config.value["payment_methods"]:
        raise HTTPException(409, "El método de pago está deshabilitado.")
    if document.state in {"DRAFT", "VOIDED"}:
        raise HTTPException(409, "El documento no admite pagos.")
    if data.amount_minor > document_view(db, document)["balance_minor"]:
        raise HTTPException(409, "El importe supera el saldo pendiente del documento.")
    paid_at = data.paid_at or utcnow()
    if paid_at > utcnow():
        raise HTTPException(422, "La fecha de pago no puede estar en el futuro.")
    row = Payment(
        tenant_id=document.tenant_id,
        document_id=document.id,
        actor_id=actor,
        currency=document.currency,
        state="PENDING",
        paid_at=paid_at,
        attachment_id=store_file(db, document.tenant_id, data.attachment, "payments")
        if data.attachment
        else None,
        **data.model_dump(exclude={"document_id", "paid_at", "attachment"}),
    )
    db.add(row)
    db.flush()
    return row


def confirm_payment(db, payment, document, actor):
    if payment.state == "CONFIRMED":
        return False
    if payment.state != "PENDING" or document.state in {"DRAFT", "VOIDED"}:
        raise HTTPException(409, "No se puede confirmar este pago.")
    if payment.amount_minor > document.total_minor - paid_amount(db, document):
        raise HTTPException(409, "La confirmación superaría el saldo del documento.")
    payment.state, payment.confirmed_at = "CONFIRMED", utcnow()
    db.flush()
    if (
        document.renewal
        and not document.applied_at
        and paid_amount(db, document) == document.total_minor
    ):
        row = required(db.get(Subscription, document.subscription_id))
        if renew_paid(
            db, row, document.period_start, document.period_end, document.version_id, actor
        ):
            document.applied_at = utcnow()
    return True
