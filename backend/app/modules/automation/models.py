from datetime import datetime

from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, Entity, Updated, UTCDateTime


class ScheduledJob(Base, Updated):
    __tablename__ = "scheduled_jobs"

    key: Mapped[str] = mapped_column(String(80), unique=True)
    due_at: Mapped[datetime] = mapped_column(UTCDateTime(), index=True)
    last_run: Mapped[datetime | None] = mapped_column(UTCDateTime())
    enabled: Mapped[bool]
    last_success_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    last_outcome: Mapped[str | None] = mapped_column(String(16))


class JobExecution(Base, Entity):
    __tablename__ = "job_execution_logs"

    job_id: Mapped[str] = mapped_column(ForeignKey("scheduled_jobs.id"), index=True)
    dedup_key: Mapped[str] = mapped_column(String(150), unique=True)
    outcome: Mapped[str] = mapped_column(String(16))
