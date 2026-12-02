from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import AwareDatetime, Field
from sqlalchemy import func, or_, select, update

from app.database.base import utcnow
from app.dependencies.access import DB, require_platform, require_tenant
from app.modules.audit.service import audit
from app.modules.commercial.models import Subscription
from app.modules.commercial.service import model_view
from app.modules.notifications.models import Notification
from app.modules.notifications.service import recipients
from app.modules.roles.models import PlatformUserRole
from app.modules.tenants.models import Tenant
from app.modules.users.models import User
from app.shared.api import Input, Page, required

platform = APIRouter(prefix="/platform/notifications", tags=["Comunicaciones"])
tenant = APIRouter(prefix="/tenant/notifications", tags=["Notificaciones del negocio"])
Pagination = Annotated[Page, Depends()]


class Announcement(Input):
    title: str = Field(min_length=2, max_length=120)
    body: str = Field(min_length=2, max_length=400)
    kind: Literal[
        "COMMERCIAL", "FINANCIAL", "SECURITY", "SYSTEM", "SUPPORT", "MAINTENANCE", "UPDATE"
    ] = "SYSTEM"
    priority: Literal["NORMAL", "HIGH"] = "NORMAL"
    tenant_id: UUID | None = None
    plan_id: UUID | None = None
    user_id: UUID | None = None
    audience: Literal["PLATFORM", "OWNERS", "TENANT_USERS"] = "OWNERS"
    link: (
        Literal["/app/suscripcion", "/app/soporte", "/app/notificaciones", "/superadmin"] | None
    ) = None
    expires_at: AwareDatetime | None = None


def own_notifications(context):
    return context.query(Notification).where(
        Notification.user_id == context.identity.user.id,
        or_(Notification.expires_at.is_(None), Notification.expires_at > utcnow()),
    )


@tenant.get("/unread")
def unread_tenant(db: DB, context=require_tenant("tenant.notifications.view")):
    query = own_notifications(context).where(Notification.read.is_(False))
    return {"count": db.scalar(select(func.count()).select_from(query.subquery()))}


@platform.get("/unread")
def unread_platform(db: DB, account=require_platform("platform.notifications.view")):
    return {
        "count": db.scalar(
            select(func.count(Notification.id)).where(
                Notification.user_id == account.user.id,
                Notification.tenant_id.is_(None),
                Notification.read.is_(False),
                or_(Notification.expires_at.is_(None), Notification.expires_at > utcnow()),
            )
        )
    }


@tenant.post("/read-all")
def all_read(db: DB, context=require_tenant("tenant.notifications.view")):
    ids = own_notifications(context).with_only_columns(Notification.id)
    db.execute(update(Notification).where(Notification.id.in_(ids)).values(read=True))
    db.commit()
    return {"ok": True}


@tenant.post("/{identifier}/read")
def read(identifier: UUID, db: DB, context=require_tenant("tenant.notifications.view")):
    row = required(db.scalar(own_notifications(context).where(Notification.id == str(identifier))))
    row.read = True
    db.commit()
    return {"ok": True}


@platform.get("")
def inbox(db: DB, page: Pagination, account=require_platform("platform.notifications.view")):
    return page.run(
        db,
        select(Notification)
        .where(
            Notification.user_id == account.user.id,
            Notification.tenant_id.is_(None),
            or_(Notification.expires_at.is_(None), Notification.expires_at > utcnow()),
        )
        .order_by(Notification.created_at.desc()),
        model_view,
    )


@platform.post("/{identifier}/read")
def read_platform(
    identifier: UUID, db: DB, account=require_platform("platform.notifications.view")
):
    row = required(
        db.scalar(
            select(Notification).where(
                Notification.id == str(identifier),
                Notification.user_id == account.user.id,
                Notification.tenant_id.is_(None),
            )
        )
    )
    row.read = True
    db.commit()
    return {"ok": True}


@platform.post("", status_code=201)
def announce(
    body: Announcement,
    db: DB,
    request: Request,
    account=require_platform("platform.notifications.manage"),
):
    if body.expires_at and body.expires_at <= utcnow():
        raise HTTPException(422, "La expiración debe ser futura.")
    target_user = str(body.user_id) if body.user_id else None
    if body.audience == "PLATFORM":
        if (
            body.tenant_id
            or body.plan_id
            or (body.link and not body.link.startswith("/superadmin"))
        ):
            raise HTTPException(
                422, "El comunicado de plataforma requiere destinatarios de plataforma."
            )
        user_ids = set(
            db.scalars(
                select(PlatformUserRole.user_id)
                .join(User, User.id == PlatformUserRole.user_id)
                .where(User.active.is_(True))
            )
        )
        targets = {(None, user_id) for user_id in user_ids}
    else:
        if body.link and not body.link.startswith("/app"):
            raise HTTPException(422, "El enlace debe pertenecer al panel del negocio.")
        query = select(Tenant.id).where(Tenant.status != "ARCHIVED")
        if body.tenant_id:
            query = query.where(Tenant.id == str(body.tenant_id))
        if body.plan_id:
            query = query.join(Subscription, Subscription.tenant_id == Tenant.id).where(
                Subscription.plan_id == str(body.plan_id)
            )
        targets = {
            (tenant_id, user_id)
            for tenant_id in db.scalars(query)
            for user_id in recipients(db, tenant_id, owners=body.audience == "OWNERS")
        }
    targets = {
        (tenant_id, user_id)
        for tenant_id, user_id in targets
        if not target_user or user_id == target_user
    }
    if not targets:
        raise HTTPException(422, "No hay destinatarios que coincidan con los filtros.")
    fields = body.model_dump(exclude={"tenant_id", "plan_id", "user_id", "audience"})
    db.add_all(
        Notification(tenant_id=tenant_id, user_id=user_id, **fields)
        for tenant_id, user_id in targets
    )
    audit(
        db,
        request,
        "platform.notification_sent",
        "notification",
        actor=account.user.id,
        details={"recipients": len(targets), "kind": body.kind},
    )
    db.commit()
    return {"recipients": len(targets)}
