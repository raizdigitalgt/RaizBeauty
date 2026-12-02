from sqlalchemy import CheckConstraint, ForeignKey, ForeignKeyConstraint, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, Entity


class Role(Base, Entity):
    __tablename__ = "roles"
    __table_args__ = (
        UniqueConstraint("scope", "code"),
        UniqueConstraint("scope", "id"),
        CheckConstraint(
            "(kind = 'PLATFORM' AND scope = 'platform' AND tenant_id IS NULL) OR "
            "(kind = 'TENANT' AND tenant_id IS NOT NULL AND scope = tenant_id)",
            name="scope",
        ),
    )

    tenant_id: Mapped[str | None] = mapped_column(ForeignKey("tenants.id"))
    scope: Mapped[str] = mapped_column(String(36))
    kind: Mapped[str] = mapped_column(String(8))
    code: Mapped[str] = mapped_column(String(50))
    name: Mapped[str] = mapped_column(String(80))
    built_in: Mapped[bool] = mapped_column(default=False)


class Permission(Base, Entity):
    __tablename__ = "permissions"
    __table_args__ = (UniqueConstraint("kind", "key"),)

    key: Mapped[str] = mapped_column(String(90))
    kind: Mapped[str] = mapped_column(String(8))


class RolePermission(Base, Entity):
    __tablename__ = "role_permissions"
    __table_args__ = (UniqueConstraint("role_id", "permission_id"),)

    role_id: Mapped[str] = mapped_column(ForeignKey("roles.id"))
    permission_id: Mapped[str] = mapped_column(ForeignKey("permissions.id"))


class MembershipRole(Base, Entity):
    __tablename__ = "membership_roles"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "membership_id"],
            ["tenant_memberships.tenant_id", "tenant_memberships.id"],
        ),
        ForeignKeyConstraint(["tenant_id", "role_id"], ["roles.scope", "roles.id"]),
        UniqueConstraint("tenant_id", "membership_id", "role_id"),
    )

    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"))
    membership_id: Mapped[str] = mapped_column(String(36))
    role_id: Mapped[str] = mapped_column(String(36))


class PlatformUserRole(Base, Entity):
    __tablename__ = "platform_user_roles"
    __table_args__ = (
        ForeignKeyConstraint(["scope", "role_id"], ["roles.scope", "roles.id"]),
        CheckConstraint("scope = 'platform'", name="scope"),
        UniqueConstraint("user_id", "role_id"),
    )

    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    role_id: Mapped[str] = mapped_column(String(36))
    scope: Mapped[str] = mapped_column(String(36), default="platform")
