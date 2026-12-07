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
    service_id: UUID | None = None
    product_id: UUID | None = None
    specialist_id: UUID | None = None
    variant_code: Code | None = None
    addons: list[AddonChoice] = Field(default_factory=list, max_length=20)
    quantity: int = Field(default=1, ge=1, le=100)
    discount: Discount | None = None

    @model_validator(mode="after")
    def selection(self):
        if bool(self.service_id) == bool(self.product_id):
            raise ValueError("Selecciona un producto o un servicio.")
        if self.product_id and (self.variant_code or self.addons):
            raise ValueError("El producto no admite variantes de servicio.")
        return self


class Cart(Input):
    lines: list[Line] = Field(default_factory=list, max_length=40)
    customer_id: UUID | None = None
    discount: Discount | None = None
    notes: str = Field(default="", max_length=1000)


class Create(Cart):
    branch_id: UUID


class Version(Input):
    version: int = Field(ge=1)


class Edit(Cart, Version):
    pass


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


class ApplyDeposit(Version):
    deposit_id: UUID


class Adjustment(Version):
    reason: Reason


class Reverse(Input):
    reason: Reason
    cash_session_id: UUID | None = None


class RefundLine(Input):
    line_id: UUID
    quantity: int = Field(ge=1, le=100)


class Refund(Adjustment):
    lines: list[RefundLine] = Field(min_length=1, max_length=40)
    method: Code
    cash_session_id: UUID | None = None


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
    pass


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


class Policy(Input):
    receipt_text: str = Field(default="Gracias por tu visita", max_length=250)
    credit_enabled: bool = False
    discount_limit_bps: int = Field(default=1000, ge=0, le=10000)
