from datetime import date, datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    CheckConstraint,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, Entity, Updated, UTCDateTime
from app.modules.pos.models import Scope


class CatalogEntry(Base, Updated):
    __tablename__ = "inventory_catalog_entries"
    __table_args__ = (UniqueConstraint("tenant_id", "kind", "code"),)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"))
    kind: Mapped[str] = mapped_column(String(20))
    code: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(150))
    active: Mapped[bool] = mapped_column(default=True)


class Item(Base, Updated):
    __tablename__ = "inventory_items"
    __table_args__ = (
        UniqueConstraint("tenant_id", "product_id"),
        UniqueConstraint("tenant_id", "material_id"),
    )
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"))
    product_id: Mapped[str] = mapped_column(ForeignKey("products.id"))
    material_id: Mapped[str | None] = mapped_column(ForeignKey("material_catalog.id"))
    unit_id: Mapped[str] = mapped_column(ForeignKey("inventory_catalog_entries.id"))
    category_id: Mapped[str | None] = mapped_column(ForeignKey("inventory_catalog_entries.id"))
    brand_id: Mapped[str | None] = mapped_column(ForeignKey("inventory_catalog_entries.id"))
    lot_required: Mapped[bool]
    minimum_milli: Mapped[int] = mapped_column(BigInteger)
    conversions: Mapped[dict] = mapped_column(JSON)


class Warehouse(Base, Updated, Scope):
    __tablename__ = "inventory_warehouses"
    __table_args__ = (UniqueConstraint("tenant_id", "branch_id", "code"),)
    code: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(150))
    kind: Mapped[str] = mapped_column(String(20))
    active: Mapped[bool] = mapped_column(default=True)


class Opening(Base, Updated, Scope):
    __tablename__ = "inventory_openings"
    __table_args__ = (UniqueConstraint("tenant_id", "branch_id"),)
    effective_on: Mapped[date]
    currency: Mapped[str] = mapped_column(String(3))
    lines: Mapped[list] = mapped_column(JSON)
    note: Mapped[str] = mapped_column(String(500))
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    confirmed_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    confirmed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    version: Mapped[int] = mapped_column(default=1)


class Lot(Base, Updated):
    __tablename__ = "inventory_lots"
    __table_args__ = (UniqueConstraint("tenant_id", "item_id", "code"),)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"))
    item_id: Mapped[str] = mapped_column(ForeignKey("inventory_items.id"))
    code: Mapped[str] = mapped_column(String(80))
    expires_on: Mapped[date | None]
    blocked: Mapped[bool] = mapped_column(default=False)


class StockMove(Base, Entity, Scope):
    __tablename__ = "inventory_movements"
    __table_args__ = (
        UniqueConstraint("tenant_id", "event_key"),
        Index("ix_inventory_movements_stock", "tenant_id", "warehouse_id", "item_id", "lot_id"),
        Index("ix_inventory_movements_history", "tenant_id", "branch_id", "created_at", "id"),
        CheckConstraint(
            "(quantity_milli > 0 AND value_minor >= 0) OR "
            "(quantity_milli < 0 AND value_minor <= 0)",
            name="signed_amounts",
        ),
    )
    warehouse_id: Mapped[str] = mapped_column(ForeignKey("inventory_warehouses.id"))
    item_id: Mapped[str] = mapped_column(ForeignKey("inventory_items.id"))
    lot_id: Mapped[str | None] = mapped_column(ForeignKey("inventory_lots.id"))
    event_key: Mapped[str] = mapped_column(String(240))
    kind: Mapped[str] = mapped_column(String(32))
    origin_id: Mapped[str] = mapped_column(String(36))
    line_key: Mapped[str] = mapped_column(String(100))
    quantity_milli: Mapped[int] = mapped_column(BigInteger)
    value_minor: Mapped[int] = mapped_column(BigInteger)
    balance_milli: Mapped[int] = mapped_column(BigInteger)
    balance_minor: Mapped[int] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(String(3))
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    note: Mapped[str] = mapped_column(String(500))


