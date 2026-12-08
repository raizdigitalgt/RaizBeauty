from datetime import date, datetime

from sqlalchemy import JSON, CheckConstraint, ForeignKey, Index, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, Entity, Updated, UTCDateTime


class Scope:
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"))
    branch_id: Mapped[str] = mapped_column(ForeignKey("branches.id"))


class FinancialApproval(Base, Updated, Scope):
    __tablename__ = "financial_approvals"
    __table_args__ = (
        Index("ix_financial_approvals_scope", "tenant_id", "branch_id", "status"),
        CheckConstraint(
            "(sale_id IS NOT NULL) + (cash_session_id IS NOT NULL) + (finance_entry_id IS NOT NULL) = 1",
            name="single_target",
        ),
    )
    sale_id: Mapped[str | None] = mapped_column(ForeignKey("sales.id"))
    cash_session_id: Mapped[str | None] = mapped_column(ForeignKey("cash_sessions.id"))
    finance_entry_id: Mapped[str | None] = mapped_column(ForeignKey("sale_finance_entries.id"))
    requester_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    reviewer_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    status: Mapped[str] = mapped_column(String(16), default="PENDING")
    operation: Mapped[str] = mapped_column(String(24))
    fingerprint: Mapped[str] = mapped_column(String(64))
    version: Mapped[int]
    description: Mapped[dict] = mapped_column(JSON)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime())


class FinancialAttachment(Base, Entity):
    __tablename__ = "financial_attachments"
    __table_args__ = (UniqueConstraint("tenant_id", "kind", "source_id"),)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"))
    kind: Mapped[str] = mapped_column(String(16))
    source_id: Mapped[str] = mapped_column(String(36))
    file_id: Mapped[str] = mapped_column(ForeignKey("private_files.id"), unique=True)


class ReceivableAdjustment(Base, Entity):
    __tablename__ = "receivable_adjustments"
    sale_id: Mapped[str] = mapped_column(ForeignKey("sales.id"), index=True)
    approval_id: Mapped[str] = mapped_column(ForeignKey("financial_approvals.id"), unique=True)
    amount_minor: Mapped[int]
    reason: Mapped[str] = mapped_column(String(500))


class Product(Base, Updated):
    __tablename__ = "products"
    __table_args__ = (UniqueConstraint("tenant_id", "code"), UniqueConstraint("tenant_id", "sku"))
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"))
    code: Mapped[str] = mapped_column(String(40))
    sku: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(150))
    data: Mapped[dict] = mapped_column(JSON)


class Sale(Base, Updated, Scope):
    __tablename__ = "sales"
    __table_args__ = (
        Index("ix_sales_scope_date", "tenant_id", "branch_id", "created_at"),
        UniqueConstraint("tenant_id", "branch_id", "code"),
        CheckConstraint(
            "total_minor >= 0 AND paid_minor >= 0 AND deposit_minor >= 0 AND refunded_minor >= 0",
            name="amounts",
        ),
    )
    appointment_id: Mapped[str | None] = mapped_column(ForeignKey("appointments.id"), unique=True)
    customer_id: Mapped[str | None] = mapped_column(ForeignKey("customers.id"))
    actor_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    code: Mapped[str] = mapped_column(String(32))
    origin: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(24), default="OPEN")
    currency: Mapped[str] = mapped_column(String(3))
    total_minor: Mapped[int] = mapped_column(default=0)
    paid_minor: Mapped[int] = mapped_column(default=0)
    deposit_minor: Mapped[int] = mapped_column(default=0)
    refunded_minor: Mapped[int] = mapped_column(default=0)
    discount_minor: Mapped[int] = mapped_column(default=0)
    tip_minor: Mapped[int] = mapped_column(default=0)
    due_on: Mapped[date | None]
    finalized_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    notes: Mapped[str] = mapped_column(String(1000), default="")
    version: Mapped[int] = mapped_column(default=1)


