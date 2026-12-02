from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import or_, select

from app.dependencies.access import DB, available_branches, require_tenant
from app.modules.audit.models import AuditLog
from app.modules.audit.service import audit, event_view, events
from app.modules.commercial.service import ensure_slot
from app.modules.notifications.models import Notification
from app.modules.notifications.router import own_notifications
from app.modules.tenants.models import Branch, Tenant, TenantSettings
from app.modules.tenants.schemas import BranchCreate, BranchPatch, Branding, Profile
from app.modules.tenants.service import branch_view, change, count, fields, tenant_view
from app.shared.api import Page, required

router = APIRouter(prefix="/tenant", tags=["Negocio"])
public = APIRouter(prefix="/public", tags=["Portal público"])
Pagination = Annotated[Page, Depends()]


def branding_view(row):
    return fields(row, ("primary_color", "secondary_color"))


def branding_row(db, context):
    return required(db.scalar(context.query(TenantSettings)))


@router.get("/dashboard")
def dashboard(db: DB, context=require_tenant("tenant.dashboard.view")):
    return {
        "business": context.tenant.name,
        "active_branches": len(context.branches),
        "branch_id": context.identity.session.branch_id,
        "is_demo": context.tenant.is_demo,
    }


@router.get("/theme")
def theme(db: DB, context=require_tenant("tenant.dashboard.view")):
    return branding_view(branding_row(db, context))


@router.get("/profile")
def get_profile(context=require_tenant("tenant.settings.view")):
    return tenant_view(context.tenant)


@router.patch("/profile")
def patch_profile(
    body: Profile, request: Request, db: DB, context=require_tenant("tenant.settings.manage")
):
    change(context.tenant, body.model_dump(mode="json", exclude_unset=True))
    audit(
        db, request, "tenant.profile_updated", "tenant", record=context.id, **context.audit_kwargs()
    )
    db.commit()
    return tenant_view(context.tenant)


@router.get("/settings")
def get_settings(db: DB, context=require_tenant("tenant.settings.view")):
    return branding_view(branding_row(db, context))


@router.patch("/settings")
def patch_settings(
    body: Branding, request: Request, db: DB, context=require_tenant("tenant.settings.manage")
):
    row = branding_row(db, context)
    change(row, body.model_dump(exclude_unset=True))
    audit(
        db, request, "tenant.settings_updated", "settings", record=row.id, **context.audit_kwargs()
    )
    db.commit()
    return branding_view(row)


@router.get("/branches")
def branches(
    db: DB,
    page: Pagination,
    q: Annotated[str, Query(max_length=120)] = "",
    context=require_tenant("tenant.branches.view"),
):
    authorized = available_branches(db, context.membership, active_only=False)
    statement = context.query(Branch).where(Branch.id.in_([row.id for row in authorized]))
    if q:
        statement = statement.where(
            or_(
                Branch.name.icontains(q, autoescape=True), Branch.code.icontains(q, autoescape=True)
            )
        )
    return page.run(
        db,
        statement.order_by(Branch.is_primary.desc().nulls_last(), Branch.name, Branch.id),
        branch_view,
    )


@router.post("/branches", status_code=201)
def create_branch(
    body: BranchCreate, request: Request, db: DB, context=require_tenant("tenant.branches.manage")
):
    if not context.membership.all_branches:
        raise HTTPException(403, "Esta operación requiere acceso a todas las sucursales.")
    values = body.model_dump(exclude_unset=True)
    if values.get("active", True):
        ensure_slot(db, context.id, "branches")
    values.setdefault("timezone", context.tenant.timezone)
    row = Branch(tenant_id=context.id, **values)
    db.add(row)
    db.flush()
    audit(
        db,
        request,
        "tenant.branch_created",
        "branch",
        actor=context.identity.user.id,
        tenant=context.id,
        branch=row.id,
        record=row.id,
    )
    db.commit()
    return branch_view(row)


@router.patch("/branches/{branch_id}")
def patch_branch(
    branch_id: UUID,
    body: BranchPatch,
    request: Request,
    db: DB,
    context=require_tenant("tenant.branches.manage"),
):
    allowed = [item.id for item in available_branches(db, context.membership, active_only=False)]
    row = required(
        db.scalar(context.query(Branch).where(Branch.id == str(branch_id), Branch.id.in_(allowed)))
    )
    if (
        body.active is False
        and row.active
        and count(db, Branch, Branch.tenant_id == context.id, Branch.active.is_(True)) <= 1
    ):
        raise HTTPException(409, "El negocio debe conservar una sucursal operativa.")
    if body.active is True and not row.active:
        ensure_slot(db, context.id, "branches")
    change(row, body.model_dump(exclude_unset=True))
    if body.active is False and context.identity.session.branch_id == row.id:
        remaining = available_branches(db, context.membership)
        context.identity.session.branch_id = remaining[0].id if remaining else None
    audit(
        db,
        request,
        "tenant.branch_updated",
        "branch",
        actor=context.identity.user.id,
        tenant=context.id,
        branch=row.id,
        record=row.id,
    )
    db.commit()
    return branch_view(row)


@router.get("/audit")
def audit_list(db: DB, page: Pagination, context=require_tenant("tenant.audit.view")):
    statement = events(context.id)
    if not context.membership.all_branches:
        branch = context.identity.session.branch_id
        statement = (
            statement.where(AuditLog.branch_id == branch) if branch else statement.where(False)
        )
    return page.run(db, statement, event_view)


@router.get("/notifications")
def notifications(db: DB, page: Pagination, context=require_tenant("tenant.notifications.view")):
    statement = own_notifications(context)
    return page.run(
        db,
        statement.order_by(Notification.created_at.desc(), Notification.id),
        lambda row: fields(
            row,
            ("id", "title", "body", "read", "created_at", "kind", "priority", "link", "expires_at"),
        ),
    )


@public.get("/businesses/{slug}")
def public_business(slug: str, db: DB):
    row = required(
        db.scalar(
            select(Tenant).where(
                Tenant.slug == slug, Tenant.status == "ACTIVE", Tenant.is_demo.is_(False)
            )
        )
    )
    return fields(row, ("name", "slug", "logo_url"))
