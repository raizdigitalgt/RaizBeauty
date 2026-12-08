from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, model_validator

from app.modules.operations.schemas import AddonChoice, Code
from app.shared.api import Input
from app.shared.files import Attachment

Money = Annotated[int, Field(strict=True, ge=0, le=100_000_000)]
Positive = Annotated[int, Field(strict=True, gt=0, le=100_000_000)]
Name = Annotated[str, Field(min_length=2, max_length=150)]
Reason = Annotated[str, Field(min_length=3, max_length=500)]


class Product(Input):
    code: Code
    sku: Code
    barcode: str = Field(default="", max_length=48)
    name: Name
    category: str = Field(default="", max_length=100)
    description: str = Field(default="", max_length=1000)
    price_minor: Money
    cost_minor: Money = 0
    unit: str = Field(default="unidad", max_length=30)
    branches: list[UUID] = Field(default_factory=list, max_length=25)
    state: Literal["ACTIVE", "INACTIVE", "ARCHIVED"] = "ACTIVE"
    sellable: bool = True


class Discount(Input):
    kind: Literal["FIXED", "PERCENT"]
    amount: Positive
    reason: Reason


class Line(Input):
    line_id: UUID | None = None
    service_id: UUID | None = None
    product_id: UUID | None = None
    specialist_id: UUID | None = None
    variant_code: Code | None = None
    addons: list[AddonChoice] = Field(default_factory=list, max_length=20)
    quantity: int = Field(default=1, ge=1, le=100)
    discount: Discount | None = None
    notes: str = Field(default="", max_length=500)

    @model_validator(mode="after")
    def selection(self):
        if bool(self.service_id) == bool(self.product_id):
            raise ValueError("Selecciona un producto o un servicio.")
        if self.product_id and (self.variant_code or self.addons):
            raise ValueError("El producto no admite variantes de servicio.")
        return self


class PackageLine(Input):
    package_id: UUID
    selections: list[Line] = Field(default_factory=list, max_length=20)


class Cart(Input):
    lines: list[Line] = Field(default_factory=list, max_length=40)
    customer_id: UUID | None = None
    discount: Discount | None = None
    notes: str = Field(default="", max_length=1000)
    packages: list[PackageLine] = Field(default_factory=list, max_length=10)


class Create(Cart):
    branch_id: UUID


class Version(Input):
    version: int = Field(ge=1)


class Edit(Cart, Version):
    approval_id: UUID | None = None


class PriceChange(Version):
    line_id: UUID
    unit_minor: Money
    kind: Literal["CORRECTION", "CUSTOM"]
    reason: Reason
    approval_id: UUID | None = None


class FundCorrection(Version):
    kind: Literal[
        "PAYMENT_DOCUMENT",
        "PAYMENT_REVERSE",
        "PAYMENT_REASSIGN",
        "DEPOSIT_RELEASE",
        "DEPOSIT_RECONCILIATION",
        "DEPOSIT_RETURN",
    ]
    source_id: UUID
    amount_minor: Money = 0
    target_sale_id: UUID | None = None
    target_version: int | None = Field(default=None, ge=1)
    cash_session_id: UUID | None = None
    reference: str | None = Field(default=None, max_length=64, pattern=r"^[A-Za-z0-9_./ -]*$")
    attachment: Attachment | None = None
    reason: Reason
    approval_id: UUID | None = None


class Method(Input):
    code: Code
    name: Name
    kind: Literal["CASH", "CARD", "TRANSFER", "BANK_DEPOSIT", "OTHER"]
    branches: list[UUID] = Field(default_factory=list, max_length=25)
    active: bool = True
    requires_reference: bool = False
    requires_attachment: bool = False
    requires_confirmation: bool = False


class Tender(Input):
    method: Code
    amount_minor: Positive
    tendered_minor: Money | None = None
    reference: str = Field(default="", max_length=64, pattern=r"^[A-Za-z0-9_./ -]*$")
    attachment: Attachment | None = None


class Tip(Input):
    specialist_id: UUID | None = None
    amount_minor: Positive


class Checkout(Version):
    payments: list[Tender] = Field(default_factory=list, max_length=8)
    cash_session_id: UUID | None = None
    deposit_ids: list[UUID] = Field(default_factory=list, max_length=20)
    tips: list[Tip] = Field(default_factory=list, max_length=12)
    credit_due: date | None = None
    partial: bool = False
    approval_id: UUID | None = None


