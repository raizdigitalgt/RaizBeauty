from datetime import datetime

from sqlalchemy import ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, Entity, Updated, UTCDateTime


class SMTPSettings(Base, Updated):
    __tablename__ = "smtp_settings"

    slot: Mapped[str] = mapped_column(String(15), unique=True)
    host: Mapped[str] = mapped_column(String(253))
    port: Mapped[int]
    username: Mapped[str] = mapped_column(String(254))
    encrypted_password: Mapped[str | None] = mapped_column(String(1000))
    encryption: Mapped[str] = mapped_column(String(12))
    sender: Mapped[str] = mapped_column(String(254))
    sender_name: Mapped[str] = mapped_column(String(120))
    reply_to: Mapped[str | None] = mapped_column(String(254))
    timeout: Mapped[int]
    enabled: Mapped[bool]
    last_test: Mapped[str | None] = mapped_column(String(16))
    last_test_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


class EmailTemplate(Base, Updated):
    __tablename__ = "email_templates"

    code: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(120))


class EmailTemplateVersion(Base, Entity):
    __tablename__ = "email_template_versions"
    __table_args__ = (UniqueConstraint("template_id", "version"),)

    template_id: Mapped[str] = mapped_column(ForeignKey("email_templates.id"))
    author_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    version: Mapped[int]
    subject: Mapped[str] = mapped_column(String(160))
    body: Mapped[str] = mapped_column(Text)


class EmailOutbox(Base, Updated):
    __tablename__ = "email_outbox"

    tenant_id: Mapped[str | None] = mapped_column(ForeignKey("tenants.id"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    dedup_key: Mapped[str] = mapped_column(String(190), unique=True)
    template: Mapped[str] = mapped_column(String(64))
    subject: Mapped[str] = mapped_column(String(160))
    body: Mapped[str] = mapped_column(Text)
    state: Mapped[str] = mapped_column(String(16), index=True)
    attempts: Mapped[int]
    next_attempt: Mapped[datetime] = mapped_column(UTCDateTime(), index=True)


class EmailDelivery(Base, Entity):
    __tablename__ = "email_delivery_logs"

    outbox_id: Mapped[str | None] = mapped_column(ForeignKey("email_outbox.id"), index=True)
    actor_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    outcome: Mapped[str] = mapped_column(String(20))
    operation: Mapped[str] = mapped_column(String(40))
    error_code: Mapped[str | None] = mapped_column(String(32))