class Line(Base, Entity):
    __tablename__ = "sale_lines"
    __table_args__ = (
        CheckConstraint("quantity > 0 AND unit_minor >= 0 AND total_minor >= 0", name="amounts"),
    )
    sale_id: Mapped[str] = mapped_column(ForeignKey("sales.id"), index=True)
    step_id: Mapped[str | None] = mapped_column(ForeignKey("appointment_services.id"), unique=True)
    service_id: Mapped[str | None] = mapped_column(ForeignKey("services.id"))
    product_id: Mapped[str | None] = mapped_column(ForeignKey("products.id"))
    specialist_id: Mapped[str | None] = mapped_column(ForeignKey("employees.id"))
    quantity: Mapped[int]
    unit_minor: Mapped[int]
    total_minor: Mapped[int]
    discount_minor: Mapped[int] = mapped_column(default=0)
    snapshot: Mapped[dict] = mapped_column(JSON)


class PaymentMethod(Base, Updated):
    __tablename__ = "sale_payment_methods"
    __table_args__ = (UniqueConstraint("tenant_id", "code"),)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"))
    code: Mapped[str] = mapped_column(String(32))
    data: Mapped[dict] = mapped_column(JSON)


class Register(Base, Updated, Scope):
    __tablename__ = "cash_registers"
    __table_args__ = (UniqueConstraint("tenant_id", "branch_id", "code"),)
    code: Mapped[str] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(100))
    data: Mapped[dict] = mapped_column(JSON)


class CashSession(Base, Updated, Scope):
    __tablename__ = "cash_sessions"
    __table_args__ = (
        Index(
            "uq_open_cash_register",
            "register_id",
            unique=True,
            sqlite_where=text("closed_at IS NULL"),
        ),
    )
    register_id: Mapped[str] = mapped_column(ForeignKey("cash_registers.id"), index=True)
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    currency: Mapped[str] = mapped_column(String(3))
    closed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    closing: Mapped[dict | None] = mapped_column(JSON)
    closing_review: Mapped[dict | None] = mapped_column(JSON)


class Movement(Base, Entity, Scope):
    __tablename__ = "cash_movements"
    __table_args__ = (CheckConstraint("amount_minor != 0", name="nonzero"),)
    session_id: Mapped[str] = mapped_column(ForeignKey("cash_sessions.id"), index=True)
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    amount_minor: Mapped[int]
    kind: Mapped[str] = mapped_column(String(24))
    reference: Mapped[str | None] = mapped_column(String(40))
    note: Mapped[str] = mapped_column(String(500), default="")


class CashCount(Base, Entity):
    __tablename__ = "cash_counts"
    session_id: Mapped[str] = mapped_column(ForeignKey("cash_sessions.id"), index=True)
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    expected_minor: Mapped[int]
    counted_minor: Mapped[int]
    final: Mapped[bool]
    snapshot: Mapped[dict] = mapped_column(JSON)


class Payment(Base, Updated):
    __tablename__ = "sale_payments"
    __table_args__ = (CheckConstraint("amount_minor > 0 AND change_minor >= 0", name="amounts"),)
    sale_id: Mapped[str] = mapped_column(ForeignKey("sales.id"), index=True)
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    session_id: Mapped[str | None] = mapped_column(ForeignKey("cash_sessions.id"))
    file_id: Mapped[str | None] = mapped_column(ForeignKey("private_files.id"))
    amount_minor: Mapped[int]
    change_minor: Mapped[int] = mapped_column(default=0)
    method: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(16))
    reference: Mapped[str] = mapped_column(String(64), default="")
    confirmed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


class DepositApplication(Base, Entity):
    __tablename__ = "sale_deposit_applications"
    deposit_id: Mapped[str] = mapped_column(ForeignKey("appointment_deposits.id"), index=True)
    sale_id: Mapped[str] = mapped_column(ForeignKey("sales.id"), index=True)
    amount_minor: Mapped[int]


class DepositRecognition(Base, Entity):
    __tablename__ = "sale_deposit_recognitions"
    deposit_id: Mapped[str] = mapped_column(ForeignKey("appointment_deposits.id"), unique=True)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"))
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    amount_minor: Mapped[int]
    note: Mapped[str] = mapped_column(String(500))


