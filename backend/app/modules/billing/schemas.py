from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, Field, StringConstraints

from app.modules.commercial.schemas import Minor, Transition
from app.shared.api import Input
from app.shared.files import Attachment

Positive = Annotated[int, Field(strict=True, gt=0, le=10**11)]
Text = Annotated[str, StringConstraints(min_length=1, max_length=160)]
Reference = Annotated[str, StringConstraints(min_length=1, max_length=100)]
Method = Literal["CASH", "TRANSFER", "DEPOSIT", "MANUAL_CARD", "OTHER"]


class Line(Input):
    concept: Text
    amount_minor: Positive


class Issue(Input):
    subscription_id: UUID
    starts_at: AwareDatetime | None = None
    ends_at: AwareDatetime | None = None
    due_at: AwareDatetime | None = None
    items: list[Line] = Field(default_factory=list, max_length=30)
    discount_minor: Minor = 0
    tax_minor: Minor = 0
    draft: bool = False


class PaymentInput(Input):
    document_id: UUID
    method: Method
    reference: Reference
    concept: Text
    amount_minor: Positive
    paid_at: AwareDatetime | None = None
    notes: str = Field(default="", max_length=500)
    attachment: Attachment | None = None


class Proof(Input):
    document_id: UUID
    reference: Reference
    amount_minor: Positive
    attachment: Attachment


class RefundInput(Transition):
    amount_minor: Positive
    reference: Reference