class Supplier(Base, Updated):
    __tablename__ = "inventory_suppliers"
    __table_args__ = (UniqueConstraint("tenant_id", "code"),)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"))
    code: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(150))
    active: Mapped[bool] = mapped_column(default=True)
    data: Mapped[dict] = mapped_column(JSON)


class Document(Base, Updated, Scope):
    __tablename__ = "inventory_documents"
    __table_args__ = (
        Index("ix_inventory_documents_scope", "tenant_id", "branch_id", "kind", "status"),
    )
    kind: Mapped[str] = mapped_column(String(24))
    status: Mapped[str] = mapped_column(String(24))
    version: Mapped[int] = mapped_column(default=1)
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    supplier_id: Mapped[str | None] = mapped_column(ForeignKey("inventory_suppliers.id"))
    destination_branch_id: Mapped[str | None] = mapped_column(ForeignKey("branches.id"))
    data: Mapped[dict] = mapped_column(JSON)


class DocumentEvent(Base, Entity, Scope):
    __tablename__ = "inventory_document_events"
    __table_args__ = (UniqueConstraint("document_id", "version"),)
    document_id: Mapped[str] = mapped_column(ForeignKey("inventory_documents.id"))
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(30))
    version: Mapped[int]
    data: Mapped[dict] = mapped_column(JSON)


class Payable(Base, Updated, Scope):
    __tablename__ = "inventory_payables"
    __table_args__ = (UniqueConstraint("tenant_id", "supplier_id", "invoice"),)
    supplier_id: Mapped[str] = mapped_column(ForeignKey("inventory_suppliers.id"))
    document_id: Mapped[str] = mapped_column(ForeignKey("inventory_documents.id"))
    receipt_id: Mapped[str] = mapped_column(ForeignKey("inventory_document_events.id"), unique=True)
    invoice: Mapped[str] = mapped_column(String(80))
    currency: Mapped[str] = mapped_column(String(3))
    total_minor: Mapped[int] = mapped_column(BigInteger)
    due_on: Mapped[date]


class SupplierPayment(Base, Entity, Scope):
    __tablename__ = "inventory_supplier_payments"
    __table_args__ = (
        UniqueConstraint("payable_id", "reference"),
        CheckConstraint("amount_minor > 0", name="positive_amount"),
    )
    payable_id: Mapped[str] = mapped_column(ForeignKey("inventory_payables.id"))
    cash_session_id: Mapped[str | None] = mapped_column(ForeignKey("cash_sessions.id"))
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    reference: Mapped[str] = mapped_column(String(100))
    method: Mapped[str] = mapped_column(String(24))
    amount_minor: Mapped[int] = mapped_column(BigInteger)


class Fulfillment(Base, Entity, Scope):
    __tablename__ = "inventory_fulfillments"
    __table_args__ = (UniqueConstraint("tenant_id", "kind", "source_id"),)
    kind: Mapped[str] = mapped_column(String(24))
    source_id: Mapped[str] = mapped_column(String(80))
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    snapshot: Mapped[dict] = mapped_column(JSON)


class Reservation(Base, Updated, Scope):
    __tablename__ = "inventory_reservations"
    __table_args__ = (
        UniqueConstraint("tenant_id", "sale_line_id"),
        Index("ix_inventory_reservations_stock", "tenant_id", "warehouse_id", "item_id", "status"),
        CheckConstraint("quantity_milli > 0", name="positive_quantity"),
    )
    warehouse_id: Mapped[str] = mapped_column(ForeignKey("inventory_warehouses.id"))
    item_id: Mapped[str] = mapped_column(ForeignKey("inventory_items.id"))
    sale_line_id: Mapped[str | None] = mapped_column(
        ForeignKey("sale_lines.id", ondelete="SET NULL")
    )
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    quantity_milli: Mapped[int] = mapped_column(BigInteger)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime())
    status: Mapped[str] = mapped_column(String(20))
