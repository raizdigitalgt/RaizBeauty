from datetime import datetime

from sqlalchemy import JSON, CheckConstraint, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, Entity, Updated, UTCDateTime


class BookingScope:
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"))
    branch_id: Mapped[str] = mapped_column(ForeignKey("branches.id"))


class Appointment(Base, Updated, BookingScope):
    __tablename__ = "appointments"
    __table_args__ = (
        UniqueConstraint("tenant_id", "code"),
        Index("ix_appointments_scope_start", "tenant_id", "branch_id", "start"),
        CheckConstraint("start < end", name="valid_interval"),
    )
    code: Mapped[str] = mapped_column(String(24))
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.id"), index=True)
    actor_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    package_id: Mapped[str | None] = mapped_column(ForeignKey("service_packages.id"))
    start: Mapped[datetime] = mapped_column(UTCDateTime())
    end: Mapped[datetime] = mapped_column(UTCDateTime())
    timezone: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(24))
    origin: Mapped[str] = mapped_column(String(16))
    price_minor: Mapped[int]
    currency: Mapped[str] = mapped_column(String(3), default="GTQ")
    deposit_required: Mapped[int] = mapped_column(default=0)
    deposit_received: Mapped[int] = mapped_column(default=0)
    notes: Mapped[str] = mapped_column(String(2000), default="")
    customer_notes: Mapped[str] = mapped_column(String(2000), default="")
    cancelled_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    cancellation_reason: Mapped[str | None] = mapped_column(String(500))
    version: Mapped[int] = mapped_column(default=1)
    series_key: Mapped[str | None] = mapped_column(String(36), index=True)


class AppointmentService(Base, Entity):
    __tablename__ = "appointment_services"
    __table_args__ = (UniqueConstraint("appointment_id", "position"),)
    appointment_id: Mapped[str] = mapped_column(ForeignKey("appointments.id"), index=True)
    service_id: Mapped[str] = mapped_column(ForeignKey("services.id"))
    specialist_id: Mapped[str] = mapped_column(ForeignKey("employees.id"))
    performed_by: Mapped[str | None] = mapped_column(ForeignKey("employees.id"))
    position: Mapped[int]
    start: Mapped[datetime] = mapped_column(UTCDateTime())
    end: Mapped[datetime] = mapped_column(UTCDateTime())
    actual_start: Mapped[datetime | None] = mapped_column(UTCDateTime())
    actual_end: Mapped[datetime | None] = mapped_column(UTCDateTime())
    status: Mapped[str] = mapped_column(String(16), default="PENDING")
    snapshot: Mapped[dict] = mapped_column(JSON)


class Hold(Base, Updated, BookingScope):
    __tablename__ = "reservation_holds"
    __table_args__ = (Index("ix_reservation_holds_expiry", "tenant_id", "status", "expires_at"),)
    session_hash: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(12), default="ACTIVE")
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime())
    selection: Mapped[dict] = mapped_column(JSON)


class Allocation(Base, Entity, BookingScope):
    __tablename__ = "appointment_allocations"
    __table_args__ = (
        CheckConstraint("start < end AND quantity > 0", name="valid_allocation"),
        CheckConstraint("(hold_id IS NULL) != (appointment_id IS NULL)", name="one_owner"),
        CheckConstraint("(specialist_id IS NULL) != (resource_id IS NULL)", name="one_target"),
        Index("ix_allocation_specialist_interval", "tenant_id", "specialist_id", "start", "end"),
        Index("ix_allocation_resource_interval", "tenant_id", "resource_id", "start", "end"),
    )
    hold_id: Mapped[str | None] = mapped_column(ForeignKey("reservation_holds.id"), index=True)
    appointment_id: Mapped[str | None] = mapped_column(ForeignKey("appointments.id"), index=True)
    step_id: Mapped[str | None] = mapped_column(ForeignKey("appointment_services.id"))
    specialist_id: Mapped[str | None] = mapped_column(ForeignKey("employees.id"))
    resource_id: Mapped[str | None] = mapped_column(ForeignKey("resources.id"))
    start: Mapped[datetime] = mapped_column(UTCDateTime())
    end: Mapped[datetime] = mapped_column(UTCDateTime())
    quantity: Mapped[int] = mapped_column(default=1)
    released: Mapped[bool] = mapped_column(default=False)


