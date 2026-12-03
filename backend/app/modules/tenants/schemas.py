from typing import Annotated, Literal
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import EmailStr, HttpUrl, StringConstraints, field_validator, model_validator

from app.modules.commercial.schemas import Assignment
from app.shared.api import Input

Name = Annotated[str, StringConstraints(min_length=2, max_length=120)]
Phone = Annotated[str, StringConstraints(min_length=3, max_length=32)]
Address = Annotated[str, StringConstraints(min_length=3, max_length=240)]
Location = Annotated[str, StringConstraints(min_length=2, max_length=100)]
Timezone = Annotated[str, StringConstraints(max_length=80)]
Kind = Literal[
    "BEAUTY_SALON",
    "NAIL_STUDIO",
    "HAIR_SALON",
    "BARBERSHOP",
    "SPA",
    "MAKEUP",
    "LASH_BROW",
    "ESTHETICS",
    "MIXED",
    "OTHER",
]
Status = Literal["PENDING", "ACTIVE", "SUSPENDED", "INACTIVE", "ARCHIVED"]


class Patch(Input):
    @model_validator(mode="after")
    def present_fields(self):
        values = self.model_dump(exclude_unset=True)
        if not values or any(v is None and k not in {"nit", "logo_url"} for k, v in values.items()):
            raise ValueError("Envía cambios con valores válidos.")
        return self


class Profile(Patch):
    name: Name | None = None
    legal_name: Annotated[str, StringConstraints(min_length=2, max_length=160)] | None = None
    nit: Annotated[str, StringConstraints(max_length=32)] | None = None
    email: EmailStr | None = None
    phone: Phone | None = None
    address: Address | None = None
    country: Annotated[str, StringConstraints(pattern=r"^[A-Z]{2}$")] | None = None
    department: Location | None = None
    municipality: Location | None = None
    logo_url: HttpUrl | None = None
    timezone: Timezone | None = None
    currency: Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")] | None = None
    language: Annotated[str, StringConstraints(pattern=r"^[a-z]{2,3}(-[A-Z]{2})?$")] | None = None

    @field_validator("timezone")
    @classmethod
    def valid_timezone(cls, value):
        if value is not None:
            try:
                ZoneInfo(value)
            except (ValueError, ZoneInfoNotFoundError):
                raise ValueError("Selecciona una zona horaria IANA válida.") from None
        return value

    @field_validator("logo_url")
    @classmethod
    def valid_logo(cls, value):
        if value is not None and (value.scheme != "https" or len(str(value)) > 500):
            raise ValueError("Usa una URL HTTPS de hasta 500 caracteres.")
        return value


class PlatformProfile(Profile):
    business_type: Kind | None = None


class TenantCreate(PlatformProfile):
    name: Name
    legal_name: Annotated[str, StringConstraints(min_length=2, max_length=160)]
    email: EmailStr
    phone: Phone
    address: Address
    department: Location
    municipality: Location
    slug: Annotated[
        str, StringConstraints(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", min_length=2, max_length=80)
    ]
    business_type: Kind
    branch_name: Name
    owner_email: EmailStr
    owner_name: Name
    activate: bool = True
    subscription: Assignment | None = None


class BranchPatch(Patch):
    name: Name | None = None
    code: Annotated[str, StringConstraints(pattern=r"^[A-Z0-9_-]{2,24}$")] | None = None
    email: EmailStr | None = None
    phone: Phone | None = None
    address: Address | None = None
    department: Location | None = None
    municipality: Location | None = None
    timezone: Timezone | None = None
    active: bool | None = None

    _validate_timezone = field_validator("timezone")(Profile.valid_timezone.__func__)


class BranchCreate(BranchPatch):
    name: Name
    code: Annotated[str, StringConstraints(pattern=r"^[A-Z0-9_-]{2,24}$")]
    email: EmailStr
    phone: Phone
    address: Address
    department: Location
    municipality: Location


class MembershipPatch(Patch):
    role_ids: list[UUID] | None = None
    branch_ids: list[UUID] | None = None
    all_branches: bool | None = None
    active: bool | None = None


class Invite(Input):
    name: Name
    email: EmailStr
    role_ids: list[UUID]
    branch_ids: list[UUID] = []
    all_branches: bool = False


Color = Annotated[str, StringConstraints(pattern=r"^#[0-9a-fA-F]{6}$")]


class Branding(Patch):
    primary_color: Color | None = None
    secondary_color: Color | None = None
    commercial_email: bool | None = None


class RoleCreate(Input):
    name: Name
    code: Annotated[str, StringConstraints(pattern=r"^[A-Z][A-Z0-9_]{2,49}$")]
    permissions: list[Annotated[str, StringConstraints(max_length=90)]]


class RolePatch(Patch):
    name: Name | None = None
    permissions: list[Annotated[str, StringConstraints(max_length=90)]] | None = None
