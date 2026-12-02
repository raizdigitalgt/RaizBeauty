from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, or_, select

from app.core.config import settings
from app.database.base import utcnow
from app.dependencies.access import DB, require_platform
from app.modules.audit.models import AuditLog
from app.modules.audit.service import audit, event_view
from app.modules.auth.delivery import activation_link
from app.modules.auth.delivery import deliver_invitation as deliver
from app.modules.auth.invitations import (
    INVITABLE_TENANT_STATES,
    INVITATION_ROUTE,
    INVITATION_SUBJECT,
    invitation_roles,
    invitation_status,
    new_invitation,
)
from app.modules.auth.models import UserInvitation
from app.modules.auth.service import revoke_sessions
from app.modules.roles.models import MembershipRole, Role
from app.modules.roles.policy import platform_roles, role_permissions
from app.modules.tenants.models import Branch, Tenant, TenantMembership
from app.modules.tenants.schemas import PlatformProfile, Status, TenantCreate
from app.modules.tenants.service import (
    branch_view,
    change,
    count,
    create_tenant,
    fields,
    get_role,
    invite,
    tenant_view,
)
from app.modules.users.models import User
from app.shared.api import Input, Page, required

router = APIRouter(prefix="/platform", tags=["Plataforma"])
Pagination = Annotated[Page, Depends()]
Search = Annotated[str, Query(max_length=120)]


class UserState(Input):
    active: bool


class InvitationRequest(Input):
    send_email: bool = False


def pending_owner(db, tenant_id):
    return db.scalar(
        select(TenantMembership)
        .join(MembershipRole, MembershipRole.membership_id == TenantMembership.id)
        .join(Role, Role.id == MembershipRole.role_id)
        .where(
            TenantMembership.tenant_id == tenant_id,
            Role.scope == tenant_id,
            Role.code == "OWNER",
            TenantMembership.accepted_at.is_(None),
            TenantMembership.active.is_(False),
        )
    )


def platform_events():
    return (
        select(AuditLog)
        .where(or_(AuditLog.tenant_id.is_(None), AuditLog.action.startswith("platform.")))
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
    )


@router.get("/dashboard")
def dashboard(db: DB, account=require_platform("platform.dashboard.view")):
    permissions = role_permissions(
        db, [role.id for role in platform_roles(db, account.user.id)], "PLATFORM"
    )
    return {
        "tenants": count(db, Tenant),
        "active_tenants": count(db, Tenant, Tenant.status == "ACTIVE"),
        "suspended_tenants": count(db, Tenant, Tenant.status == "SUSPENDED"),
        "branches": count(db, Branch),
        "users": count(db, User),
        "active_users": count(db, User, User.active.is_(True), User.verified_at.is_not(None)),
        "recent_tenants": [
            fields(row, ("id", "name", "slug", "status", "created_at", "is_demo"))
            for row in db.scalars(select(Tenant).order_by(Tenant.created_at.desc()).limit(6))
        ]
        if "platform.tenants.view" in permissions
        else [],
        "recent_activity": [event_view(row) for row in db.scalars(platform_events().limit(8))]
        if "platform.audit.view" in permissions
        else [],
        "distribution": [
            {"type": kind, "count": total}
            for kind, total in db.execute(
                select(Tenant.business_type, func.count(Tenant.id)).group_by(Tenant.business_type)
            )
        ],
    }


@router.get("/tenants")
def tenants(
    db: DB,
    page: Pagination,
    q: Search = "",
    status: Status | None = None,
    _account=require_platform("platform.tenants.view"),
):
    statement = select(Tenant).order_by(Tenant.created_at.desc(), Tenant.id)
    if q:
        statement = statement.where(
            or_(
                Tenant.name.icontains(q, autoescape=True), Tenant.slug.icontains(q, autoescape=True)
            )
        )
    if status:
        statement = statement.where(Tenant.status == status)
    return page.run(
        db,
        statement,
        lambda row: {
            **tenant_view(row),
            "pending_owner": pending_owner(db, row.id) is not None,
        },
    )


@router.post("/tenants", status_code=201)
def register(
    body: TenantCreate,
    request: Request,
    db: DB,
    account=require_platform("platform.tenants.create"),
):
    if db.scalar(select(Tenant.id).where(Tenant.slug == body.slug)):
        raise HTTPException(409, "Ese identificador ya está en uso.")
    values = body.model_dump(
        mode="json",
        exclude_unset=True,
        exclude={"owner_email", "owner_name", "branch_name", "activate"},
    )
    tenant, branch = create_tenant(
        db, {**values, "status": "ACTIVE" if body.activate else "PENDING"}, body.branch_name
    )
    member, row, token = invite(
        db,
        tenant.id,
        body.owner_name,
        body.owner_email,
        account.user.id,
        [get_role(db, tenant.id, "OWNER").id],
        True,
    )
    actor = account.user.id
    audit(
        db,
        request,
        "platform.tenant_created",
        "tenant",
        actor=actor,
        tenant=tenant.id,
        record=tenant.id,
    )
    audit(
        db,
        request,
        "platform.branch_created",
        "branch",
        actor=actor,
        tenant=tenant.id,
        branch=branch.id,
        record=branch.id,
    )
    audit(
        db,
        request,
        "platform.owner_invited",
        "membership",
        actor=actor,
        tenant=tenant.id,
        record=member.id,
    )
    db.flush()
    send_invitation(row, body.owner_email, token)
    db.commit()
    return {
        **tenant_view(tenant),
        "main_branch": branch_view(branch),
        "invitation": generated_invitation(row, body.owner_email, token),
    }


