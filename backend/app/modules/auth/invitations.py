from datetime import timedelta
from secrets import token_urlsafe

from fastapi import HTTPException
from sqlalchemy import select, update

from app.core.config import settings
from app.core.security import digest
from app.database.base import utcnow
from app.modules.auth.delivery import DeliveryStatus
from app.modules.auth.models import UserInvitation
from app.modules.communications.service import smtp_available
from app.modules.roles.policy import member_roles
from app.modules.settings.models import PlatformSettings
from app.modules.tenants.models import Tenant, TenantMembership
from app.modules.users.models import User

INVITATION_SUBJECT = "Invitación a Raíz Beauty"
INVITATION_ROUTE = "/invitacion"
INVITABLE_TENANT_STATES = {"ACTIVE", "PENDING"}


def cancel_invites(db, tenant_id, member_id):
    db.execute(
        update(UserInvitation)
        .where(
            UserInvitation.tenant_id == tenant_id,
            UserInvitation.membership_id == member_id,
            UserInvitation.used_at.is_(None),
            UserInvitation.revoked_at.is_(None),
            UserInvitation.expires_at > utcnow(),
        )
        .values(revoked_at=utcnow())
    )


def new_invitation(db, member, actor_id):
    cancel_invites(db, member.tenant_id, member.id)
    raw = token_urlsafe(32)
    security = db.scalar(select(PlatformSettings).where(PlatformSettings.key == "security"))
    ttl = security.value["invitation_hours"] if security else settings().invitation_ttl_hours
    row = UserInvitation(
        digest=digest(raw),
        tenant_id=member.tenant_id,
        membership_id=member.id,
        invited_by=actor_id,
        expires_at=utcnow() + timedelta(hours=ttl),
        delivery_status=DeliveryStatus.NOT_REQUESTED
        if smtp_available(db)
        else DeliveryStatus.NOT_CONFIGURED,
    )
    db.add(row)
    return row, raw


def invitation_status(row, now):
    if row.used_at:
        return "ACCEPTED"
    if row.revoked_at:
        return "REVOKED"
    return "EXPIRED" if row.expires_at <= now else "PENDING"


def invitation_roles(db, member):
    return [
        role
        for role in member_roles(db, member)
        if role.kind == "TENANT" and role.tenant_id == member.tenant_id
    ]


def valid_invitation(db, token, *, lock=False):
    error = HTTPException(400, "El enlace no es válido o ha expirado.")
    query = select(UserInvitation).where(UserInvitation.digest == digest(token))
    tenant_id = db.scalar(query.with_only_columns(UserInvitation.tenant_id))
    if not tenant_id:
        raise error
    tenant_query = select(Tenant).where(Tenant.id == tenant_id)
    # Match the lock order used by tenant and platform invitation writers.
    if lock:
        tenant_query = tenant_query.with_for_update()
    tenant = db.scalar(tenant_query)
    if not tenant or tenant.status not in INVITABLE_TENANT_STATES:
        raise error
    row = db.scalar(query.with_for_update() if lock else query)
    if not row or invitation_status(row, utcnow()) != "PENDING":
        raise error
    member = db.scalar(
        select(TenantMembership).where(
            TenantMembership.tenant_id == tenant.id,
            TenantMembership.id == row.membership_id,
        )
    )
    if not member or member.active or not invitation_roles(db, member):
        raise error
    user_query = select(User).where(User.id == member.user_id)
    user = db.scalar(user_query.with_for_update() if lock else user_query)
    if not user or not user.active:
        raise error
    return row, tenant, member, user
