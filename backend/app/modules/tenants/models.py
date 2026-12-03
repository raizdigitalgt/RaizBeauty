from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    String,
    UniqueConstraint,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, Entity, Updated, UTCDateTime


class Contact:
    name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(254))
    phone: Mapped[str] = mapped_column(String(32))
    address: Mapped[str] = mapped_column(String(240))
    department: Mapped[str] = mapped_column(String(100))
    municipality: Mapped[str] = mapped_column(String(100))
    timezone: Mapped[str] = mapped_column(String(80), default="America/Guatemala")


class Tenant(Base, Updated, Contact):
    __tablename__ = "tenants"
    __table_args__ = (
        CheckConstraint(
            "status IN ('PENDING','ACTIVE','SUSPENDED','INACTIVE','ARCHIVED')", name="status"
        ),
    )

    legal_name: Mapped[str] = mapped_column(String(160))
    slug: Mapped[str] = mapped_column(String(80), unique=True)
    nit: Mapped[str | None] = mapped_column(String(32))
    business_type: Mapped[str] = mapped_column(String(40), index=True)
    country: Mapped[str] = mapped_column(String(2), default="GT")
    logo_url: Mapped[str | None] = mapped_column(String(500))
    currency: Mapped[str] = mapped_column(String(3), default="GTQ")
    language: Mapped[str] = mapped_column(String(12), default="es")
    status: Mapped[str] = mapped_column(String(12), default="PENDING", index=True)
    is_demo: Mapped[bool] = mapped_column(default=False)


class TenantSettings(Base, Updated):
    __tablename__ = "tenant_settings"

    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), unique=True)
    primary_color: Mapped[str] = mapped_column(String(7), default="#B784F5")
    secondary_color: Mapped[str] = mapped_column(String(7), default="#D4B5FF")
    logo_file_id: Mapped[str | None] = mapped_column(String(36))
    commercial_email: Mapped[bool] = mapped_column(default=True, server_default=true())


class Branch(Base, Updated, Contact):
    __tablename__ = "branches"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        UniqueConstraint("tenant_id", "code"),
        UniqueConstraint("tenant_id", "is_primary"),
        CheckConstraint("is_primary IS NULL OR is_primary", name="primary"),
    )

    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), index=True)
    code: Mapped[str] = mapped_column(String(24))
    active: Mapped[bool] = mapped_column(default=True)
    is_primary: Mapped[bool | None] = mapped_column()


class TenantMembership(Base, Updated):
    __tablename__ = "tenant_memberships"
    __table_args__ = (UniqueConstraint("tenant_id", "id"), UniqueConstraint("tenant_id", "user_id"))

    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    active: Mapped[bool] = mapped_column(default=True)
    all_branches: Mapped[bool] = mapped_column(default=False)
    accepted_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


class BranchMembership(Base, Entity):
    __tablename__ = "branch_memberships"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "membership_id"],
            ["tenant_memberships.tenant_id", "tenant_memberships.id"],
        ),
        ForeignKeyConstraint(["tenant_id", "branch_id"], ["branches.tenant_id", "branches.id"]),
        UniqueConstraint("tenant_id", "membership_id", "branch_id"),
    )

    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"))
    membership_id: Mapped[str] = mapped_column(String(36))
    branch_id: Mapped[str] = mapped_column(String(36))
