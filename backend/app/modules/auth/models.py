from datetime import datetime

from sqlalchemy import ForeignKey, ForeignKeyConstraint, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, Entity, UTCDateTime


class OneTimeToken(Entity):
    digest: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime())
    used_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


class UserToken(OneTimeToken):
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)


class PasswordResetToken(Base, UserToken):
    __tablename__ = "password_reset_tokens"


class EmailVerificationToken(Base, UserToken):
    __tablename__ = "email_verification_tokens"


class PlatformActivationToken(Base, UserToken):
    __tablename__ = "platform_activation_tokens"


class UserInvitation(Base, OneTimeToken):
    __tablename__ = "user_invitations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "membership_id"],
            ["tenant_memberships.tenant_id", "tenant_memberships.id"],
        ),
        Index("ix_invitation_tenant_member_created", "tenant_id", "membership_id", "created_at"),
    )

    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), index=True)
    membership_id: Mapped[str] = mapped_column(String(36))
    invited_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    delivery_status: Mapped[str] = mapped_column(String(20), server_default="UNKNOWN")


class UserMFA(Base, Entity):
    __tablename__ = "user_mfa"

    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), unique=True)
    secret_encrypted: Mapped[str] = mapped_column(String(255))
    enabled: Mapped[bool] = mapped_column(default=False)
    last_counter: Mapped[int | None] = mapped_column()


class MFARecoveryCode(Base, Entity):
    __tablename__ = "mfa_recovery_codes"

    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    digest: Mapped[str] = mapped_column(String(64), unique=True)
    used_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


class LoginAttempt(Base, Entity):
    __tablename__ = "login_attempts"
    __table_args__ = (Index("ix_attempt_subject_time", "category", "subject", "created_at"),)

    category: Mapped[str] = mapped_column(String(32))
    subject: Mapped[str] = mapped_column(String(64))
