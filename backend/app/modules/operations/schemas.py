from datetime import date, time
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, EmailStr, Field

from app.shared.api import Input
from app.shared.files import Attachment

Name = Annotated[str, Field(min_length=2, max_length=150)]
Text = Annotated[str, Field(max_length=2000)]
Code = Annotated[str, Field(pattern=r"^[A-Z0-9_-]{1,40}$")]
Money = Annotated[int, Field(strict=True, ge=0, le=10**10)]
Minutes = Annotated[int, Field(strict=True, ge=0, le=1440)]
Color = Annotated[str, Field(pattern=r"^#[a-fA-F0-9]{6}$")]


class Item(Input):
    name: Name
    state: Literal["ACTIVE", "INACTIVE", "ARCHIVED"] = "ACTIVE"


class CategoryInput(Item):
    description: Text = ""
    icon: str = Field(default="Sparkles", max_length=40)
    color: Color = "#B784F5"
    order: int = Field(default=0, ge=0)
    image_id: UUID | None = None


class Variant(Item):
    code: Code
    description: Text = ""
    price_minor: Money | None = None
    duration: Minutes | None = None
    preparation: Minutes | None = None
    cleanup: Minutes | None = None
    order: int = Field(default=0, ge=0)


class ResourceNeed(Input):
    resource_type_id: UUID | None = None
    resource_id: UUID | None = None
    resource_type: Name | None = None
    quantity: int = Field(default=1, ge=1, le=100)
    optional: bool = False


class BranchOffer(Input):
    branch_id: UUID
    enabled: bool = True
    price_minor: Money | None = None
    duration: Minutes | None = None
    resource_ids: list[UUID] = Field(default_factory=list, max_length=12)
    requirements: list[ResourceNeed] = Field(default_factory=list, max_length=30)


class MaterialLine(Input):
    material_id: UUID
    variant_code: Code | None = None
    quantity_milli: int = Field(strict=True, gt=0, le=10**9)
    waste_bps: int = Field(default=0, strict=True, ge=0, le=10000)


class ServiceInput(Item):
    code: Code
    category_id: UUID
    summary: Text = ""
    description: Text = ""
    price_minor: Money = 0
    price_type: Literal["FIXED", "FROM", "VARIABLE", "QUOTE"] = "FIXED"
    duration: Minutes = 30
    preparation: Minutes = 0
    cleanup: Minutes = 0
    order: int = Field(default=0, ge=0)
    public: bool = False
    deposit_type: Literal["NONE", "FIXED", "PERCENT"] = "NONE"
    deposit: Money = 0
    instructions: Text = ""
    aftercare: Text = ""
    image_ids: list[UUID] = Field(default_factory=list, max_length=20)
    variants: list[Variant] = Field(default_factory=list, max_length=50)
    addon_ids: list[UUID] = Field(default_factory=list, max_length=50)
    offers: list[BranchOffer] = Field(default_factory=list, max_length=100)
    materials: list[MaterialLine] = Field(default_factory=list, max_length=100)


class AddonInput(Item):
    description: Text = ""
    price_minor: Money = 0
    duration: Minutes = 0
    max_quantity: int = Field(default=1, ge=1, le=30)
    branches: list[UUID] = Field(default_factory=list, max_length=100)
    variant_codes: list[Code] = Field(default_factory=list, max_length=50)
    materials: list[MaterialLine] = Field(default_factory=list, max_length=100)


class PackageService(Input):
    service_id: UUID
    variant_codes: list[Code] = Field(default_factory=list, max_length=50)


class PackageInput(Item):
    public: bool = False
    description: Text = ""
    price_minor: Money = 0
    duration: Minutes = 30
    items: list[PackageService] = Field(min_length=1, max_length=20)
    branches: list[UUID] = Field(default_factory=list, max_length=100)
    image_id: UUID | None = None


class Assignment(Input):
    service_id: UUID
    variants: list[Code] = Field(default_factory=list, max_length=50)
    branches: list[UUID] = Field(default_factory=list, max_length=100)
    duration: Minutes | None = None
    price_minor: Money | None = None
    commission_bps: int | None = Field(default=None, ge=0, le=10000)
    starts_on: date | None = None
    ends_on: date | None = None
    enabled: bool = True


