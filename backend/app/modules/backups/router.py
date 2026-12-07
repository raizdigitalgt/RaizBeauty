from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from sqlalchemy import select

from app.core.security import check_password
from app.database.base import utcnow
from app.dependencies.access import DB, require_platform
from app.modules.audit.service import audit
from app.modules.auth.models import UserMFA
from app.modules.auth.schemas import Code, CurrentPassword
from app.modules.auth.service import throttle, verify_factor
from app.modules.backups.models import BackupRecord, BackupVerification
from app.modules.backups.service import (
    delete_expired,
    encrypted_path,
    make_backup,
    restore_isolated,
    retention_boundary,
)
from app.modules.commercial.service import model_view
from app.shared.api import Input, Page, required

router = APIRouter(prefix="/platform/backups", tags=["Respaldos"])
Pagination = Annotated[Page, Depends()]


class Reconfirm(Input):
    password: CurrentPassword
    code: Code | None = None


@router.get("")
def backups(db: DB, page: Pagination, _account=require_platform("platform.backups.view")):
    expires = retention_boundary(db, utcnow())

    def view(row):
        verified = db.scalar(
            select(BackupVerification)
            .where(BackupVerification.backup_id == row.id)
            .order_by(BackupVerification.created_at.desc())
            .limit(1)
        )
        return {
            **model_view(row),
            "verified": verified.valid if verified else None,
            "expired": row.deleted_at is None and row.created_at <= expires,
        }

    return page.run(db, select(BackupRecord).order_by(BackupRecord.created_at.desc()), view)


@router.post("", status_code=201)
def create(request: Request, db: DB, account=require_platform("platform.backups.create")):
    row = make_backup(db, account.user.id)
    audit(db, request, "platform.backup_created", "backup", actor=account.user.id, record=row.id)
    db.commit()
    return model_view(row)


@router.post("/{identifier}/verify")
def verify(
    identifier: UUID, request: Request, db: DB, account=require_platform("platform.backups.create")
):
    row = required(db.get(BackupRecord, str(identifier)))
    failure = None
    try:
        manifest = restore_isolated(row)
    except HTTPException as error:
        failure = error
    db.add(BackupVerification(backup_id=row.id, actor_id=account.user.id, valid=failure is None))
    audit(
        db,
        request,
        "platform.backup_verified",
        "backup",
        actor=account.user.id,
        record=row.id,
        result="failure" if failure else "success",
    )
    db.commit()
    if failure:
        raise failure
    return {"valid": True, "manifest": manifest}


@router.post("/{identifier}/download")
def download(
    identifier: UUID,
    body: Reconfirm,
    request: Request,
    db: DB,
    account=require_platform("platform.backups.download"),
):
    throttle(db, "backup_download", account.user.id, 5, commit=True)
    if not check_password(account.user.password_hash, body.password):
        raise HTTPException(403, "No se pudo confirmar tu identidad.")
    mfa = db.scalar(
        select(UserMFA)
        .where(UserMFA.user_id == account.user.id, UserMFA.enabled.is_(True))
        .with_for_update()
    )
    if mfa and (not body.code or not verify_factor(db, mfa, body.code)):
        raise HTTPException(403, "No se pudo confirmar tu identidad.")
    row = required(db.get(BackupRecord, str(identifier)))
    try:
        payload = encrypted_path(row)
    except (OSError, ValueError):
        raise HTTPException(409, "El respaldo no está disponible o su integridad cambió.") from None
    audit(db, request, "platform.backup_downloaded", "backup", actor=account.user.id, record=row.id)
    db.commit()
    return FileResponse(
        payload, media_type="application/octet-stream", filename="raiz-" + row.id + ".rbk"
    )


@router.delete("/{identifier}")
def remove_backup(
    identifier: UUID, request: Request, db: DB, account=require_platform("platform.backups.restore")
):
    row = required(
        db.scalar(select(BackupRecord).where(BackupRecord.id == str(identifier)).with_for_update())
    )
    delete_expired(db, row, utcnow())
    audit(
        db,
        request,
        "platform.backup_retention_removed",
        "backup",
        actor=account.user.id,
        record=row.id,
    )
    db.commit()
    return {"removed": True}
