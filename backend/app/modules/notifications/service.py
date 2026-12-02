from sqlalchemy import select

from app.modules.notifications.models import Notification
from app.modules.roles.models import MembershipRole, Role
from app.modules.tenants.models import TenantMembership
from app.modules.users.models import User


def recipients(db, tenant_id, *, owners=False):
    statement = (
        select(TenantMembership.user_id)
        .join(User, User.id == TenantMembership.user_id)
        .where(
            TenantMembership.tenant_id == tenant_id,
            TenantMembership.active.is_(True),
            User.active.is_(True),
        )
    )
    if owners:
        statement = (
            statement.join(MembershipRole, MembershipRole.membership_id == TenantMembership.id)
            .join(
                Role,
                Role.id == MembershipRole.role_id,
            )
            .where(Role.code.in_(["OWNER", "ADMIN"]))
        )
    return set(db.scalars(statement))


def notify_owners(db, tenant_id, title, body, kind, link):
    db.add_all(
        Notification(
            tenant_id=tenant_id, user_id=user_id, title=title, body=body, kind=kind, link=link
        )
        for user_id in recipients(db, tenant_id, owners=True)
    )
