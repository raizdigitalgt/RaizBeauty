from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request

from app.dependencies.access import DB, require_tenant
from app.modules.audit.service import audit
from app.modules.roles.models import Role
from app.modules.roles.policy import TENANT, replace_permissions, role_permissions
from app.modules.tenants.schemas import RoleCreate, RolePatch
from app.shared.api import Page, required

router = APIRouter(prefix="/tenant", tags=["Roles y permisos"])
Pagination = Annotated[Page, Depends()]


def role_view(db, role):
    return {
        "id": role.id,
        "name": role.name,
        "code": role.code,
        "built_in": role.built_in,
        "permissions": sorted(role_permissions(db, [role.id], "TENANT")),
    }


def can_grant(context, keys):
    if not set(keys) <= context.permissions:
        raise HTTPException(403, "Solo puedes conceder permisos que tienes asignados.")


@router.get("/roles")
def roles(db: DB, page: Pagination, context=require_tenant("tenant.roles.view")):
    return page.run(
        db, context.query(Role).order_by(Role.name, Role.id), lambda row: role_view(db, row)
    )


@router.get("/permissions")
def permissions(context=require_tenant("tenant.roles.view")):
    return [{"key": key, "assignable": key in context.permissions} for key in sorted(TENANT)]


@router.post("/roles", status_code=201)
def create_role(
    body: RoleCreate, request: Request, db: DB, context=require_tenant("tenant.roles.manage")
):
    can_grant(context, body.permissions)
    role = Role(
        scope=context.id, kind="TENANT", tenant_id=context.id, code=body.code, name=body.name
    )
    db.add(role)
    db.flush()
    replace_permissions(db, role, set(body.permissions))
    audit(db, request, "tenant.role_created", "role", record=role.id, **context.audit_kwargs())
    db.commit()
    return role_view(db, role)


@router.patch("/roles/{role_id}")
def patch_role(
    role_id: UUID,
    body: RolePatch,
    request: Request,
    db: DB,
    context=require_tenant("tenant.roles.manage"),
):
    role = required(db.scalar(context.query(Role).where(Role.id == str(role_id))))
    if role.built_in:
        raise HTTPException(409, "Este rol del sistema es fijo. Crea un rol personalizado.")
    can_grant(context, role_permissions(db, [role.id], "TENANT"))
    if body.name is not None:
        role.name = body.name
    if body.permissions is not None:
        can_grant(context, body.permissions)
        replace_permissions(db, role, set(body.permissions))
    audit(db, request, "tenant.role_updated", "role", record=role.id, **context.audit_kwargs())
    db.commit()
    return role_view(db, role)
