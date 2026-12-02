from typing import Annotated
from uuid import UUID

from pydantic import EmailStr, StringConstraints, model_validator

from app.shared.api import Input

Password = Annotated[str, StringConstraints(strip_whitespace=False, min_length=12, max_length=128)]
CurrentPassword = Annotated[
    str, StringConstraints(strip_whitespace=False, min_length=1, max_length=128)
]
Code = Annotated[str, StringConstraints(max_length=40)]


class Login(Input):
    identifier: Annotated[str, StringConstraints(min_length=1, max_length=254)]
    password: CurrentPassword
    code: Code | None = None


class Email(Input):
    email: EmailStr


class Token(Input):
    token: Annotated[str, StringConstraints(min_length=32, max_length=100)]


class Reset(Token):
    password: Password


class InvitationAcceptance(Reset):
    password_confirmation: Password | None = None

    @model_validator(mode="after")
    def passwords_match(self):
        if self.password_confirmation is not None and self.password_confirmation != self.password:
            raise ValueError("Las contraseñas deben coincidir.")
        return self


class Change(Input):
    current_password: CurrentPassword
    password: Password


class Confirm(Input):
    password: CurrentPassword


class Factor(Confirm):
    code: Code


class BranchChoice(Input):
    branch_id: UUID


class TenantChoice(Input):
    tenant_id: UUID