class ServiceSpecialist(Assignment):
    employee_id: UUID
    service_id: UUID | None = None


class Break(Input):
    start: time
    end: time


class Shift(Break):
    weekday: int = Field(ge=0, le=6)
    valid_from: date | None = None
    valid_until: date | None = None
    breaks: list[Break] = Field(default_factory=list, max_length=8)


class BranchShift(Shift):
    branch_id: UUID


class Block(Input):
    start: AwareDatetime
    end: AwareDatetime
    all_day: bool = False
    kind: str = Field(default="OTHER", max_length=40)
    reason: Text = ""
    active: bool = True


class Absence(Block):
    branch_id: UUID | None = None
    absence_type_id: UUID | None = None


class EmployeeInput(Item):
    booking_priority: int = Field(default=0, ge=0, le=1000)
    job_id: UUID | None = None
    employee_type_id: UUID | None = None
    specialty_ids: list[UUID] = Field(default_factory=list, max_length=30)
    code: Code
    given_name: str = Field(default="", max_length=100)
    family_name: str = Field(default="", max_length=100)
    email: EmailStr | None = None
    phone: str = Field(default="", max_length=32)
    position: str = Field(default="", max_length=80)
    employee_type: str = Field(default="", max_length=80)
    hired_on: date | None = None
    membership_id: UUID | None = None
    branches: list[UUID] = Field(min_length=1, max_length=100)
    primary_branch: UUID | None = None
    specialist: bool = False
    professional_name: str = Field(default="", max_length=150)
    biography: Text = ""
    specialties: list[Name] = Field(default_factory=list, max_length=30)
    experience: Text = ""
    certifications: Text = ""
    color: Color = "#B784F5"
    image_ids: list[UUID] = Field(default_factory=list, max_length=20)
    public: bool = False
    accepts_public: bool = False
    notes: Text = ""
    assignments: list[Assignment] = Field(default_factory=list, max_length=100)
    shifts: list[BranchShift] = Field(default_factory=list, max_length=100)
    absences: list[Absence] = Field(default_factory=list, max_length=150)


class ResourceInput(Item):
    resource_type_id: UUID | None = None
    code: Code
    branch_id: UUID
    resource_type: str = Field(default="", max_length=150)
    capacity: int = Field(default=1, ge=1, le=100)
    service_ids: list[UUID] = Field(default_factory=list, max_length=100)
    description: Text = ""
    notes: Text = ""
    operational_status: Literal["AVAILABLE", "OUT_OF_SERVICE", "MAINTENANCE"] = "AVAILABLE"
    image_id: UUID | None = None
    shifts: list[Shift] = Field(default_factory=list, max_length=70)
    blocks: list[Block] = Field(default_factory=list, max_length=150)


class CustomerInput(Item):
    origin_id: UUID | None = None
    tag_ids: list[UUID] = Field(default_factory=list, max_length=20)
    code: Code
    family_name: str = Field(default="", max_length=100)
    preferred_name: str = Field(default="", max_length=100)
    email: EmailStr | None = None
    phone: str = Field(default="", max_length=32)
    alternate_phone: str = Field(default="", max_length=32)
    birth_date: date | None = None
    address: Text = ""
    department: str = Field(default="", max_length=100)
    municipality: str = Field(default="", max_length=100)
    branch_id: UUID | None = None
    specialist_id: UUID | None = None
    channel: str = Field(default="", max_length=40)
    origin: str = Field(default="", max_length=80)
    tags: list[Name] = Field(default_factory=list, max_length=20)
    preferences: Text = ""


class CustomerNote(Input):
    category: Name
    content: Text = Field(min_length=1)
    sensitive: bool = False


class Consent(Input):
    type: Literal["MARKETING", "REMINDERS", "PRIVATE_PHOTO", "PUBLIC_PHOTO", "OPTIONAL_DATA"]
    text_version: Name
    granted: bool
    representative: str = Field(default="", max_length=150)


