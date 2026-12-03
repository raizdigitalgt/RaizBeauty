from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field
from sqlalchemy import select

from app.dependencies.access import DB, require_platform, require_tenant
from app.modules.audit.service import audit
from app.modules.commercial.models import PlanVersion, Subscription
from app.modules.commercial.service import locked_tenant, model_view, subscription
from app.modules.communications.service import queue_tenant
from app.modules.notifications.service import notify_owners
from app.modules.roles.policy import platform_roles, role_permissions
from app.modules.support.models import Ticket, TicketEvent, TicketMessage
from app.modules.tenants.models import Tenant
from app.modules.users.models import User
from app.shared.api import Input, Page, required
from app.shared.files import Attachment, delete_file, download_file, store_file

platform = APIRouter(prefix="/platform/support/tickets", tags=["Soporte"])
tenant = APIRouter(prefix="/tenant/support/tickets", tags=["Soporte del negocio"])
Pagination = Annotated[Page, Depends()]
State = Literal["OPEN", "IN_PROGRESS", "WAITING_CUSTOMER", "RESOLVED", "CLOSED"]
Priority = Literal["LOW", "NORMAL", "HIGH", "URGENT"]
Category = Literal[
    "TECHNICAL", "SUBSCRIPTION", "PAYMENT", "SECURITY", "FEATURE", "TRAINING", "OTHER"
]
TRANSITIONS = {
    "OPEN": {"IN_PROGRESS", "WAITING_CUSTOMER", "RESOLVED", "CLOSED"},
    "IN_PROGRESS": {"OPEN", "WAITING_CUSTOMER", "RESOLVED", "CLOSED"},
    "WAITING_CUSTOMER": {"OPEN", "IN_PROGRESS", "RESOLVED", "CLOSED"},
    "RESOLVED": {"OPEN", "CLOSED"},
    "CLOSED": {"OPEN"},
}


class Reply(Input):
    body: str = Field(min_length=2, max_length=4000)
    attachment: Attachment | None = None


class StaffReply(Reply):
    internal: bool = False


class TicketInput(Reply):
    subject: str = Field(min_length=3, max_length=160)
    category: Category


class TicketUpdate(Input):
    state: State | None = None
    priority: Priority | None = None
    assigned_to: UUID | None = None


class CustomerUpdate(Input):
    state: Literal["OPEN", "CLOSED"]


def add_message(db, row, body, actor, *, staff=False):
    message = TicketMessage(
        tenant_id=row.tenant_id,
        ticket_id=row.id,
        actor_id=actor,
        body=body.body,
        internal=getattr(body, "internal", False),
        platform=staff,
        attachment_id=store_file(db, row.tenant_id, body.attachment, "support")
        if body.attachment
        else None,
    )
    db.add(message)
    db.flush()
    return message


def change_state(db, row, state, actor):
    if state == row.state:
        return
    if state not in TRANSITIONS[row.state]:
        raise HTTPException(409, "La transición de soporte no está permitida.")
    entry = TicketEvent(
        tenant_id=row.tenant_id,
        ticket_id=row.id,
        actor_id=actor,
        previous=row.state,
        state=state,
    )
    db.add(entry)
    row.state = state
    if state == "RESOLVED":
        db.flush()
        queue_tenant(db, row.tenant_id, "support_resolved", entry.id, user_ids=[row.opened_by])
        notify_owners(db, row.tenant_id, "Ticket resuelto", row.subject, "SUPPORT", "/app/soporte")


def finish(db, request, row, actor, action):
    audit(db, request, action, "support_ticket", actor=actor, tenant=row.tenant_id, record=row.id)
    db.commit()


def ticket_view(db, row, *, detail=False, staff=False, viewer=None):
    payload = model_view(row, *(() if staff else ("opened_by", "assigned_to")))
    if staff:
        payload["business"] = db.get(Tenant, row.tenant_id).name
    if detail:
        query = select(TicketMessage).where(
            TicketMessage.tenant_id == row.tenant_id, TicketMessage.ticket_id == row.id
        )
        if not staff:
            query = query.where(TicketMessage.internal.is_(False))
        messages = list(db.scalars(query.order_by(TicketMessage.created_at, TicketMessage.id)))
        payload["messages"] = [
            {
                **model_view(item, "actor_id"),
                "author": db.get(User, item.actor_id).name,
                "own_attachment": bool(item.attachment_id and item.actor_id == viewer),
            }
            for item in messages
        ]
        if staff:
            payload["history"] = [
                model_view(entry)
                for entry in db.scalars(
                    select(TicketEvent)
                    .where(TicketEvent.ticket_id == row.id, TicketEvent.tenant_id == row.tenant_id)
                    .order_by(TicketEvent.created_at)
                )
            ]
            first = next(
                (message for message in messages if message.platform and not message.internal), None
            )
            payload["first_response_seconds"] = (
                int((first.created_at - row.created_at).total_seconds()) if first else None
            )
    return payload


