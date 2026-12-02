from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, Field, StringConstraints, model_validator

from app.shared.api import Input

Cycle = Literal["MONTHLY", "QUARTERLY", "SEMIANNUAL", "ANNUAL"]
Currency = Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")]
Minor = Annotated[int, Field(strict=True, ge=0, le=10**11)]
Name = Annotated[str, StringConstraints(min_length=2, max_length=120)]
Code = Annotated[str, StringConstraints(pattern=r"^[A-Z][A-Z0-9_]{1,47}$")]
Reason = Annotated[str, StringConstraints(min_length=3, max_length=500)]
Limit = Annotated[int, Field(strict=True, ge=1, le=10**9)]


class Terms(Input):
    currency: Currency = "GTQ"
    prices_minor: dict[Cycle, Minor] = Field(min_length=1, max_length=4)
    users: Limit | None
    branches: Limit | None
    storage_mb: Limit | None = None
    features: list[Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{1,63}$")]] = Field(
        max_length=100
    )
    trial_days: int = Field(default=14, ge=0, le=365)
    grace_days: int = Field(default=5, ge=0, le=90)
    support: Literal["STANDARD", "PRIORITY"] = "STANDARD"


class PlanInfo(Input):
    name: Name
    description: str = Field(default="", max_length=1000)
    color: str = Field(default="#B784F5", pattern=r"^#[0-9A-Fa-f]{6}$")
    display_order: int = Field(default=0, ge=0, le=10000)
    featured: bool = False
    state: Literal["ACTIVE", "INACTIVE"] = "ACTIVE"


class PlanCreate(PlanInfo):
    code: Code
    terms: Terms


class Assignment(Input):
    version_id: UUID
    cycle: Cycle = "MONTHLY"
    trial: bool = False
    automatic: bool = False
    notes: str = Field(default="", max_length=800)


class SubscriptionCreate(Assignment):
    tenant_id: UUID


class PlanChange(Input):
    version_id: UUID
    cycle: Cycle
    effective_at: AwareDatetime | None = None
    reason: Reason


class Transition(Input):
    reason: Reason


class Extension(Transition):
    ends_at: AwareDatetime


class RequestCreate(Input):
    kind: Literal["CHANGE", "RENEW"]
    version_id: UUID | None = None
    cycle: Cycle = "MONTHLY"
    comment: str = Field(default="", max_length=800)

    @model_validator(mode="after")
    def check_version(self):
        if (self.kind == "CHANGE") != (self.version_id is not None):
            raise ValueError("Selecciona una versión únicamente para un cambio de plan.")
        return self


class Decision(Transition):
    approve: bool
    effective_at: datetime | None = None

    @model_validator(mode="after")
    def aware(self):
        if self.effective_at and self.effective_at.utcoffset() is None:
            raise ValueError("Indica la zona horaria de la fecha efectiva.")
        return self
