from sqlalchemy import select

from app.modules.operations.access import PERMISSIONS
from app.modules.roles.models import (
    MembershipRole,
    Permission,
    PlatformUserRole,
    Role,
    RolePermission,
)

PLATFORM = {
    "platform.dashboard.view",
    "platform.tenants.view",
    "platform.tenants.create",
    "platform.tenants.update",
    "platform.tenants.suspend",
    "platform.users.manage",
    "platform.roles.view",
    "platform.audit.view",
    "platform.plans.view",
    "platform.plans.manage",
    "platform.plans.publish",
    "platform.subscriptions.view",
    "platform.subscriptions.manage",
    "platform.billing.view",
    "platform.billing.manage",
    "platform.payments.view",
    "platform.payments.create",
    "platform.payments.confirm",
    "platform.payments.void",
    "platform.payments.refund",
    "platform.notifications.view",
    "platform.notifications.manage",
    "platform.smtp.manage",
    "platform.smtp.test",
    "platform.email_templates.manage",
    "platform.support.view",
    "platform.support.manage",
    "platform.reports.view",
    "platform.reports.export",
    "platform.backups.view",
    "platform.backups.create",
    "platform.backups.download",
    "platform.backups.restore",
    "platform.settings.manage",
    "platform.sessions.revoke",
}
TENANT = {
    "tenant.dashboard.view",
    "tenant.settings.view",
    "tenant.settings.manage",
    "tenant.users.view",
    "tenant.users.create",
    "tenant.users.update",
    "tenant.users.deactivate",
    "tenant.roles.view",
    "tenant.roles.manage",
    "tenant.branches.view",
    "tenant.branches.manage",
    "tenant.audit.view",
    "tenant.subscription.view",
    "tenant.subscription.request_change",
    "tenant.billing.view",
    "tenant.payments.view",
    "tenant.payments.submit_proof",
    "tenant.support.create",
    "tenant.support.view",
    "tenant.support.reply",
    "tenant.notifications.view",
}
TENANT.update(PERMISSIONS)
DASHBOARD = {"tenant.dashboard.view", "tenant.branches.view", "tenant.notifications.view"}
DESK = {
    permission
    for permission in PERMISSIONS
    if permission.split(".")[1] in {"calendar", "appointments", "waitlist"}
    and ".deposits." not in permission
    and not permission.endswith(".export")
} | {"tenant.customers.view", "tenant.customers.create", "tenant.services.view"}
OWN_AGENDA = {
    "tenant.calendar.view_own",
    "tenant.appointments.view",
    "tenant.appointments.start",
    "tenant.appointments.complete",
    "tenant.appointments.history.view",
}
CASHIER = {
    "tenant.pos.view",
    "tenant.sales.view",
    "tenant.sales.create",
    "tenant.sales.checkout",
    "tenant.sales.discount",
    "tenant.sales.price.request",
    "tenant.cash_register.view",
    "tenant.cash_register.open",
    "tenant.cash_register.close",
    "tenant.cash_register.count",
    "tenant.receipts.view",
    "tenant.receipts.print",
    "tenant.customers.view",
    "tenant.tips.manage",
    "tenant.inventory.fulfill",
}
STOCK = {
    f"tenant.inventory.{action}"
    for action in ("view", "purchases", "suppliers", "receive", "transfer", "count", "fulfill")
}
TENANT_ROLES = {
    "OWNER": ("Propietario", TENANT),
    "ADMIN": ("Administrador", TENANT),
    "BRANCH_MANAGER": (
        "Gerente de sucursal",
        DASHBOARD | DESK | CASHIER | STOCK | {"tenant.audit.view"},
    ),
    "RECEPTIONIST": ("Recepcionista", DASHBOARD | DESK),
    "SPECIALIST": ("Especialista", DASHBOARD | OWN_AGENDA | {"tenant.commissions.view_own"}),
    "CASHIER": ("Cajero", DASHBOARD | CASHIER),
    "INVENTORY_MANAGER": ("Responsable de inventario", DASHBOARD | STOCK),
    "ACCOUNTANT": (
        "Contador",
        DASHBOARD
        | {
            "tenant.finance.view",
            "tenant.financial_reports.view",
            "tenant.receivables.view",
            "tenant.inventory.view",
            "tenant.inventory.pay",
            "tenant.inventory.reports",
        },
    ),
    "CUSTOMER": ("Cliente", set()),
}
PLATFORM_ROLES = {
    "SUPER_ADMIN": ("Superadministrador", PLATFORM),
    "PLATFORM_ADMIN": (
        "Administrador de plataforma",
        PLATFORM
        - {
            "platform.users.manage",
            "platform.sessions.revoke",
            "platform.backups.download",
            "platform.backups.restore",
            "platform.smtp.manage",
            "platform.smtp.test",
            "platform.settings.manage",
            "platform.payments.refund",
        },
    ),
    "PLATFORM_SUPPORT": (
        "Soporte de plataforma",
        {
            "platform.dashboard.view",
            "platform.notifications.view",
            "platform.support.view",
            "platform.support.manage",
        },
    ),
}


def role_permissions(db, role_ids, kind):
    return set(
        db.scalars(
            select(Permission.key)
            .join(RolePermission, RolePermission.permission_id == Permission.id)
            .where(RolePermission.role_id.in_(role_ids), Permission.kind == kind)
        )
    )


def platform_roles(db, user_id):
    return list(
        db.scalars(
            select(Role)
            .join(PlatformUserRole, PlatformUserRole.role_id == Role.id)
            .where(PlatformUserRole.user_id == user_id, Role.scope == "platform")
        )
    )


def member_roles(db, member):
    return list(
        db.scalars(
            select(Role)
            .join(MembershipRole, MembershipRole.role_id == Role.id)
            .where(
                MembershipRole.tenant_id == member.tenant_id,
                MembershipRole.membership_id == member.id,
            )
        )
    )


def platform_mfa_required(db, user_id):
    from app.core.config import settings

    return settings().secure and any(
        role.code == "SUPER_ADMIN" for role in platform_roles(db, user_id)
    )


def replace_permissions(db, role, keys):
    from sqlalchemy import delete

    db.execute(delete(RolePermission).where(RolePermission.role_id == role.id))
    permissions = db.scalars(
        select(Permission).where(Permission.kind == role.kind, Permission.key.in_(keys))
    )
    db.add_all(RolePermission(role_id=role.id, permission_id=p.id) for p in permissions)


def seed_catalog(db, tenant_id=None):
    scope = tenant_id or "platform"
    kind = "TENANT" if tenant_id else "PLATFORM"
    keys = TENANT | PLATFORM
    existing = set(db.scalars(select(Permission.key)))
    db.add_all(
        Permission(key=key, kind=key.partition(".")[0].upper()) for key in sorted(keys - existing)
    )
    db.flush()
    roles = TENANT_ROLES if tenant_id else PLATFORM_ROLES
    for code, (name, permissions) in roles.items():
        role = db.scalar(select(Role).where(Role.scope == scope, Role.code == code))
        if role is None:
            role = Role(
                tenant_id=tenant_id, scope=scope, kind=kind, code=code, name=name, built_in=True
            )
            db.add(role)
            db.flush()
        if role.built_in and role_permissions(db, [role.id], kind) != permissions:
            replace_permissions(db, role, permissions)