class ApplyDeposit(Version):
    deposit_id: UUID
    amount_minor: Positive | None = None


class DepositReconciliation(Version):
    deposit_id: UUID


class Adjustment(Version):
    reason: Reason
    approval_id: UUID | None = None


class DueChange(Adjustment):
    due_on: date


class ReceivableAdjustment(Adjustment):
    amount_minor: Annotated[int, Field(strict=True, ge=-100_000_000, le=100_000_000)]
    attachment: Attachment | None = None


class ApprovalRequest(Input):
    operation: Literal[
        "DISCOUNT",
        "REFUND",
        "VOID",
        "DUE",
        "CREDIT",
        "RECEIVABLE_ADJUSTMENT",
        "PRICE",
        "FUND_CORRECTION",
    ]
    payload: dict


class ApprovalDecision(Input):
    decision: Literal["APPROVED", "REJECTED", "CANCELLED"]
    reason: Reason


class Reverse(Input):
    reason: Reason
    cash_session_id: UUID | None = None
    approval_id: UUID | None = None
    amount_minor: Positive | None = None


class RefundLine(Input):
    line_id: UUID
    quantity: int = Field(ge=1, le=100)


class Refund(Adjustment):
    lines: list[RefundLine] = Field(min_length=1, max_length=40)
    method: Code
    cash_session_id: UUID | None = None
    attachment: Attachment | None = None


class Register(Input):
    branch_id: UUID
    code: Code
    name: Name
    active: bool = True
    user_ids: list[UUID] = Field(default_factory=list, max_length=25)


class Open(Input):
    amount_minor: Money
    note: str = Field(default="", max_length=500)
    denominations: dict[int, int] = Field(default_factory=dict, max_length=20)


class Count(Open):
    review_version: int | None = Field(default=None, ge=1)
    approval_id: UUID | None = None


class Movement(Input):
    amount_minor: Positive
    kind: Literal["WITHDRAWAL", "FUND_IN", "ADJUSTMENT_IN", "ADJUSTMENT_OUT"]
    note: Reason


class Transfer(Input):
    source: UUID
    destination: UUID
    amount_minor: Positive
    note: Reason


class Finance(Input):
    branch_id: UUID
    amount_minor: Positive
    category: Name
    concept: Name
    method: Code
    cash_session_id: UUID | None = None
    beneficiary: str = Field(default="", max_length=150)
    note: str = Field(default="", max_length=500)
    attachment: Attachment | None = None


class Settlement(Input):
    branch_id: UUID
    employee_id: UUID
    earning_ids: list[UUID] = Field(min_length=1, max_length=100)
    method: Code
    cash_session_id: UUID | None = None
    attachment: Attachment | None = None


class Policy(Input):
    receipt_text: str = Field(default="Gracias por tu visita", max_length=250)
    receipt_business_name: str = Field(default="", max_length=120)
    receipt_address: str = Field(default="", max_length=240)
    receipt_phone: str = Field(default="", max_length=32)
    receipt_nit: str = Field(default="", max_length=32)
    receipt_policy: str = Field(default="", max_length=250)
    receipt_show_logo: bool = True
    receipt_show_nit: bool = True
    receipt_paper: Literal["THERMAL_80", "LETTER"] = "THERMAL_80"
    credit_enabled: bool = False
    discount_limit_bps: int = Field(default=1000, ge=0, le=10000)
    credit_days: int = Field(default=30, ge=1, le=365)
    credit_limit_minor: Money = 0
    credit_max_open: int = Field(default=5, ge=1, le=100)
    credit_overdue_allowed: bool = False
    credit_exceptions_allowed: bool = False
    require_refund_approval: bool = False
    require_void_approval: bool = False
    discount_role_limits: dict[str, int] = Field(default_factory=dict, max_length=20)
    credit_approval_roles: list[Code] = Field(default_factory=list, max_length=20)
    discount_line_limit_bps: int = Field(default=10000, ge=0, le=10000)
    discount_excluded_items: list[UUID] = Field(default_factory=list, max_length=100)
    cash_review_required: bool = True
    cash_tolerance_minor: Money = 100
    cash_difference_reason_required: bool = True
    cash_approval_roles: list[Code] = Field(default_factory=list, max_length=20)
    ledger_approval_required: bool = True

    @model_validator(mode="after")
    def limits(self):
        if any(not 0 <= value <= 10000 for value in self.discount_role_limits.values()):
            raise ValueError("Los límites deben estar entre 0 y 10000 puntos básicos.")
        return self
