from sqlalchemy import JSON, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, Updated


class OperationalRecord(Updated):
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), index=True)
    name: Mapped[str] = mapped_column(String(150))
    state: Mapped[str] = mapped_column(String(16), default="ACTIVE")
    data: Mapped[dict] = mapped_column(JSON, default=dict)


class Category(Base, OperationalRecord):
    __tablename__ = "service_categories"
    __table_args__ = (UniqueConstraint("tenant_id", "name"),)


class Service(Base, OperationalRecord):
    __tablename__ = "services"
    __table_args__ = (UniqueConstraint("tenant_id", "code"),)
    code: Mapped[str] = mapped_column(String(40))


class Addon(Base, OperationalRecord):
    __tablename__ = "service_addons"
    __table_args__ = (UniqueConstraint("tenant_id", "name"),)


class Package(Base, OperationalRecord):
    __tablename__ = "service_packages"
    __table_args__ = (UniqueConstraint("tenant_id", "name"),)


class Employee(Base, OperationalRecord):
    __tablename__ = "employees"
    __table_args__ = (
        UniqueConstraint("tenant_id", "code"),
        UniqueConstraint("tenant_id", "membership_id"),
    )
    code: Mapped[str] = mapped_column(String(40))
    membership_id: Mapped[str | None] = mapped_column(ForeignKey("tenant_memberships.id"))


class Customer(Base, OperationalRecord):
    __tablename__ = "customers"
    __table_args__ = (UniqueConstraint("tenant_id", "code"),)
    code: Mapped[str] = mapped_column(String(40))


class Resource(Base, OperationalRecord):
    __tablename__ = "resources"
    __table_args__ = (UniqueConstraint("tenant_id", "branch_id", "code"),)
    branch_id: Mapped[str] = mapped_column(ForeignKey("branches.id"), index=True)
    code: Mapped[str] = mapped_column(String(40))


class Policy(Base, OperationalRecord):
    __tablename__ = "operational_policies"
    __table_args__ = (UniqueConstraint("tenant_id", "name"),)


class Material(Base, OperationalRecord):
    __tablename__ = "material_catalog"
    __table_args__ = (UniqueConstraint("tenant_id", "code"),)
    code: Mapped[str] = mapped_column(String(40))


class Commission(Base, OperationalRecord):
    __tablename__ = "commission_rules"


class MediaFolder(Base, OperationalRecord):
    __tablename__ = "media_folders"
    __table_args__ = (UniqueConstraint("tenant_id", "name"),)


class MediaAsset(Base, OperationalRecord):
    __tablename__ = "media_assets"
    file_id: Mapped[str] = mapped_column(ForeignKey("private_files.id"), unique=True)


class CustomerEntry(Base, OperationalRecord):
    __tablename__ = "customer_entries"
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.id"), index=True)
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    kind: Mapped[str] = mapped_column(String(20), index=True)


class Gallery(Base, OperationalRecord):
    __tablename__ = "galleries"
    __table_args__ = (UniqueConstraint("tenant_id", "name"),)


class Reference(Base, OperationalRecord):
    __tablename__ = "operational_catalog_entries"
    __table_args__ = (
        UniqueConstraint("tenant_id", "kind", "name_key"),
        UniqueConstraint("tenant_id", "kind", "code"),
    )
    kind: Mapped[str] = mapped_column(String(24))
    name_key: Mapped[str] = mapped_column(String(180))
    code: Mapped[str] = mapped_column(String(40))
