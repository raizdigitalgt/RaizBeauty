from sqlalchemy import select

from app.modules.billing.schemas import Issue, PaymentInput
from app.modules.billing.service import confirm_payment, create_payment, issue
from app.modules.commercial.models import Plan
from app.modules.commercial.schemas import Assignment
from app.modules.commercial.service import create_subscription, latest_version, subscription
from app.modules.notifications.service import notify_owners
from app.modules.support.models import Ticket, TicketEvent, TicketMessage
from app.modules.tenants.models import Tenant
from app.modules.users.models import User


def seed_demo_commercial(db):
    for slug, plan_code, trial in [
        ("bella-studio", "EMPRESARIAL", False),
        ("glamour-nails", "BASICO", True),
    ]:
        tenant = db.scalar(select(Tenant).where(Tenant.slug == slug, Tenant.is_demo.is_(True)))
        if not tenant or subscription(db, tenant.id):
            continue
        plan = db.scalar(select(Plan).where(Plan.code == plan_code, Plan.state == "ACTIVE"))
        if not plan:
            continue
        user = db.scalar(select(User).where(User.username == "propietario." + slug))
        if not user:
            continue
        version = latest_version(db, plan.id)
        row = create_subscription(
            db,
            tenant.id,
            Assignment(version_id=version.id, trial=trial, notes="Demostración"),
            user.id,
        )
        if not trial:
            document = issue(db, row, body=Issue(subscription_id=row.id))
            payment = create_payment(
                db,
                document,
                PaymentInput(
                    document_id=document.id,
                    method="TRANSFER",
                    reference="DEMO-BELLA-1",
                    concept="Pago de demostración",
                    amount_minor=document.total_minor,
                ),
                user.id,
            )
            confirm_payment(db, payment, document, user.id)
        notify_owners(
            db,
            tenant.id,
            "Datos de demostración",
            "Tu contrato ficticio está cargado.",
            "COMMERCIAL",
            "/app/suscripcion",
        )
        ticket = Ticket(
            tenant_id=tenant.id,
            opened_by=user.id,
            subject="Consulta de demostración",
            category="TRAINING",
            state="OPEN",
            priority="HIGH" if not trial else "NORMAL",
        )
        db.add(ticket)
        db.flush()
        db.add(
            TicketMessage(
                tenant_id=tenant.id,
                ticket_id=ticket.id,
                actor_id=user.id,
                body="¿Dónde puedo consultar el plan del negocio?",
                platform=False,
                internal=False,
            )
        )
        db.add(
            TicketEvent(tenant_id=tenant.id, ticket_id=ticket.id, actor_id=user.id, state="OPEN")
        )