def get_ticket(db, identifier, context=None, *, lock=False):
    query = context.query(Ticket) if context else select(Ticket)
    row = required(db.scalar(query.where(Ticket.id == str(identifier))))
    if lock and context is None:
        locked_tenant(db, row.tenant_id)
        db.refresh(row)
    return row


@platform.get("")
def list_staff(
    db: DB,
    page: Pagination,
    tenant_id: UUID | None = None,
    plan_id: UUID | None = None,
    state: State | None = None,
    q: Annotated[str, Query(max_length=120)] = "",
    _account=require_platform("platform.support.view"),
):
    query = select(Ticket)
    if tenant_id:
        query = query.where(Ticket.tenant_id == str(tenant_id))
    if plan_id:
        query = query.join(Subscription, Subscription.tenant_id == Ticket.tenant_id).where(
            Subscription.plan_id == str(plan_id)
        )
    if state:
        query = query.where(Ticket.state == state)
    if q:
        query = query.where(Ticket.subject.icontains(q, autoescape=True))
    return page.run(
        db, query.order_by(Ticket.created_at.desc()), lambda row: ticket_view(db, row, staff=True)
    )


@platform.get("/{identifier}")
def detail_staff(identifier: UUID, db: DB, _account=require_platform("platform.support.view")):
    return ticket_view(db, get_ticket(db, identifier), detail=True, staff=True)


@platform.patch("/{identifier}")
def modify(
    identifier: UUID,
    body: TicketUpdate,
    request: Request,
    db: DB,
    account=require_platform("platform.support.manage"),
):
    row = get_ticket(db, identifier, lock=True)
    if "assigned_to" in body.model_fields_set:
        assignee = db.get(User, str(body.assigned_to)) if body.assigned_to else None
        if body.assigned_to and (
            not assignee
            or not assignee.active
            or "platform.support.manage"
            not in role_permissions(
                db, [role.id for role in platform_roles(db, assignee.id)], "PLATFORM"
            )
        ):
            raise HTTPException(422, "Selecciona un agente de soporte autorizado.")
        row.assigned_to = assignee.id if assignee else None
    if body.priority:
        row.priority = body.priority
    if body.state:
        change_state(db, row, body.state, account.user.id)
    finish(db, request, row, account.user.id, "platform.support_updated")
    return ticket_view(db, row, detail=True, staff=True)


@platform.post("/{identifier}/reply", status_code=201)
def staff_reply(
    identifier: UUID,
    body: StaffReply,
    request: Request,
    db: DB,
    account=require_platform("platform.support.manage"),
):
    row = get_ticket(db, identifier, lock=True)
    if row.state == "CLOSED":
        raise HTTPException(409, "Abre el ticket antes de responder.")
    entry = add_message(db, row, body, account.user.id, staff=True)
    if not body.internal:
        queue_tenant(db, row.tenant_id, "support_reply", entry.id, user_ids=[row.opened_by])
        notify_owners(
            db, row.tenant_id, "Respuesta de soporte", row.subject, "SUPPORT", "/app/soporte"
        )
    finish(
        db,
        request,
        row,
        account.user.id,
        "platform.support_note" if body.internal else "platform.support_replied",
    )
    return model_view(entry, "actor_id")


@tenant.get("")
def list_tickets(db: DB, page: Pagination, context=require_tenant("tenant.support.view")):
    return page.run(
        db,
        context.query(Ticket).order_by(Ticket.created_at.desc()),
        lambda row: ticket_view(db, row),
    )