@router.get("/tenants/{tenant_id}")
def get_tenant(tenant_id: UUID, db: DB, _account=require_platform("platform.tenants.view")):
    return tenant_view(required(db.get(Tenant, str(tenant_id))))


@router.post("/tenants/{tenant_id}/reinvite-owner")
def reinvite_owner(
    tenant_id: UUID, request: Request, db: DB, account=require_platform("platform.tenants.create")
):
    return {"ok": True, **issue_owner_invitation(tenant_id, request, db, account, send_email=True)}


def invitation_view(row, email, now):
    return {
        "id": row.id,
        "email": email,
        "created_at": row.created_at,
        "expires_at": row.expires_at,
        "status": invitation_status(row, now),
        "delivery_status": row.delivery_status,
    }


def generated_invitation(row, email, token):
    return {
        **invitation_view(row, email, utcnow()),
        "activation_link": activation_link(INVITATION_ROUTE, token),
    }


def send_invitation(row, email, token):
    row.delivery_status = (
        deliver(email, INVITATION_SUBJECT, INVITATION_ROUTE, token) or row.delivery_status
    )


@router.get("/tenants/{tenant_id}/invitations")
def list_invitations(
    tenant_id: UUID, db: DB, page: Pagination, _account=require_platform("platform.tenants.create")
):
    tenant = required(db.get(Tenant, str(tenant_id)))
    statement = (
        select(UserInvitation)
        .where(UserInvitation.tenant_id == tenant.id)
        .order_by(
            UserInvitation.created_at.desc(),
            UserInvitation.id.desc(),
        )
    )
    now = utcnow()
    history = page.run(
        db,
        statement,
        lambda row: invitation_view(
            row,
            db.get(User, db.get(TenantMembership, row.membership_id).user_id).email,
            now,
        ),
    )
    owner = pending_owner(db, tenant.id)
    return {
        **history,
        "smtp_available": settings().smtp_available,
        "can_generate": bool(
            owner
            and tenant.status in INVITABLE_TENANT_STATES
            and db.get(User, owner.user_id).active
        ),
    }


@router.post("/tenants/{tenant_id}/invitations", status_code=201)
def generate_invitation(
    tenant_id: UUID,
    body: InvitationRequest,
    request: Request,
    db: DB,
    account=require_platform("platform.tenants.create"),
):
    if body.send_email and not settings().smtp_available:
        raise HTTPException(409, "El servicio de correo electrónico no está configurado.")
    return issue_owner_invitation(tenant_id, request, db, account, send_email=body.send_email)


def issue_owner_invitation(tenant_id, request, db, account, *, send_email):
    tenant = locked_tenant(db, tenant_id)
    if tenant.status not in INVITABLE_TENANT_STATES:
        raise HTTPException(409, "El negocio no está disponible para recibir invitaciones.")
    member = required(pending_owner(db, tenant.id))
    if not any(role.code == "OWNER" for role in invitation_roles(db, member)):
        raise HTTPException(409, "La membresía no tiene asignado el rol de propietario.")
    user = db.get(User, member.user_id)
    if not user.active:
        raise HTTPException(409, "La cuenta del propietario está desactivada.")
    row, token = new_invitation(db, member, account.user.id)
    audit(
        db,
        request,
        "platform.owner_reinvited" if send_email else "platform.owner_invitation_generated",
        "membership",
        actor=account.user.id,
        tenant=tenant.id,
        record=member.id,
    )
    if send_email:
        send_invitation(row, user.email, token)
    db.commit()
    return generated_invitation(row, user.email, token)


@router.delete("/tenants/{tenant_id}/invitations/{invitation_id}")
def revoke_invitation(
    tenant_id: UUID,
    invitation_id: UUID,
    request: Request,
    db: DB,
    account=require_platform("platform.tenants.create"),
):
    tenant = locked_tenant(db, tenant_id)
    row = required(
        db.scalar(
            select(UserInvitation)
            .where(
                UserInvitation.tenant_id == tenant.id,
                UserInvitation.id == str(invitation_id),
            )
            .with_for_update()
        )
    )
    if invitation_status(row, utcnow()) != "PENDING":
        raise HTTPException(409, "Solo puedes revocar invitaciones pendientes.")
    row.revoked_at = utcnow()
    audit(
        db,
        request,
        "platform.invitation_revoked",
        "invitation",
        actor=account.user.id,
        tenant=tenant.id,
        record=row.id,
    )
    db.commit()
    return {"ok": True}