class BookingEvent(Base, Entity):
    __tablename__ = "appointment_events"
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"))
    appointment_id: Mapped[str] = mapped_column(ForeignKey("appointments.id"), index=True)
    actor_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    kind: Mapped[str] = mapped_column(String(36))
    details: Mapped[dict] = mapped_column(JSON)


class AgendaSignal(Base):
    __tablename__ = "agenda_signals"
    __table_args__ = (
        Index("ix_agenda_signals_tenant_sequence", "tenant_id", "sequence"),
        {"sqlite_autoincrement": True},
    )
    sequence: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"))
    branch_id: Mapped[str | None] = mapped_column(ForeignKey("branches.id"))
    kind: Mapped[str] = mapped_column(String(48))


class CustomerMessage(Base, Updated):
    __tablename__ = "booking_customer_messages"
    __table_args__ = (Index("ix_booking_messages_due", "status", "due_at"),)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"))
    appointment_id: Mapped[str | None] = mapped_column(ForeignKey("appointments.id"), index=True)
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.id"))
    key: Mapped[str] = mapped_column(String(190), unique=True)
    kind: Mapped[str] = mapped_column(String(48))
    status: Mapped[str] = mapped_column(String(16), default="PENDING")
    due_at: Mapped[datetime] = mapped_column(UTCDateTime())
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime())
    processed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    attempts: Mapped[int] = mapped_column(default=0)
    error_code: Mapped[str | None] = mapped_column(String(32))
    payload: Mapped[str] = mapped_column(Text)


class BookingRequest(Base, Entity):
    __tablename__ = "booking_idempotency"
    __table_args__ = (UniqueConstraint("tenant_id", "scope", "operation", "key"),)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"))
    scope: Mapped[str] = mapped_column(String(64))
    operation: Mapped[str] = mapped_column(String(32))
    key: Mapped[str] = mapped_column(String(100))
    fingerprint: Mapped[str] = mapped_column(String(64))
    result: Mapped[dict] = mapped_column(JSON)


class BookingRate(Base):
    __tablename__ = "booking_rate_limits"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    bucket: Mapped[datetime] = mapped_column(UTCDateTime(), index=True)
    count: Mapped[int]


class ManagementToken(Base, Entity):
    __tablename__ = "public_booking_management_tokens"
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    appointment_id: Mapped[str] = mapped_column(ForeignKey("appointments.id"), index=True)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime())
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


class Deposit(Base, Updated):
    __tablename__ = "appointment_deposits"
    __table_args__ = (CheckConstraint("amount_minor > 0", name="positive_amount"),)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"))
    appointment_id: Mapped[str] = mapped_column(ForeignKey("appointments.id"), index=True)
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    file_id: Mapped[str | None] = mapped_column(ForeignKey("private_files.id"), unique=True)
    amount_minor: Mapped[int]
    method: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), default="UNDER_REVIEW")
    notes: Mapped[str] = mapped_column(String(2000), default="")


class WaitlistEntry(Base, Updated, BookingScope):
    __tablename__ = "waitlist_entries"
    __table_args__ = (Index("ix_waitlist_scope_status", "tenant_id", "branch_id", "status"),)
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.id"))
    appointment_id: Mapped[str | None] = mapped_column(ForeignKey("appointments.id"))
    hold_id: Mapped[str | None] = mapped_column(ForeignKey("reservation_holds.id"))
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime())
    status: Mapped[str] = mapped_column(String(16), default="WAITING")
    selection: Mapped[dict] = mapped_column(JSON)
