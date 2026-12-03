from datetime import timedelta
from shutil import disk_usage
from typing import Annotated, Literal
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import EmailStr, Field, HttpUrl, field_validator
from sqlalchemy import func, select, text

from app.core.config import settings
from app.core.observability import APP_VERSION
from app.database.base import utcnow
from app.dependencies.access import DB, require_platform
from app.modules.audit.service import audit
from app.modules.automation.models import JobExecution, ScheduledJob
from app.modules.backups.models import BackupRecord
from app.modules.backups.service import root
from app.modules.commercial.service import model_view
from app.modules.communications.models import EmailOutbox
from app.modules.communications.service import get_settings_row
from app.modules.roles.models import PlatformUserRole
from app.modules.roles.policy import platform_roles
from app.modules.sessions.models import UserSession
from app.modules.settings.models import PlatformSettings
from app.modules.users.models import User
from app.shared.api import Input, Page, required

router = APIRouter(prefix="/platform", tags=["Administración de la plataforma"])
public = APIRouter(prefix="/public", tags=["Apariencia pública"])
Pagination = Annotated[Page, Depends()]


class General(Input):
    platform_name: str = Field(default="Raíz Beauty", min_length=2, max_length=120)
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
    login_logo_url: HttpUrl | None = None
    login_image_url: HttpUrl | None = None
    accent: str = Field(default="#B784F5", pattern=r"^#[0-9A-Fa-f]{6}$")
    secondary: str = Field(default="#D4B5FF", pattern=r"^#[0-9A-Fa-f]{6}$")
    welcome: str = Field(default="Bienvenido a Raíz Beauty", max_length=200)
    slogan: str = Field(default="La belleza de tener todo bajo control.", max_length=160)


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


@public.get("/appearance")
def appearance(db: DB):
    rows = {
        row.key: row.value
        for row in db.scalars(
            select(PlatformSettings).where(PlatformSettings.key.in_(["general", "appearance"]))
        )
    }
    general = General.model_validate(rows.get("general", {})).model_dump(mode="json")
    visual = Appearance.model_validate(rows.get("appearance", {})).model_dump(mode="json")
    return {
        **{
            key: general[key]
            for key in (
                "platform_name",
                "commercial_name",
                "support_email",
                "support_phone",
                "address",
                "favicon_url",
            )
        },
        **visual,
        "logo_url": general["logo_url"] or visual["logo_url"],
        "login_logo_url": visual["login_logo_url"] or visual["logo_url"] or general["logo_url"],
    }


@router.delete("/settings/appearance")
def reset_appearance(
    db: DB, request: Request, account=require_platform("platform.settings.manage")
):
    sections = {
        row.key: row
        for row in db.scalars(
            select(PlatformSettings)
            .where(PlatformSettings.key.in_(["general", "appearance"]))
            .with_for_update()
        )
    }
    if "appearance" in sections:
        db.delete(sections["appearance"])
    if "general" in sections:
        row = sections["general"]
        row.value = {**row.value, "logo_url": None, "favicon_url": None}
    audit(db, request, "platform.appearance_reset", "platform_setting", actor=account.user.id)
    db.commit()
    return appearance(db)


@router.get("/system")
def system(db: DB, _account=require_platform("platform.settings.manage")):
    last = db.scalar(
        select(BackupRecord)
        .where(BackupRecord.deleted_at.is_(None))
        .order_by(BackupRecord.created_at.desc())
        .limit(1)
    )
    now = utcnow()
    jobs = list(db.scalars(select(ScheduledJob).order_by(ScheduledJob.key)))
    heartbeat = next((row for row in jobs if row.key == "worker"), None)
    scheduled = [row for row in jobs if row.enabled]
    executions = dict(
        db.execute(select(JobExecution.outcome, func.count()).group_by(JobExecution.outcome)).all()
    )
    emails = dict(
        db.execute(select(EmailOutbox.state, func.count()).group_by(EmailOutbox.state)).all()
    )
    smtp = get_settings_row(db)
    try:
        path = root()
        storage = {
            "status": "ready" if path.is_dir() else "not_initialized",
            "free_bytes": disk_usage(path).free if path.is_dir() else None,
        }
    except (HTTPException, OSError):
        storage = {"status": "unavailable", "free_bytes": None}
    return {
        "status": "ok",
        "database": "ready",
        "storage": storage,
        "app_version": APP_VERSION,
        "revision": db.scalar(text("SELECT version_num FROM alembic_version")),
        "latest_backup": last.created_at if last else None,
        "smtp": {
            "enabled": smtp.enabled if smtp else settings().smtp_available,
            "last_test": smtp.last_test if smtp else None,
        },
        "worker": {
            "status": "OFFLINE"
            if not heartbeat
            or heartbeat.last_outcome == "MANUAL"
            or heartbeat.last_run < now - timedelta(minutes=2)
            else "DEGRADED"
            if heartbeat.last_outcome == "FAILED"
            or any(row.last_outcome == "FAILED" for row in scheduled)
            else "RUNNING",
            "last_run": heartbeat.last_run if heartbeat else None,
            "last_success_at": heartbeat.last_success_at if heartbeat else None,
            "next_run": min((row.due_at for row in scheduled), default=None),
            "pending": len(scheduled) + emails.get("PENDING", 0) + emails.get("SENDING", 0),
            "completed": executions.get("DONE", 0) + emails.get("SENT", 0),
            "failed": executions.get("FAILED", 0) + emails.get("FAILED", 0),
        },
        "jobs": [model_view(row) for row in jobs if row.key != "worker"],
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
