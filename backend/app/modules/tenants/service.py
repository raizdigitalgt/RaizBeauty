from secrets import token_urlsafe
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import func, select

from app.core.security import passwords
from app.modules.auth.invitations import new_invitation
from app.modules.roles.models import MembershipRole, Role
from app.modules.roles.policy import seed_catalog
from app.modules.tenants.models import Branch, Tenant, TenantMembership, TenantSettings
from app.modules.users.models import User

CONTACT = ("name", "email", "phone", "address", "department", "municipality", "timezone")


def fields(row, keys):
    return {key: getattr(row, key) for key in keys}


def tenant_view(row):
    return fields(
        row,
        CONTACT
        + (
            "id",
            "legal_name",
            "nit",
            "slug",
            "business_type",
            "country",
            "logo_url",
            "currency",
            "language",
            "status",
            "is_demo",
            "created_at",
            "updated_at",
        ),
    )


def branch_view(row):
    return {
        **fields(row, CONTACT + ("id", "code", "active", "created_at", "updated_at")),
        "is_primary": bool(row.is_primary),
    }


def create_tenant(db, values, branch_name):
    tenant = Tenant(**values)
    db.add(tenant)
    db.flush()
    contact = fields(tenant, CONTACT)
    contact["name"] = branch_name
    branch = Branch(**contact, tenant_id=tenant.id, code="PRINCIPAL", is_primary=True)
    db.add_all([branch, TenantSettings(tenant_id=tenant.id)])
    seed_catalog(db, tenant.id)
    db.flush()
    return tenant, branch


def get_role(db, scope, code):
    return db.scalar(select(Role).where(Role.scope == scope, Role.code == code))


def invite(db, tenant_id, name, email, actor_id, roles, all_branches):
    user = db.scalar(select(User).where(User.email == email.lower()).with_for_update())
    if user is None:
        user = User(
            email=email.lower(),
            name=name,
            username=f"u-{uuid4().hex}",
            password_hash=passwords.hash(token_urlsafe(32)),
        )
        db.add(user)
        db.flush()
    if db.scalar(
        select(TenantMembership.id).where(
            TenantMembership.tenant_id == tenant_id,
            TenantMembership.user_id == user.id,
        )
    ):
        raise HTTPException(409, "Ya existe una membresía para este correo.")
    member = TenantMembership(
        tenant_id=tenant_id, user_id=user.id, active=False, all_branches=all_branches
    )
    db.add(member)
    db.flush()
    db.add_all(
        MembershipRole(tenant_id=tenant_id, membership_id=member.id, role_id=r) for r in roles
    )
    row, token = new_invitation(db, member, actor_id)
    return member, row, token


def change(row, data):
    for key, value in data.items():
        setattr(row, key, value)


def count(db, model, *conditions):
    return db.scalar(select(func.count(model.id)).where(*conditions))