class Merge(Input):
    source_id: UUID
    destination_id: UUID


class ParallelServices(Input):
    branch_id: UUID
    service_ids: list[UUID] = Field(min_length=2, max_length=2)


class Booking(Input):
    parallel_services: list[ParallelServices] = Field(default_factory=list, max_length=100)
    public_parallel: bool = False
    recurrence_limit: int = Field(default=52, ge=2, le=52)
    arrival_instructions: Text = ""
    appointment_templates: dict[str, tuple[str, str]] = Field(default_factory=dict, max_length=20)
    specialist_strategy: Literal["FIRST", "LOWEST_LOAD", "PRIORITY"] = "FIRST"
    reminder_minutes: list[int] = Field(default_factory=lambda: [1440, 120], max_length=5)
    hold_minutes: int = Field(default=5, ge=1, le=15)
    public_cancel: bool = True
    public_reschedule: bool = True
    require_email: bool = False
    deposit_mode: Literal["SERVICE", "FIXED", "PERCENT"] = "SERVICE"
    deposit_amount: int = Field(default=0, ge=0, le=100_000_000)
    description: Text = ""
    public: bool = False
    minimum_hours: int = Field(default=2, ge=0, le=720)
    maximum_days: int = Field(default=60, ge=1, le=730)
    interval: int = Field(default=15, ge=5, le=120)
    choose_specialist: bool = True
    automatic_specialist: bool = True
    multiple_services: bool = False
    manual_confirmation: bool = True
    deposit_required: bool = False
    confirmation_minutes: Minutes = 60
    tolerance_minutes: Minutes = 10
    cancellation: Text = ""
    rescheduling: Text = ""
    no_show: Text = ""
    time_format: Literal["12h", "24h"] = "24h"
    date_format: Literal["DD/MM/YYYY", "YYYY-MM-DD"] = "DD/MM/YYYY"
    default_branch: UUID | None = None
    portal_text: Text = ""


class BranchHours(Input):
    shifts: list[Shift] = Field(default_factory=list, max_length=100)
    closures: list[Block] = Field(default_factory=list, max_length=150)
    directions: Text = ""
    policies: Text = ""


class ScheduleTemplate(Item):
    shifts: list[Shift] = Field(min_length=1, max_length=100)


class ApplyTemplate(Input):
    template_id: UUID
    branch_id: UUID


class MaterialInput(Item):
    code: Code
    description: Text = ""
    unit: Name
    cost_minor: Money = 0


class CommissionInput(Item):
    service_id: UUID | None = None
    employee_id: UUID | None = None
    kind: Literal["GROSS", "NET", "FIXED", "NONE"] = "NONE"
    amount: Money = 0
    valid_from: date | None = None
    valid_until: date | None = None


class CommissionPreview(Input):
    service_id: UUID
    employee_id: UUID
    day: date
    gross_minor: Money
    net_minor: Money | None = None


class AddonChoice(Input):
    id: UUID
    quantity: int = Field(default=1, strict=True, ge=1, le=30)


class Estimate(Input):
    service_id: UUID
    branch_id: UUID
    variant_code: Code | None = None
    addons: list[AddonChoice] = Field(default_factory=list, max_length=30)


class Preview(Estimate):
    employee_id: UUID
    day: date


class CopyService(Input):
    code: Code
    name: Name


class MediaInfo(Item):
    folder_id: UUID | None = None
    description: Text = ""


class Upload(MediaInfo):
    file: Attachment
    purpose: Literal["COMMERCIAL", "CUSTOMER_PHOTO", "CUSTOMER_DOCUMENT"] = "COMMERCIAL"
    customer_id: UUID | None = None


class GalleryItem(Input):
    media_id: UUID
    service_id: UUID | None = None
    employee_id: UUID | None = None
    title: str = Field(default="", max_length=120)
    description: Text = ""
    featured: bool = False


class GalleryInput(Item):
    published: bool = False
    items: list[GalleryItem] = Field(default_factory=list, max_length=100)
