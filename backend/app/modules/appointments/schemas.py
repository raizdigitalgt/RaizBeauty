from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, EmailStr, Field, model_validator

from app.modules.operations.schemas import AddonChoice, Code
from app.shared.api import Input
from app.shared.files import Attachment


class Choice(Input):
    service_id: UUID
    variant_code: Code | None = None
    addons: list[AddonChoice] = Field(default_factory=list, max_length=30)
    specialist_id: UUID | None = None
    offset_minutes: int | None = Field(default=None, ge=0, le=720)


class Selection(Input):
    branch_id: UUID
    start: AwareDatetime
    package_id: UUID | None = None
    services: list[Choice] = Field(default_factory=list, max_length=12)

    @model_validator(mode="after")
    def validate_selection(self):
        if not (self.services or self.package_id):
            raise ValueError("Selecciona un servicio o paquete.")
        return self


class Search(Selection):
    end: AwareDatetime


class NewCustomer(Input):
    name: str = Field(min_length=2, max_length=100)
    family_name: str = Field(default="", max_length=100)
    email: EmailStr | None = None
    phone: str = Field(default="", max_length=32, pattern=r"^[0-9+(). -]*$")


class Create(Selection):
    customer_id: UUID | None = None
    customer: NewCustomer | None = None
    origin: Literal["INTERNAL", "WALK_IN"] = "INTERNAL"
    notes: str = Field(default="", max_length=2000)
    pending: bool = False

    @model_validator(mode="after")
    def validate_customer(self):
        if bool(self.customer_id) == bool(self.customer):
            raise ValueError("Selecciona un cliente o registra uno nuevo.")
        return self


class Version(Input):
    version: int = Field(ge=1)
    reason: str = Field(default="", max_length=500)


class Edit(Version):
    notes: str = Field(max_length=2000)


class Reschedule(Version):
    start: AwareDatetime
    specialist_id: UUID | None = None
    duration_minutes: int | None = Field(default=None, ge=1, le=720)
    step_id: UUID | None = None


class DepositInput(Version):
    amount_minor: int = Field(gt=0, le=100_000_000)
    method: Literal["CASH", "TRANSFER", "DEPOSIT", "OTHER"]
    notes: str = Field(default="", max_length=2000)
    attachment: Attachment | None = None


class PublicCreate(Input):
    hold_id: UUID
    customer: NewCustomer
    notes: str = Field(default="", max_length=2000)
    accepted_policy: Literal[True]


class PublicStep(Input):
    service_name: str
    specialist_name: str
    start: AwareDatetime
    end: AwareDatetime
    price_type: str


class PublicSlot(Input):
    start: AwareDatetime
    end: AwareDatetime
    price_minor: int | None
    steps: list[PublicStep]


class PublicSearchResult(Input):
    items: list[PublicSlot]
    currency: str


class StepUpdate(Version):
    status: Literal["WAITING", "IN_PROGRESS", "COMPLETED", "CANCELLED"]


class WaitlistInput(Selection):
    customer_id: UUID
    end: AwareDatetime
    priority: int = Field(default=0, ge=0, le=10)
    notes: str = Field(default="", max_length=2000)


class WaitlistOffer(Input):
    start: AwareDatetime


class Recurrence(Create):
    frequency: Literal["WEEKLY", "BIWEEKLY", "MONTHLY", "CUSTOM"]
    count: int = Field(default=52, ge=2, le=52)
    exclude: list[int] = Field(default_factory=list, max_length=51)
    until: date | None = None
    weekdays: set[int] = Field(default_factory=set, max_length=7)
