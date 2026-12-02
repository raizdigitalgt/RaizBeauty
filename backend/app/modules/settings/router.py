from typing import Annotated, Literal
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import EmailStr, Field, HttpUrl, field_validator
from sqlalchemy import select, text

from app.database.base import utcnow
from app.dependencies.access import DB, require_platform
from app.modules.audit.service import audit
from app.modules.automation.models import ScheduledJob
from app.modules.backups.models import BackupRecord
from app.modules.commercial.service import model_view
from app.modules.roles.models import PlatformUserRole
from app.modules.roles.policy import platform_roles
from app.modules.sessions.models import UserSession
from app.modules.settings.models import PlatformSettings
from app.modules.users.models import User
from app.shared.api import Input, Page, required

router = APIRouter(prefix="/platform", tags=["Administración de la plataforma"])
Pagination = Annotated[Page, Depends()]


class General(Input):
    platform_name: str = Field(min_length=2, max_length=120)
    commercial_name: str = Field(default="Raíz Digital", max_length=120)
    support_email: EmailStr | None = None
    support_phone: str = Field(default="", max_length=32)
    address: str = Field(default="", max_length=300)
    language: Literal["es-GT", "es", "en"] = "es-GT"
    currency: str = Field(default="GTQ", pattern=r"^[A-Z]{3}$")
    timezone: str = Field(default="America/Guatemala", max_length=64)
    logo_url: HttpUrl | None = None
    favicon_url: HttpUrl | None = None

    @field_validator("timezone")
    @classmethod
    def zone(cls, value):
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError("Usa una zona horaria IANA válida.") from None
        return value


class Appearance(Input):
    logo_url: HttpUrl | None = None
    login_image_url: HttpUrl | None = None
    accent: str = Field(default="#B784F5", pattern=r"^#[0-9A-Fa-f]{6}$")
    welcome: str = Field(default="Bienvenido a Raíz Beauty", max_length=200)


class Commercial(Input):
    trial_days: int = Field(default=14, ge=0, le=365)
    grace_days: int = Field(default=5, ge=0, le=90)
    reminders: list[Annotated[int, Field(ge=0, le=90)]] = Field(
        default_factory=lambda: [7, 3, 1, 0], max_length=15
    )
    automatic_documents: bool = False
    payment_methods: list[Literal["CASH", "TRANSFER", "DEPOSIT", "MANUAL_CARD", "OTHER"]] = Field(
        default_factory=lambda: ["CASH", "TRANSFER", "DEPOSIT", "MANUAL_CARD", "OTHER"],
        min_length=1,
        max_length=5,
    )
    transfer_instructions: str = Field(default="", max_length=1200)
    billing_information: str = Field(default="", max_length=1000)


class Security(Input):
    invitation_hours: int = Field(default=72, ge=1, le=720)


class Maintenance(Input):
    automatic_backups: bool = False
    retention_days: int = Field(default=30, ge=1, le=730)


SettingsBody = General | Appearance | Commercial | Security | Maintenance
SECTIONS = {
    "general": General,
    "appearance": Appearance,
    "commercial": Commercial,
    "security": Security,
    "maintenance": Maintenance,
}


@router.get("/settings")
def settings_view(db: DB, _account=require_platform("platform.settings.manage")):
    from app.core.config import settings

    return {
        "sections": {
            row.key: row.value
            for row in db.scalars(
                select(PlatformSettings).where(PlatformSettings.key.in_(SECTIONS))
            )
        },
        "security_policy": {
            "invite_default_hours": settings().invitation_ttl_hours,
            "production_totp": True,
            "session_controls": "env",
        },
    }


@router.put("/settings/{section}")
def save_settings(
    section: Literal["general", "appearance", "commercial", "security", "maintenance"],
    body: dict,
    db: DB,
    request: Request,
    account=require_platform("platform.settings.manage"),
):
    from pydantic import ValidationError

    try:
        value = SECTIONS[section].model_validate(body).model_dump(mode="json")
    except ValidationError:
        raise HTTPException(422, "Revisa los campos de esta sección.") from None
    row = db.scalar(
        select(PlatformSettings).where(PlatformSettings.key == section).with_for_update()
    )
    if row:
        row.value = value
    else:
        db.add(PlatformSettings(key=section, value=value))
    if section == "maintenance":
        job = db.scalar(select(ScheduledJob).where(ScheduledJob.key == "backup"))
        if job:
            job.enabled = value["automatic_backups"]
        else:
            db.add(ScheduledJob(key="backup", enabled=value["automatic_backups"], due_at=utcnow()))
    audit(
        db,
        request,
        "platform.settings_updated",
        "platform_setting",
        actor=account.user.id,
        details={"section": section},
    )
    db.commit()
    return value


@router.get("/system")
def system(db: DB, _account=require_platform("platform.settings.manage")):
    last = db.scalar(select(BackupRecord).order_by(BackupRecord.created_at.desc()).limit(1))
    return {
        "status": "ok",
        "app_version": "2.0",
        "revision": db.scalar(text("SELECT version_num FROM alembic_version")),
        "latest_backup": last.created_at if last else None,
        "jobs": [
            model_view(row) for row in db.scalars(select(ScheduledJob).order_by(ScheduledJob.key))
        ],
    }


@router.get("/sessions")
def sessions(
    db: DB,
    page: Pagination,
    user_id: UUID | None = None,
    _account=require_platform("platform.sessions.revoke"),
):
    query = select(UserSession).where(
        UserSession.revoked_at.is_(None), UserSession.expires_at > utcnow()
    )
    if user_id:
        query = query.where(UserSession.user_id == str(user_id))
    return page.run(
        db,
        query.order_by(UserSession.last_seen_at.desc()),
        lambda row: {**model_view(row, "user_agent"), "user": db.get(User, row.user_id).name},
    )


@router.delete("/sessions/{identifier}")
def revoke(
    identifier: UUID, db: DB, request: Request, account=require_platform("platform.sessions.revoke")
):
    row = required(
        db.scalar(select(UserSession).where(UserSession.id == str(identifier)).with_for_update())
    )
    if row.id == account.session.id:
        raise HTTPException(409, "Utiliza el cierre de sesión para esta sesión.")
    if not row.revoked_at:
        row.revoked_at = utcnow()
        audit(
            db,
            request,
            "platform.session_revoked",
            "session",
            actor=account.user.id,
            tenant=row.tenant_id,
            record=row.id,
        )
        db.commit()
    return {"revoked": True}


@router.get("/users/{identifier}")
def user_detail(identifier: UUID, db: DB, _account=require_platform("platform.users.manage")):
    row = required(db.get(User, str(identifier)))
    roles = platform_roles(db, row.id)
    latest = db.scalar(
        select(UserSession.last_seen_at)
        .where(UserSession.user_id == row.id)
        .order_by(UserSession.last_seen_at.desc())
        .limit(1)
    )
    return {
        **model_view(row, "password_hash"),
        "platform_roles": [role.code for role in roles],
        "last_access": latest,
    }


@router.get("/platform-staff")
def staff(db: DB, page: Pagination, _account=require_platform("platform.support.view")):
    return page.run(
        db,
        select(User)
        .where(User.id.in_(select(PlatformUserRole.user_id)), User.active.is_(True))
        .order_by(User.name),
        lambda row: {"id": row.id, "name": row.name},
    )
