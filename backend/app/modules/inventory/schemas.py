from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.shared.files import Attachment

Identifier = Annotated[str, StringConstraints(min_length=1, max_length=36)]
Code = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)]
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]
Reference = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
Quantity = Annotated[int, Field(strict=True, gt=0, le=10**12)]
Amount = Annotated[int, Field(strict=True, ge=0, le=10**12)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class CatalogInput(Input):
    kind: Literal["UNIT", "CATEGORY", "BRAND"]
    code: Code
    name: Name
    active: bool = True


class Conversion(Input):
    numerator: Quantity
    denominator: Quantity


class ItemInput(Input):
    product_id: Identifier
    material_id: Identifier | None = None
    unit_id: Identifier
    category_id: Identifier | None = None
    brand_id: Identifier | None = None
    lot_required: bool = False
    minimum_milli: Amount = 0
    conversions: dict[Identifier, Conversion] = Field(default_factory=dict, max_length=25)


class WarehouseInput(Input):
    branch_id: Identifier
    code: Code
    name: Name
    kind: Literal["PRIMARY", "RETAIL", "SERVICE", "QUARANTINE"] = "PRIMARY"
    active: bool = True


class QuantityLine(Input):
    item_id: Identifier
    quantity_milli: Quantity
    unit_id: Identifier | None = None
    lot_code: Reference | None = None
    expires_on: date | None = None


class ValuedLine(QuantityLine):
    value_minor: Amount


class OpeningLine(ValuedLine):
    warehouse_id: Identifier


class OpeningInput(Input):
    effective_on: date
    note: Reason
    lines: list[OpeningLine] = Field(default_factory=list, max_length=250)
    version: int | None = Field(default=None, ge=1)


class VersionInput(Input):
    version: int = Field(ge=1)


class Confirmation(VersionInput):
    note: Reason


class SupplierInput(Input):
    code: Code
    name: Name
    nit: Reference | None = None
    contact: Name | None = None
    email: Annotated[str, StringConstraints(max_length=254)] = ""
    phone: Annotated[str, StringConstraints(max_length=40)] = ""
    address: Annotated[str, StringConstraints(max_length=240)] = ""
    terms_days: int = Field(default=0, ge=0, le=365)
    active: bool = True


class PurchaseInput(Input):
    supplier_id: Identifier
    warehouse_id: Identifier
    lines: list[ValuedLine] = Field(min_length=1, max_length=100)
    note: Reason
    expected_on: date | None = None


class SupplierItem(Input):
    item_id: Identifier
    code: Code
    unit_id: Identifier
    quoted_minor: Amount | None = None
    quoted_on: date | None = None
    minimum_milli: Amount = 0
    lead_days: int = Field(default=0, ge=0, le=365)
    active: bool = True


class SupplierCatalog(Input):
    items: list[SupplierItem] = Field(max_length=250)


class ReceiptInput(VersionInput):
    lines: list[ValuedLine] = Field(min_length=1, max_length=100)
    freight_minor: Amount = 0
    other_cost_minor: Amount = 0
    insurance_minor: Amount = 0
    nonrecoverable_tax_minor: Amount = 0
    invoice: Reference
    due_on: date
    note: Reason
    attachment: Attachment | None = None


class PaymentInput(Input):
    amount_minor: Quantity
    method: Literal["TRANSFER", "CARD", "CHECK", "EXTERNAL_CASH", "CASH"]
    reference: Reference
    cash_session_id: Identifier | None = None
    attachment: Attachment | None = None


class TransferInput(Input):
    warehouse_id: Identifier
    destination_id: Identifier
    lines: list[QuantityLine] = Field(min_length=1, max_length=100)
    note: Reason
    approval_required: bool = False


class TransferReceipt(VersionInput):
    lines: list[QuantityLine] = Field(min_length=1, max_length=100)
    note: Reason


class TransferResolution(Confirmation):
    disposition: Literal["MISSING", "QUARANTINE"]
    warehouse_id: Identifier | None = None


class CountLine(Input):
    item_id: Identifier
    lot_code: Reference | None = None
    expires_on: date | None = None
    counted_milli: Amount
    new_value_minor: Amount = 0


class CountInput(Input):
    warehouse_id: Identifier
    lines: list[CountLine] = Field(min_length=1, max_length=100)
    note: Reason
    attachment: Attachment | None = None
    mode: Literal["NORMAL", "BLIND"] = "NORMAL"
    cycle: bool = False
    assignee_id: Identifier | None = None


class CountReading(Input):
    item_id: Identifier
    lot_code: Reference | None = None
    counted_milli: Amount
    expires_on: date | None = None


class CountCapture(VersionInput):
    readings: list[CountReading] = Field(min_length=1, max_length=100)
    note: Reason


class CountApproval(Confirmation):
    confirmed_values: dict[int, Amount] = Field(default_factory=dict, max_length=100)


class CountPolicy(Input):
    quantity_tolerance_milli: Amount | None = None
    value_tolerance_minor: Amount | None = None


class DeliveryInput(Input):
    warehouse_id: Identifier
    note: Reason


class ReturnInput(Input):
    warehouse_id: Identifier
    quantity_milli: Quantity
    reference: Identifier | None = None
    condition: Literal["SELLABLE", "DAMAGED", "DISCARDED"]
    note: Reason


class ReservationInput(DeliveryInput):
    minutes: int = Field(default=30, ge=1, le=1440)


class LotStatus(Input):
    blocked: bool
    note: Reason


class AlertPolicy(Input):
    enabled: bool = True
    expiry_notice_days: int = Field(default=30, ge=0, le=180)
    minimum_notice_days: int = Field(default=1, ge=1, le=30)
    recipients: list[Identifier] | None = Field(default=None, max_length=50)


class Note(Input):
    note: Reason


class SupplierReturn(VersionInput):
    receipt_id: Identifier
    movement_id: Identifier
    quantity_milli: Quantity
    note: Reason


class SupplierCredit(VersionInput):
    return_id: Identifier
    reference: Reference
    amount_minor: Quantity
    note: Reason


class ConsumptionInput(DeliveryInput):
    actual_milli: dict[int, Amount] = Field(default_factory=dict, max_length=100)
