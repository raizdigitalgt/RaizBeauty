from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import delete, or_, select

from app.dependencies.access import DB, require_tenant
from app.modules.audit.service import audit
from app.modules.auth.delivery import deliver
from app.modules.auth.invitations import (
    INVITATION_ROUTE,
    INVITATION_SUBJECT,
    cancel_invites,
    new_invitation,
)
from app.modules.commercial.service import ensure_slot
from app.modules.roles.models import MembershipRole, Role
from app.modules.roles.policy import member_roles, role_permissions
from app.modules.roles.router import can_grant
from app.modules.tenants.models import Branch, BranchMembership, TenantMembership
from app.modules.tenants.schemas import Invite, MembershipPatch
from app.modules.tenants.service import invite
from app.modules.users.models import User
from app.shared.api import Page, required

router = APIRouter(prefix="/tenant/users", tags=["Usuarios del negocio"])
Pagination = Annotated[Page, Depends()]


def member_view(db, member):
    user = db.get(User, member.user_id)
    return {
        "id": member.id,
        "user_id": user.id,
        "name": user.name,
        "email": user.email,
        "active": member.active,
        "accepted": member.accepted_at is not None,
        "verified": bool(user.verified_at),
        "all_branches": member.all_branches,
        "roles": [
            {"id": role.id, "code": role.code, "name": role.name}
            for role in member_roles(db, member)
        ],
        "branch_ids": list(
            db.scalars(
                select(BranchMembership.branch_id).where(
                    BranchMembership.tenant_id == member.tenant_id,
                    BranchMembership.membership_id == member.id,
                )
            )
        ),
    }


def scoped_members(context):
    statement = context.query(TenantMembership)
    if not context.membership.all_branches:
        statement = statement.where(
            TenantMembership.id.in_(
                select(BranchMembership.membership_id).where(
                    BranchMembership.tenant_id == context.id,
                    BranchMembership.branch_id == context.identity.session.branch_id,
                )
            )
        )
    return statement


@router.get("")
def users(
    db: DB,
    page: Pagination,
    q: Annotated[str, Query(max_length=120)] = "",
    context=require_tenant("tenant.users.view"),
):
    statement = scoped_members(context).join(User, User.id == TenantMembership.user_id)
    if q:
        statement = statement.where(
            or_(User.name.icontains(q, autoescape=True), User.email.icontains(q, autoescape=True))
        )
    return page.run(
        db, statement.order_by(User.name, TenantMembership.id), lambda row: member_view(db, row)
    )


def manageable(db, context, roles):
    if not context.membership.all_branches or any(row.code == "OWNER" for row in roles):
        raise HTTPException(403, "No puedes administrar esta asignación.")
    can_grant(context, role_permissions(db, [role.id for role in roles], "TENANT"))


def validate_assignment(db, context, roles, branches, all_branches):
    if branches is not None:
        found = set(
            db.scalars(
                context.query(Branch).with_only_columns(Branch.id).where(Branch.id.in_(branches))
            )
        )
        if found != branches:
            raise HTTPException(400, "Selecciona sucursales de este negocio.")
    if roles is not None:
        found_roles = list(db.scalars(context.query(Role).where(Role.id.in_(roles))))
        if not roles or {r.id for r in found_roles} != roles:
            raise HTTPException(400, "Selecciona roles de este negocio.")
        manageable(db, context, found_roles)
    if all_branches and branches:
        raise HTTPException(400, "Elige todas las sucursales o una selección específica.")


def assign_branches(db, context, member, branches):
    db.execute(
        delete(BranchMembership).where(
            BranchMembership.tenant_id == context.id,
            BranchMembership.membership_id == member.id,
        )
    )
    db.add_all(
        BranchMembership(tenant_id=context.id, membership_id=member.id, branch_id=branch)
        for branch in branches
    )


@router.post("/invite", status_code=201)
def invite_user(
    body: Invite, request: Request, db: DB, context=require_tenant("tenant.users.create")
):
    roles = {str(role) for role in body.role_ids}
    branches = {str(branch) for branch in body.branch_ids}
    validate_assignment(db, context, roles, branches, body.all_branches)
    ensure_slot(db, context.id, "users")
    member, row, token = invite(
        db, context.id, body.name, body.email, context.identity.user.id, roles, body.all_branches
    )
    assign_branches(db, context, member, branches)
    audit(
        db, request, "tenant.user_invited", "membership", record=member.id, **context.audit_kwargs()
    )
    db.flush()
    row.delivery_status = (
        deliver(body.email, INVITATION_SUBJECT, INVITATION_ROUTE, token) or row.delivery_status
    )
    db.commit()
    return member_view(db, member)


@router.post("/{member_id}/reinvite")
def reinvite(
    member_id: UUID, request: Request, db: DB, context=require_tenant("tenant.users.create")
):
    member = required(
        db.scalar(scoped_members(context).where(TenantMembership.id == str(member_id)))
    )
    manageable(db, context, member_roles(db, member))
    if member.active:
        raise HTTPException(409, "La membresía ya está activa.")
    ensure_slot(db, context.id, "users", exclude_member=member.id)
    row, token = new_invitation(db, member, context.identity.user.id)
    audit(
        db,
        request,
        "tenant.user_reinvited",
        "membership",
        record=member.id,
        **context.audit_kwargs(),
    )
    row.delivery_status = (
        deliver(db.get(User, member.user_id).email, INVITATION_SUBJECT, INVITATION_ROUTE, token)
        or row.delivery_status
    )
    db.commit()
    return {"ok": True}


@router.patch("/{member_id}")
def patch_user(
    member_id: UUID,
    body: MembershipPatch,
    request: Request,
    db: DB,
    context=require_tenant("tenant.users.update"),
):
    member = required(
        db.scalar(scoped_members(context).where(TenantMembership.id == str(member_id)))
    )
    if member.id == context.membership.id:
        raise HTTPException(403, "Tu propia membresía está protegida.")
    manageable(db, context, member_roles(db, member))
    if body.active is not None and "tenant.users.deactivate" not in context.permissions:
        raise HTTPException(403, "No tienes permiso para cambiar el estado de la membresía.")
    if body.active is True and member.accepted_at is None:
        raise HTTPException(409, "La persona invitada debe aceptar la invitación primero.")
    if body.active is True and not member.active:
        ensure_slot(db, context.id, "users", exclude_member=member.id)
    roles = {str(role) for role in body.role_ids} if body.role_ids is not None else None
    branches = {str(branch) for branch in body.branch_ids} if body.branch_ids is not None else None
    all_branches = member.all_branches if body.all_branches is None else body.all_branches
    validate_assignment(db, context, roles, branches, all_branches)
    if roles is not None:
        db.execute(
            delete(MembershipRole).where(
                MembershipRole.tenant_id == context.id, MembershipRole.membership_id == member.id
            )
        )
        db.add_all(
            MembershipRole(tenant_id=context.id, membership_id=member.id, role_id=role)
            for role in roles
        )
    if branches is not None or all_branches:
        assign_branches(db, context, member, branches or set())
    member.all_branches = all_branches
    if body.active is not None:
        member.active = body.active
        if body.active is False:
            cancel_invites(db, context.id, member.id)
    audit(
        db,
        request,
        "tenant.membership_updated",
        "membership",
        record=member.id,
        **context.audit_kwargs(),
    )
    db.commit()
    return member_view(db, member)
