from datetime import timedelta
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import select

from app.database.base import utcnow
from app.dependencies.access import DB, require_platform, require_tenant
from app.modules.audit.service import audit
from app.modules.billing.models import BillingDocument
from app.modules.billing.service import document_view, issue, paid_amount
from app.modules.commercial.models import (
    ChangeRequest,
    Feature,
    Plan,
    PlanVersion,
    Subscription,
    SubscriptionEvent,
)
from app.modules.commercial.schemas import (
    Decision,
    Extension,
    PlanChange,
    PlanCreate,
    PlanInfo,
    RequestCreate,
    SubscriptionCreate,
    Terms,
    Transition,
)
from app.modules.commercial.service import (
    active_version,
    apply_terms,
    contract,
    create_subscription,
    effective_state,
    event,
    feature_view,
    latest_version,
    locked_tenant,
    model_view,
    publish,
    subscription,
    usage,
    validate_limits,
)
from app.modules.communications.service import queue_tenant
from app.modules.notifications.service import notify_owners
from app.modules.tenants.models import Tenant
from app.shared.api import Page, required
from app.shared.files import tenant_storage

platform = APIRouter(prefix="/platform", tags=["Comercial SaaS"])
tenant = APIRouter(prefix="/tenant/subscription", tags=["Suscripción del negocio"])
Pagination = Annotated[Page, Depends()]


def plan_view(db, row):
    version = latest_version(db, row.id)
    return {
        **model_view(row),
        "current_version": model_view(version) if version else None,
        "businesses": db.query(Subscription).filter(Subscription.plan_id == row.id).count(),
    }


def subscription_view(db, row):
    if row is None:
        return {"state": "UNASSIGNED"}
    remaining = row.period_end - utcnow()
    return {
        **model_view(row),
        "state": effective_state(row, utcnow()),
        "days_remaining": max(
            0, remaining.days + bool(remaining.seconds or remaining.microseconds)
        ),
        "plan_name": db.get(Plan, row.plan_id).name,
        "version": model_view(db.get(PlanVersion, row.version_id)),
        "business": db.get(Tenant, row.tenant_id).name,
    }


def plan_record(db, identifier, lock=False):
    query = select(Plan).where(Plan.id == str(identifier))
    return required(db.scalar(query.with_for_update() if lock else query))


def sub_record(db, identifier):
    row = required(db.scalar(select(Subscription).where(Subscription.id == str(identifier))))
    locked_tenant(db, row.tenant_id)
    db.refresh(row)
    return row


def save_audit(db, request, actor, action, entity, row):
    audit(
        db,
        request,
        action,
        entity,
        actor=actor,
        tenant=getattr(row, "tenant_id", None),
        record=row.id,
    )
    db.commit()


@platform.get("/plans")
def plans(
    db: DB,
    page: Pagination,
    q: Annotated[str, Query(max_length=120)] = "",
    _account=require_platform("platform.plans.view"),
):
    query = select(Plan).order_by(Plan.display_order, Plan.name)
    if q:
        query = query.where(Plan.name.icontains(q, autoescape=True))
    return page.run(db, query, lambda row: plan_view(db, row))


@platform.post("/plans", status_code=201)
def add_plan(
    body: PlanCreate, db: DB, request: Request, account=require_platform("platform.plans.manage")
):
    row = Plan(**body.model_dump(exclude={"terms"}))
    db.add(row)
    db.flush()
    publish(db, row, body.terms, account.user.id)
    save_audit(db, request, account.user.id, "platform.plan_created", "plan", row)
    return plan_view(db, row)


@platform.get("/plans/{identifier}")
def plan(identifier: UUID, db: DB, _account=require_platform("platform.plans.view")):
    return plan_view(db, plan_record(db, identifier))


@platform.patch("/plans/{identifier}")
def edit(
    identifier: UUID,
    body: PlanInfo,
    db: DB,
    request: Request,
    account=require_platform("platform.plans.manage"),
):
    row = plan_record(db, identifier, True)
    if row.state == "ARCHIVED":
        raise HTTPException(409, "El plan está archivado.")
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(row, field, value)
    save_audit(db, request, account.user.id, "platform.plan_updated", "plan", row)
    return plan_view(db, row)


@platform.post("/plans/{identifier}/archive")
def archive(
    identifier: UUID, db: DB, request: Request, account=require_platform("platform.plans.manage")
):
    row = plan_record(db, identifier, True)
    row.state = "ARCHIVED"
    save_audit(db, request, account.user.id, "platform.plan_archived", "plan", row)
    return plan_view(db, row)


