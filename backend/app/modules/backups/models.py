from datetime import datetime

from sqlalchemy import BigInteger, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, Entity, UTCDateTime


class BackupRecord(Base, Entity):
    __tablename__ = "backup_records"

    actor_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    size: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String(64))
    revision: Mapped[str] = mapped_column(String(64))
    deleted_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


class BackupVerification(Base, Entity):
    __tablename__ = "backup_verification_logs"

    backup_id: Mapped[str] = mapped_column(ForeignKey("backup_records.id"), index=True)
    actor_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    valid: Mapped[bool]


class RestoreLog(Base, Entity):
    __tablename__ = "restore_logs"

    backup_id: Mapped[str] = mapped_column(ForeignKey("backup_records.id"), index=True)
    disposition: Mapped[str] = mapped_column(String(20))
