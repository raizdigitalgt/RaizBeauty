from datetime import datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, Entity, Updated, UTCDateTime


class Plan(Base, Updated):
    __tablename__ = "plans"

    name: Mapped[str] = mapped_column(String(120))
    code: Mapped[str] = mapped_column(String(48), unique=True)
    description: Mapped[str] = mapped_column(String(1000))
    color: Mapped[str] = mapped_column(String(7))
    display_order: Mapped[int]
    featured: Mapped[bool]
    state: Mapped[str] = mapped_column(String(12))


class Feature(Base, Updated):
    __tablename__ = "features"

    code: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(String(300))
    category: Mapped[str] = mapped_column(String(48))
    implemented: Mapped[bool]
    marketable: Mapped[bool]
    available_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


class PlanVersion(Base, Entity):
    __tablename__ = "plan_versions"
    __table_args__ = (UniqueConstraint("plan_id", "number"), UniqueConstraint("plan_id", "id"))

    plan_id: Mapped[str] = mapped_column(ForeignKey("plans.id"))
    number: Mapped[int]
    currency: Mapped[str] = mapped_column(String(3))
    prices_minor: Mapped[dict] = mapped_column(JSON)
    limits: Mapped[dict] = mapped_column(JSON)
    features: Mapped[list] = mapped_column(JSON)
    trial_days: Mapped[int]
    grace_days: Mapped[int]
    support: Mapped[str] = mapped_column(String(16))
    author_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))


class Subscription(Base, Updated):
    __tablename__ = "subscriptions"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        ForeignKeyConstraint(
            ["plan_id", "version_id"], ["plan_versions.plan_id", "plan_versions.id"]
        ),
        CheckConstraint("price_minor >= 0", name="positive_price"),
        CheckConstraint("period_end > period_start", name="period_order"),
    )
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), unique=True)
    plan_id: Mapped[str] = mapped_column(String(36), index=True)
    version_id: Mapped[str] = mapped_column(String(36))
    cycle: Mapped[str] = mapped_column(String(12))
    price_minor: Mapped[int] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(String(3))
    state: Mapped[str] = mapped_column(String(16), index=True)
    started_at: Mapped[datetime] = mapped_column(UTCDateTime())
    period_start: Mapped[datetime] = mapped_column(UTCDateTime())
    period_end: Mapped[datetime] = mapped_column(UTCDateTime(), index=True)
    anchor_day: Mapped[int]
    trial_end: Mapped[datetime | None] = mapped_column(UTCDateTime())
    grace_end: Mapped[datetime] = mapped_column(UTCDateTime())
    automatic: Mapped[bool]
    notes: Mapped[str] = mapped_column(String(800))
    cancelled_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    cancellation_reason: Mapped[str | None] = mapped_column(String(500))


class SubscriptionEvent(Base, Entity):
    __tablename__ = "subscription_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "subscription_id"], ["subscriptions.tenant_id", "subscriptions.id"]
        ),
    )
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), index=True)
    subscription_id: Mapped[str] = mapped_column(String(36), index=True)
    actor_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(40))
    previous: Mapped[dict] = mapped_column(JSON)
    current: Mapped[dict] = mapped_column(JSON)
    reason: Mapped[str] = mapped_column(String(500))


class SubscriptionPeriod(Base, Entity):
    __tablename__ = "subscription_periods"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "subscription_id"], ["subscriptions.tenant_id", "subscriptions.id"]
        ),
        UniqueConstraint("subscription_id", "starts_at"),
    )
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), index=True)
    subscription_id: Mapped[str] = mapped_column(String(36))
    version_id: Mapped[str] = mapped_column(ForeignKey("plan_versions.id"))
    starts_at: Mapped[datetime] = mapped_column(UTCDateTime())
    ends_at: Mapped[datetime] = mapped_column(UTCDateTime())
    price_minor: Mapped[int] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(String(3))


class ChangeRequest(Base, Updated):
    __tablename__ = "subscription_change_requests"

    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), index=True)
    version_id: Mapped[str | None] = mapped_column(ForeignKey("plan_versions.id"))
    requested_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    authorized_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    kind: Mapped[str] = mapped_column(String(12))
    cycle: Mapped[str] = mapped_column(String(12))
    state: Mapped[str] = mapped_column(String(16), index=True)
    effective_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    comment: Mapped[str] = mapped_column(String(800))
    resolution: Mapped[str] = mapped_column(String(500))
