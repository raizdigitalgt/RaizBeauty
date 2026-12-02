from sqlalchemy import JSON, ForeignKey, ForeignKeyConstraint, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, Entity


class AuditLog(Base, Entity):
    __tablename__ = "audit_logs"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id", "branch_id"], ["branches.tenant_id", "branches.id"]),
        Index("ix_audit_tenant_created", "tenant_id", "created_at"),
    )

    actor_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    tenant_id: Mapped[str | None] = mapped_column(ForeignKey("tenants.id"))
    branch_id: Mapped[str | None] = mapped_column(String(36))
    action: Mapped[str] = mapped_column(String(90))
    entity: Mapped[str] = mapped_column(String(50))
    record_id: Mapped[str | None] = mapped_column(String(36))
    source_hash: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(250))
    result: Mapped[str] = mapped_column(String(20), default="success")
    details: Mapped[dict] = mapped_column(JSON, default=dict)