@platform.get("/plans/{identifier}/versions")
def versions(
    identifier: UUID, db: DB, page: Pagination, _account=require_platform("platform.plans.view")
):
    row = plan_record(db, identifier)
    return page.run(
        db,
        select(PlanVersion)
        .where(PlanVersion.plan_id == row.id)
        .order_by(PlanVersion.number.desc()),
        model_view,
    )


@platform.post("/plans/{identifier}/versions", status_code=201)
def add_version(
    identifier: UUID,
    terms: Terms,
    db: DB,
    request: Request,
    account=require_platform("platform.plans.publish"),
):
    row = plan_record(db, identifier, True)
    if row.state == "ARCHIVED":
        raise HTTPException(409, "El plan está archivado.")
    version = publish(db, row, terms, account.user.id)
    save_audit(
        db, request, account.user.id, "platform.plan_version_published", "plan_version", version
    )
    return model_view(version)


@platform.get("/features")
def features(db: DB, _account=require_platform("platform.plans.view")):
    return [
        model_view(row)
        for row in db.scalars(select(Feature).order_by(Feature.category, Feature.name))
    ]


@platform.get("/subscriptions")
def subscriptions(
    db: DB,
    page: Pagination,
    tenant_id: UUID | None = None,
    _account=require_platform("platform.subscriptions.view"),
):
    query = select(Subscription).order_by(Subscription.period_end)
    if tenant_id:
        query = query.where(Subscription.tenant_id == str(tenant_id))
    return page.run(db, query, lambda row: subscription_view(db, row))


@platform.post("/subscriptions", status_code=201)
def assign(
    body: SubscriptionCreate,
    db: DB,
    request: Request,
    account=require_platform("platform.subscriptions.manage"),
):
    business = locked_tenant(db, body.tenant_id)
    row = create_subscription(db, business.id, body, account.user.id)
    save_audit(db, request, account.user.id, "platform.subscription_created", "subscription", row)
    return subscription_view(db, row)


@platform.get("/subscriptions/{identifier}")
def detail(identifier: UUID, db: DB, _account=require_platform("platform.subscriptions.view")):
    return subscription_view(db, required(db.get(Subscription, str(identifier))))


@platform.get("/subscriptions/{identifier}/history")
def history(
    identifier: UUID,
    db: DB,
    page: Pagination,
    _account=require_platform("platform.subscriptions.view"),
):
    return page.run(
        db,
        select(SubscriptionEvent)
        .where(SubscriptionEvent.subscription_id == str(identifier))
        .order_by(SubscriptionEvent.created_at.desc()),
        model_view,
    )


@platform.post("/subscriptions/{identifier}/renew")
def renewal(
    identifier: UUID, db: DB, request: Request, account=require_platform("platform.billing.manage")
):
    row = sub_record(db, identifier)
    doc = issue(db, row)
    save_audit(db, request, account.user.id, "platform.renewal_document", "billing_document", doc)
    return document_view(db, doc)


def change_plan(db, row, version, cycle, actor, reason):
    validate_limits(db, row.tenant_id, version)
    if row.state in {"CANCELLED", "SUSPENDED"}:
        raise HTTPException(409, "Reactiva la suscripción antes de cambiar de plan.")
    current_bill = db.scalar(
        select(BillingDocument).where(
            BillingDocument.subscription_id == row.id,
            BillingDocument.period_start == row.period_end,
            BillingDocument.renewal.is_(True),
            BillingDocument.applied_at.is_(None),
        )
    )
    if current_bill and (paid_amount(db, current_bill) or current_bill.state != "VOIDED"):
        raise HTTPException(409, "Resuelve el documento de renovación antes de cambiar de plan.")
    before = contract(row)
    apply_terms(row, version, cycle)
    row.grace_end = row.period_end + timedelta(days=version.grace_days)
    event(db, row, "PLAN_CHANGED", actor, before, reason)


@platform.post("/subscriptions/{identifier}/change-plan")
def move(
    identifier: UUID,
    body: PlanChange,
    db: DB,
    request: Request,
    account=require_platform("platform.subscriptions.manage"),
):
    row = sub_record(db, identifier)
    version = active_version(db, body.version_id, body.cycle)
    validate_limits(db, row.tenant_id, version)
    if body.effective_at and body.effective_at > utcnow():
        ticket = ChangeRequest(
            tenant_id=row.tenant_id,
            version_id=version.id,
            requested_by=account.user.id,
            authorized_by=account.user.id,
            kind="CHANGE",
            cycle=body.cycle,
            state="SCHEDULED",
            effective_at=body.effective_at,
            comment="",
            resolution=body.reason,
        )
        db.add(ticket)
        db.flush()
        save_audit(
            db,
            request,
            account.user.id,
            "platform.subscription_change_scheduled",
            "subscription_change",
            ticket,
        )
        return model_view(ticket)
    change_plan(db, row, version, body.cycle, account.user.id, body.reason)
    save_audit(
        db, request, account.user.id, "platform.subscription_plan_changed", "subscription", row
    )
    return subscription_view(db, row)