@tenant.post("", status_code=201)
def open_ticket(
    body: TicketInput, request: Request, db: DB, context=require_tenant("tenant.support.create")
):
    contract = subscription(db, context.id)
    priority = (
        "HIGH"
        if contract and db.get(PlanVersion, contract.version_id).support == "PRIORITY"
        else "NORMAL"
    )
    actor = context.identity.user.id
    row = Ticket(
        tenant_id=context.id,
        opened_by=actor,
        subject=body.subject,
        category=body.category,
        state="OPEN",
        priority=priority,
    )
    db.add(row)
    db.flush()
    add_message(db, row, body, actor)
    db.add(TicketEvent(tenant_id=row.tenant_id, ticket_id=row.id, actor_id=actor, state="OPEN"))
    queue_tenant(db, row.tenant_id, "support_created", row.id, user_ids=[actor])
    finish(db, request, row, actor, "tenant.support_created")
    return ticket_view(db, row, detail=True)


@tenant.get("/{identifier}")
def detail_tenant(identifier: UUID, db: DB, context=require_tenant("tenant.support.view")):
    return ticket_view(
        db, get_ticket(db, identifier, context), detail=True, viewer=context.identity.user.id
    )


@tenant.patch("/{identifier}")
def change_own(
    identifier: UUID,
    body: CustomerUpdate,
    request: Request,
    db: DB,
    context=require_tenant("tenant.support.reply"),
):
    row = get_ticket(db, identifier, context)
    actor = context.identity.user.id
    change_state(db, row, body.state, actor)
    finish(db, request, row, actor, "tenant.support_updated")
    return ticket_view(db, row, detail=True)


@tenant.post("/{identifier}/reply", status_code=201)
def customer_reply(
    identifier: UUID,
    body: Reply,
    request: Request,
    db: DB,
    context=require_tenant("tenant.support.reply"),
):
    row = get_ticket(db, identifier, context)
    actor = context.identity.user.id
    if row.state in {"CLOSED", "RESOLVED"}:
        raise HTTPException(409, "Abre el ticket antes de responder.")
    if row.state == "WAITING_CUSTOMER":
        change_state(db, row, "IN_PROGRESS", actor)
    entry = add_message(db, row, body, actor)
    finish(db, request, row, actor, "tenant.support_replied")
    return model_view(entry, "actor_id")


def ticket_message(db, ticket, identifier, staff=False):
    query = select(TicketMessage).where(
        TicketMessage.id == str(identifier),
        TicketMessage.ticket_id == ticket.id,
        TicketMessage.tenant_id == ticket.tenant_id,
    )
    if not staff:
        query = query.where(TicketMessage.internal.is_(False))
    return required(db.scalar(query))


@platform.get("/{identifier}/messages/{message_id}/attachment")
def staff_file(
    identifier: UUID, message_id: UUID, db: DB, _account=require_platform("platform.support.view")
):
    ticket = get_ticket(db, identifier)
    return download_file(
        db, ticket.tenant_id, ticket_message(db, ticket, message_id, staff=True).attachment_id
    )


@tenant.get("/{identifier}/messages/{message_id}/attachment")
def own_file(
    identifier: UUID, message_id: UUID, db: DB, context=require_tenant("tenant.support.view")
):
    ticket = get_ticket(db, identifier, context)
    return download_file(db, ticket.tenant_id, ticket_message(db, ticket, message_id).attachment_id)


def remove_ticket_attachment(db, request, ticket, entry, actor):
    identifier = required(entry.attachment_id)
    entry.attachment_id = None
    db.flush()
    delete_file(db, ticket.tenant_id, identifier)
    finish(db, request, ticket, actor, "support.attachment_removed")
    return {"removed": True}


@platform.delete("/{identifier}/messages/{message_id}/attachment")
def delete_staff_file(
    identifier: UUID,
    message_id: UUID,
    db: DB,
    request: Request,
    account=require_platform("platform.support.manage"),
):
    ticket = get_ticket(db, identifier, lock=True)
    entry = ticket_message(db, ticket, message_id, staff=True)
    return remove_ticket_attachment(db, request, ticket, entry, account.user.id)


@tenant.delete("/{identifier}/messages/{message_id}/attachment")
def delete_own_file(
    identifier: UUID,
    message_id: UUID,
    db: DB,
    request: Request,
    context=require_tenant("tenant.support.reply"),
):
    locked_tenant(db, context.id)
    ticket = get_ticket(db, identifier, context)
    entry = ticket_message(db, ticket, message_id)
    actor = context.identity.user.id
    if entry.actor_id != actor:
        raise HTTPException(403, "Solo puedes eliminar un adjunto que hayas cargado.")
    return remove_ticket_attachment(db, request, ticket, entry, actor)