class FundCorrection(Base, Entity):
    __tablename__ = "sale_fund_corrections"
    sale_id: Mapped[str] = mapped_column(ForeignKey("sales.id"), index=True)
    target_sale_id: Mapped[str | None] = mapped_column(ForeignKey("sales.id"))
    approval_id: Mapped[str] = mapped_column(ForeignKey("financial_approvals.id"), unique=True)
    payment_id: Mapped[str | None] = mapped_column(ForeignKey("sale_payments.id"))
    application_id: Mapped[str | None] = mapped_column(ForeignKey("sale_deposit_applications.id"))
    recognition_id: Mapped[str | None] = mapped_column(ForeignKey("sale_deposit_recognitions.id"))
    kind: Mapped[str] = mapped_column(String(24))
    amount_minor: Mapped[int]
    snapshot: Mapped[dict] = mapped_column(JSON)


class Sequence(Base):
    __tablename__ = "sale_sequences"
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), primary_key=True)
    branch_id: Mapped[str] = mapped_column(ForeignKey("branches.id"), primary_key=True)
    kind: Mapped[str] = mapped_column(String(8), primary_key=True)
    number: Mapped[int]


class Receipt(Base, Entity, Scope):
    __tablename__ = "sale_receipts"
    __table_args__ = (UniqueConstraint("tenant_id", "branch_id", "code"),)
    sale_id: Mapped[str | None] = mapped_column(ForeignKey("sales.id"), index=True)
    code: Mapped[str] = mapped_column(String(32))
    kind: Mapped[str] = mapped_column(String(12))
    source_id: Mapped[str | None] = mapped_column(String(36))
    snapshot: Mapped[dict] = mapped_column(JSON)


class FinanceEntry(Base, Entity, Scope):
    __tablename__ = "sale_finance_entries"
    __table_args__ = (Index("ix_sale_finance_period", "tenant_id", "branch_id", "created_at"),)
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    session_id: Mapped[str | None] = mapped_column(ForeignKey("cash_sessions.id"))
    file_id: Mapped[str | None] = mapped_column(ForeignKey("private_files.id"))
    original_id: Mapped[str | None] = mapped_column(
        ForeignKey("sale_finance_entries.id"), unique=True
    )
    kind: Mapped[str] = mapped_column(String(12))
    currency: Mapped[str] = mapped_column(String(3))
    amount_minor: Mapped[int]
    data: Mapped[dict] = mapped_column(JSON)


class Settlement(Base, Entity, Scope):
    __tablename__ = "sale_settlements"
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    employee_id: Mapped[str] = mapped_column(ForeignKey("employees.id"))
    status: Mapped[str] = mapped_column(String(16))
    currency: Mapped[str] = mapped_column(String(3))
    snapshot: Mapped[dict] = mapped_column(JSON)


class Earning(Base, Entity, Scope):
    __tablename__ = "sale_earnings"
    __table_args__ = (
        UniqueConstraint("line_id", "kind"),
        Index("ix_sale_earnings_scope", "tenant_id", "branch_id", "employee_id"),
    )
    sale_id: Mapped[str] = mapped_column(ForeignKey("sales.id"))
    line_id: Mapped[str | None] = mapped_column(ForeignKey("sale_lines.id"))
    employee_id: Mapped[str | None] = mapped_column(ForeignKey("employees.id"))
    settlement_id: Mapped[str | None] = mapped_column(ForeignKey("sale_settlements.id"))
    kind: Mapped[str] = mapped_column(String(16))
    currency: Mapped[str] = mapped_column(String(3))
    amount_minor: Mapped[int]
    snapshot: Mapped[dict] = mapped_column(JSON)


class Refund(Base, Entity):
    __tablename__ = "sale_refunds"
    sale_id: Mapped[str] = mapped_column(ForeignKey("sales.id"), index=True)
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    session_id: Mapped[str | None] = mapped_column(ForeignKey("cash_sessions.id"))
    amount_minor: Mapped[int]
    method: Mapped[str] = mapped_column(String(32))
    snapshot: Mapped[dict] = mapped_column(JSON)