@platform.post("/subscriptions/{identifier}/cancel")
def cancel(
    identifier: UUID,
    body: Transition,
    db: DB,
    request: Request,
    account=require_platform("platform.subscriptions.manage"),
):
    row = sub_record(db, identifier)
    if row.state != "CANCELLED":
        before = contract(row)
        row.state, row.cancelled_at, row.cancellation_reason = "CANCELLED", utcnow(), body.reason
        event(db, row, "CANCELLED", account.user.id, before, body.reason)
        save_audit(
            db, request, account.user.id, "platform.subscription_cancelled", "subscription", row
        )
    return subscription_view(db, row)


@platform.post("/subscriptions/{identifier}/reactivate")
def reactivate(
    identifier: UUID,
    body: Transition,
    db: DB,
    request: Request,
    account=require_platform("platform.subscriptions.manage"),
):
    row = sub_record(db, identifier)
    if row.state not in {"CANCELLED", "SUSPENDED"}:
        raise HTTPException(409, "La suscripción no está cancelada ni suspendida.")
    before = contract(row)
    row.state = "ACTIVE"
    row.state = effective_state(row, utcnow())
    row.cancelled_at = row.cancellation_reason = None
    event(db, row, "REACTIVATED", account.user.id, before, body.reason)
    save_audit(
        db, request, account.user.id, "platform.subscription_reactivated", "subscription", row
    )
    return subscription_view(db, row)


@platform.post("/subscriptions/{identifier}/suspend")
def suspend_commercial(
    identifier: UUID,
    body: Transition,
    db: DB,
    request: Request,
    account=require_platform("platform.subscriptions.manage"),
):
    row = sub_record(db, identifier)
    if row.state == "CANCELLED":
        raise HTTPException(409, "La suscripción está cancelada.")
    if row.state != "SUSPENDED":
        before = contract(row)
        row.state = "SUSPENDED"
        event(db, row, "SUSPENDED", account.user.id, before, body.reason)
        notify_owners(
            db,
            row.tenant_id,
            "Suscripción suspendida",
            "Consulta el estado de tu contrato.",
            "COMMERCIAL",
            "/app/suscripcion",
        )
        save_audit(
            db, request, account.user.id, "platform.subscription_suspended", "subscription", row
        )
    return subscription_view(db, row)


@platform.post("/subscriptions/{identifier}/extend")
def extend(
    identifier: UUID,
    body: Extension,
    db: DB,
    request: Request,
    account=require_platform("platform.subscriptions.manage"),
):
    row = sub_record(db, identifier)
    if body.ends_at <= max(row.period_end, utcnow()) or row.state in {"CANCELLED", "SUSPENDED"}:
        raise HTTPException(409, "La fecha debe extender una suscripción vigente o vencida.")
    before = contract(row)
    row.period_end = body.ends_at
    row.grace_end = body.ends_at + timedelta(days=db.get(PlanVersion, row.version_id).grace_days)
    row.trial_end = body.ends_at if row.state == "TRIALING" else None
    row.state = effective_state(row, utcnow())
    event(db, row, "EXTENDED", account.user.id, before, body.reason)
    save_audit(db, request, account.user.id, "platform.subscription_extended", "subscription", row)
    return subscription_view(db, row)


@platform.get("/subscription-requests")
def requests(db: DB, page: Pagination, _account=require_platform("platform.subscriptions.view")):
    return page.run(db, select(ChangeRequest).order_by(ChangeRequest.created_at.desc()), model_view)