def locked_tenant(db, tenant_id):
    return required(db.scalar(select(Tenant).where(Tenant.id == str(tenant_id)).with_for_update()))


@router.patch("/tenants/{tenant_id}")
def patch_tenant(
    tenant_id: UUID,
    body: PlatformProfile,
    request: Request,
    db: DB,
    account=require_platform("platform.tenants.update"),
):
    tenant = locked_tenant(db, tenant_id)
    change(tenant, body.model_dump(mode="json", exclude_unset=True))
    audit(
        db,
        request,
        "platform.tenant_updated",
        "tenant",
        actor=account.user.id,
        tenant=tenant.id,
        record=tenant.id,
    )
    db.commit()
    return tenant_view(tenant)


def transition(db, request, account, tenant_id, status):
    tenant = locked_tenant(db, tenant_id)
    if tenant.status == "ARCHIVED" and status != "ARCHIVED":
        raise HTTPException(409, "El negocio está archivado.")
    if status == "ARCHIVED" and tenant.status == "ACTIVE":
        raise HTTPException(409, "Suspende el negocio antes de archivarlo.")
    if status == "ACTIVE" and not count(
        db, Branch, Branch.tenant_id == tenant.id, Branch.active.is_(True)
    ):
        raise HTTPException(409, "El negocio necesita una sucursal operativa.")
    tenant.status = status
    audit(
        db,
        request,
        f"platform.tenant_{status.lower()}",
        "tenant",
        actor=account.user.id,
        tenant=tenant.id,
        record=tenant.id,
    )
    db.commit()
    return tenant_view(tenant)


@router.post("/tenants/{tenant_id}/activate")
def activate(
    tenant_id: UUID, request: Request, db: DB, account=require_platform("platform.tenants.suspend")
):
    return transition(db, request, account, tenant_id, "ACTIVE")


@router.post("/tenants/{tenant_id}/suspend")
def suspend(
    tenant_id: UUID, request: Request, db: DB, account=require_platform("platform.tenants.suspend")
):
    return transition(db, request, account, tenant_id, "SUSPENDED")


@router.post("/tenants/{tenant_id}/archive")
def archive(
    tenant_id: UUID, request: Request, db: DB, account=require_platform("platform.tenants.suspend")
):
    return transition(db, request, account, tenant_id, "ARCHIVED")


@router.get("/branches")
def branches(
    db: DB, page: Pagination, q: Search = "", _account=require_platform("platform.tenants.view")
):
    statement = select(Branch).order_by(Branch.name, Branch.id)
    if q:
        statement = statement.where(Branch.name.icontains(q, autoescape=True))
    return page.run(
        db,
        statement,
        lambda row: {
            **fields(row, ("id", "name", "code", "active", "tenant_id")),
            "tenant_name": db.get(Tenant, row.tenant_id).name,
        },
    )


@router.get("/users")
def users(
    db: DB, page: Pagination, q: Search = "", account=require_platform("platform.users.manage")
):
    statement = select(User).order_by(User.name, User.id)
    if q:
        statement = statement.where(
            or_(User.name.icontains(q, autoescape=True), User.email.icontains(q, autoescape=True))
        )
    return page.run(
        db,
        statement,
        lambda row: {
            **fields(row, ("id", "name", "email", "active")),
            "verified": bool(row.verified_at),
            "protected": row.id == account.user.id or bool(platform_roles(db, row.id)),
        },
    )


@router.patch("/users/{user_id}")
def set_user_state(
    user_id: UUID,
    body: UserState,
    request: Request,
    db: DB,
    account=require_platform("platform.users.manage"),
):
    user = required(db.scalar(select(User).where(User.id == str(user_id)).with_for_update()))
    if user.id == account.user.id or platform_roles(db, user.id):
        raise HTTPException(403, "Esta cuenta de plataforma está protegida.")
    user.active = body.active
    if not body.active:
        revoke_sessions(db, user.id)
    audit(
        db,
        request,
        "platform.user_activated" if body.active else "platform.user_deactivated",
        "user",
        actor=account.user.id,
        record=user.id,
    )
    db.commit()
    return {**fields(user, ("id", "name", "email", "active")), "verified": bool(user.verified_at)}


@router.get("/roles")
def roles(db: DB, page: Pagination, _account=require_platform("platform.roles.view")):
    return page.run(
        db,
        select(Role).where(Role.scope == "platform").order_by(Role.name, Role.id),
        lambda role: {
            **fields(role, ("id", "name", "code")),
            "permissions": sorted(role_permissions(db, [role.id], "PLATFORM")),
        },
    )


@router.get("/audit")
def audit_list(db: DB, page: Pagination, _account=require_platform("platform.audit.view")):
    return page.run(db, platform_events(), event_view)
