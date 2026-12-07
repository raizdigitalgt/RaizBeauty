from dataclasses import dataclass
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import decode_access
from app.database.base import utcnow
from app.database.connection import get_db, get_write_db
from app.modules.auth.models import UserMFA
from app.modules.commercial.service import enforce_operation
from app.modules.roles.policy import (
    member_roles,
    platform_mfa_required,
    platform_roles,
    role_permissions,
)
from app.modules.sessions.models import UserSession
from app.modules.tenants.models import Branch, BranchMembership, Tenant, TenantMembership
from app.modules.users.models import User


def database(request: Request):
    dependency = get_db if request.method in {"GET", "HEAD", "OPTIONS"} else get_write_db
    yield from dependency()


DB = Annotated[Session, Depends(database)]


@dataclass
class Identity:
    user: User
    session: UserSession


@dataclass
class TenantContext:
    identity: Identity
    tenant: Tenant
    membership: TenantMembership
    permissions: set[str]
    roles: set[str]
    branches: list[Branch]

    @property
    def id(self):
        return self.tenant.id

    def query(self, model):
        return select(model).where(model.tenant_id == self.id)

    def audit_kwargs(self):
        return {
            "actor": self.identity.user.id,
            "tenant": self.id,
            "branch": self.identity.session.branch_id,
        }


def identity(request: Request, db: DB) -> Identity:
    return identity_for(
        db, request.cookies.get("rb_access"), write=request.method not in {"GET", "HEAD", "OPTIONS"}
    )


def identity_for(db, raw, *, write=False):
    error = HTTPException(401, "Tu sesión ha expirado. Inicia sesión de nuevo.")
    if not raw:
        raise error
    try:
        claims = decode_access(raw)
    except jwt.InvalidTokenError:
        raise error from None
    statement = select(UserSession).where(UserSession.id == claims["sid"])
    if write:
        statement = statement.with_for_update()
    session = db.scalar(statement)
    if (
        not session
        or session.revoked_at
        or session.expires_at <= utcnow()
        or session.user_id != claims["sub"]
    ):
        raise error
    user = db.get(User, session.user_id)
    if not user or not user.active or not user.verified_at:
        raise error
    return Identity(user, session)


Account = Annotated[Identity, Depends(identity)]


def enabled_mfa(db, user_id):
    return db.scalar(select(UserMFA).where(UserMFA.user_id == user_id, UserMFA.enabled.is_(True)))


def available_tenants(db, user_id):
    return list(
        db.scalars(
            select(Tenant)
            .join(TenantMembership, TenantMembership.tenant_id == Tenant.id)
            .where(
                TenantMembership.user_id == user_id,
                TenantMembership.active.is_(True),
                Tenant.status == "ACTIVE",
            )
            .order_by(Tenant.name)
        )
    )


def available_branches(db, membership, *, active_only=True):
    statement = select(Branch).where(Branch.tenant_id == membership.tenant_id)
    if active_only:
        statement = statement.where(Branch.active.is_(True))
    if not membership.all_branches:
        statement = statement.join(
            BranchMembership,
            (BranchMembership.branch_id == Branch.id)
            & (BranchMembership.tenant_id == Branch.tenant_id),
        ).where(BranchMembership.membership_id == membership.id)
    return list(db.scalars(statement.order_by(Branch.is_primary.desc().nulls_last(), Branch.name)))


def tenant_context(request: Request, db: DB, account: Account) -> TenantContext:
    session = account.session
    if session.area != "tenant":
        raise HTTPException(403, "Selecciona un negocio autorizado.")
    expected = request.headers.get("x-raiz-workspace")
    if expected is not None and expected != f"{session.tenant_id}:{session.branch_id or ''}":
        raise HTTPException(
            409, "El espacio de trabajo cambió. Vuelve a seleccionar el negocio o la sucursal."
        )
    statement = select(Tenant).where(Tenant.id == session.tenant_id)
    if db.bind.get_execution_options().get("write"):
        statement = statement.with_for_update()
    tenant = db.scalar(statement)
    membership = db.scalar(
        select(TenantMembership).where(
            TenantMembership.tenant_id == session.tenant_id,
            TenantMembership.user_id == account.user.id,
            TenantMembership.active.is_(True),
        )
    )
    if not tenant or tenant.status != "ACTIVE" or not membership:
        raise HTTPException(403, "El negocio no está disponible para esta cuenta.")
    branches = available_branches(db, membership)
    if session.branch_id and session.branch_id not in {branch.id for branch in branches}:
        raise HTTPException(403, "Selecciona una sucursal autorizada.")
    roles = member_roles(db, membership)
    return TenantContext(
        account,
        tenant,
        membership,
        role_permissions(db, [role.id for role in roles], "TENANT"),
        {role.code for role in roles},
        branches,
    )


def require_tenant(permission: str):
    def guard(db: DB, context: Annotated[TenantContext, Depends(tenant_context)]):
        if permission not in context.permissions:
            raise HTTPException(403, "No tienes permiso para esta operación.")
        enforce_operation(db, context.id, permission)
        return context

    return Depends(guard)


def require_platform(permission: str):
    def guard(db: DB, account: Account):
        if account.session.area != "platform":
            raise HTTPException(403, "Se requiere un contexto de plataforma.")
        if platform_mfa_required(db, account.user.id) and not enabled_mfa(db, account.user.id):
            raise HTTPException(403, "Activa la autenticación de dos factores.")
        roles = platform_roles(db, account.user.id)
        if permission not in role_permissions(db, [role.id for role in roles], "PLATFORM"):
            raise HTTPException(403, "No tienes permiso para esta operación.")
        return account

    return Depends(guard)