@platform.post("/subscription-requests/{identifier}/decide")
def decide(
    identifier: UUID,
    body: Decision,
    db: DB,
    request: Request,
    account=require_platform("platform.subscriptions.manage"),
):
    entry = required(db.get(ChangeRequest, str(identifier)))
    locked_tenant(db, entry.tenant_id)
    db.refresh(entry)
    if entry.state != "PENDING":
        raise HTTPException(409, "La solicitud ya tiene una resolución.")
    entry.authorized_by, entry.resolution = account.user.id, body.reason
    entry.effective_at = body.effective_at or utcnow()
    row = subscription(db, entry.tenant_id)
    if not body.approve:
        entry.state = "REJECTED"
    elif entry.effective_at > utcnow():
        entry.state = "SCHEDULED"
    else:
        apply_request(db, required(row), entry)
    if entry.kind == "CHANGE":
        code = "plan_approved" if body.approve else "plan_rejected"
        label = "Cambio de plan aprobado" if body.approve else "Cambio de plan rechazado"
        queue_tenant(db, entry.tenant_id, code, entry.id)
        notify_owners(
            db,
            entry.tenant_id,
            label,
            "Consulta el estado de la solicitud.",
            "COMMERCIAL",
            "/app/suscripcion",
        )
    save_audit(
        db,
        request,
        account.user.id,
        "platform.subscription_request_decided",
        "subscription_change",
        entry,
    )
    return model_view(entry)


def apply_request(db, row, entry):
    if entry.kind == "CHANGE":
        version = required(db.get(PlanVersion, entry.version_id))
        plan = required(db.get(Plan, version.plan_id))
        if plan.state != "ACTIVE" or entry.cycle not in version.prices_minor:
            raise HTTPException(409, "La versión autorizada ya no admite el cambio programado.")
        change_plan(db, row, version, entry.cycle, entry.authorized_by, entry.resolution)
    else:
        issue(db, row)
    entry.state = "APPLIED"


@tenant.get("")
def current(db: DB, context=require_tenant("tenant.subscription.view")):
    row = subscription(db, context.id)
    result = subscription_view(db, row)
    balances = {}
    for doc in db.scalars(
        context.query(BillingDocument).where(BillingDocument.state.not_in(["DRAFT", "VOIDED"]))
    ):
        balances[doc.currency] = (
            balances.get(doc.currency, 0) + document_view(db, doc)["balance_minor"]
        )
    return {
        **result,
        "balances": balances,
        "requests": [
            model_view(item, "requested_by", "authorized_by")
            for item in db.scalars(
                context.query(ChangeRequest).order_by(ChangeRequest.created_at.desc()).limit(20)
            )
        ],
    }


@tenant.get("/usage")
def quota(db: DB, context=require_tenant("tenant.subscription.view")):
    row = subscription(db, context.id)
    used = usage(db, context.id)
    limits = (
        db.get(PlanVersion, row.version_id).limits if row else {"users": None, "branches": None}
    )
    return {
        "storage": tenant_storage(db, context.id),
        "used": used,
        "limits": limits,
        "available": {
            resource: None
            if limits[resource] is None
            else max(0, limits[resource] - used[resource])
            for resource in used
        },
    }


@platform.get("/tenants/{tenant_id}/storage")
def platform_storage(tenant_id: UUID, db: DB, _account=require_platform("platform.tenants.view")):
    business = required(db.get(Tenant, str(tenant_id)))
    return tenant_storage(db, business.id)


@tenant.get("/features")
def tenant_features(db: DB, context=require_tenant("tenant.subscription.view")):
    return feature_view(db, subscription(db, context.id))


@tenant.get("/plans")
def tenant_catalog(db: DB, page: Pagination, _context=require_tenant("tenant.subscription.view")):
    return page.run(
        db,
        select(Plan).where(Plan.state == "ACTIVE").order_by(Plan.display_order, Plan.name),
        lambda row: {
            **model_view(row),
            "current_version": model_view(latest_version(db, row.id), "author_id"),
        },
    )


@tenant.post("/change-request", status_code=201)
def request_change(
    body: RequestCreate,
    db: DB,
    request: Request,
    context=require_tenant("tenant.subscription.request_change"),
):
    if not subscription(db, context.id):
        raise HTTPException(409, "Solicita a Raíz Digital la asignación comercial inicial.")
    if db.scalar(
        context.query(ChangeRequest).where(
            ChangeRequest.kind == body.kind, ChangeRequest.state.in_(["PENDING", "SCHEDULED"])
        )
    ):
        raise HTTPException(409, "Ya hay una solicitud pendiente de este tipo.")
    if body.version_id:
        active_version(db, body.version_id, body.cycle)
    row = ChangeRequest(
        tenant_id=context.id,
        version_id=str(body.version_id) if body.version_id else None,
        kind=body.kind,
        cycle=body.cycle,
        state="PENDING",
        comment=body.comment,
        requested_by=context.identity.user.id,
        resolution="",
    )
    db.add(row)
    db.flush()
    save_audit(
        db,
        request,
        context.identity.user.id,
        "tenant.subscription_requested",
        "subscription_change",
        row,
    )
    return model_view(row)
