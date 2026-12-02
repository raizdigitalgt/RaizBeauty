from datetime import timedelta
from secrets import token_urlsafe
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from pydantic import EmailStr, Field
from sqlalchemy import delete, select

from app.core.security import passwords
from app.database.base import utcnow
from app.dependencies.access import DB, require_platform
from app.modules.audit.service import audit
from app.modules.auth.delivery import activation_link
from app.modules.auth.models import PasswordResetToken, PlatformActivationToken
from app.modules.auth.schemas import InvitationAcceptance, Token
from app.modules.auth.service import consume, mint_one_time, revoke_sessions, source, throttle
from app.modules.roles.models import PlatformUserRole
from app.modules.roles.policy import platform_roles
from app.modules.tenants.service import get_role
from app.modules.users.models import User
from app.shared.api import Input, required

platform = APIRouter(prefix="/platform/users", tags=["Personal de plataforma"])
auth = APIRouter(prefix="/auth", tags=["Activación de plataforma"])
StaffRole = Literal["PLATFORM_SUPPORT", "PLATFORM_ADMIN"]


class StaffInvite(Input):
    email: EmailStr
    name: str = Field(min_length=2, max_length=120)
    username: str = Field(pattern=r"^[a-zA-Z0-9._-]{2,64}$")
    role: StaffRole


class StaffEdit(Input):
    name: str = Field(min_length=2, max_length=120)
    role: StaffRole | None = None


def token_user(db, model, user, route):
    db.execute(delete(model).where(model.user_id == user.id, model.used_at.is_(None)))
    raw = mint_one_time(
        db, model, timedelta(hours=1 if model is PasswordResetToken else 72), user_id=user.id
    )
    return activation_link(route, raw)


@platform.post("", status_code=201)
def invite(
    body: StaffInvite, db: DB, request: Request, account=require_platform("platform.users.manage")
):
    row = User(
        email=body.email.lower(),
        name=body.name,
        username=body.username.lower(),
        password_hash=passwords.hash(token_urlsafe(24)),
    )
    db.add(row)
    db.flush()
    db.add(PlatformUserRole(user_id=row.id, role_id=get_role(db, "platform", body.role).id))
    link = token_user(db, PlatformActivationToken, row, "/activar-plataforma")
    audit(db, request, "platform.staff_invited", "user", actor=account.user.id, record=row.id)
    db.commit()
    return {"id": row.id, "email": row.email, "activation_link": link}


@platform.patch("/{identifier}/profile")
def modify(
    identifier: UUID,
    body: StaffEdit,
    db: DB,
    request: Request,
    account=require_platform("platform.users.manage"),
):
    row = required(db.scalar(select(User).where(User.id == str(identifier)).with_for_update()))
    roles = platform_roles(db, row.id)
    if not roles or any(role.code == "SUPER_ADMIN" for role in roles):
        raise HTTPException(403, "Edita solo cuentas de personal de plataforma.")
    row.name = body.name
    if body.role:
        db.execute(delete(PlatformUserRole).where(PlatformUserRole.user_id == row.id))
        db.add(PlatformUserRole(user_id=row.id, role_id=get_role(db, "platform", body.role).id))
        revoke_sessions(db, row.id)
    audit(db, request, "platform.staff_updated", "user", actor=account.user.id, record=row.id)
    db.commit()
    return {"id": row.id, "name": row.name}


@platform.post("/{identifier}/access-link")
def access_link(
    identifier: UUID, db: DB, request: Request, account=require_platform("platform.users.manage")
):
    row = required(db.scalar(select(User).where(User.id == str(identifier)).with_for_update()))
    roles = platform_roles(db, row.id)
    if not row.active or not roles or any(role.code == "SUPER_ADMIN" for role in roles):
        raise HTTPException(403, "Esta cuenta requiere su propio procedimiento de recuperación.")
    model, route = (
        (PasswordResetToken, "/restablecer")
        if row.verified_at
        else (PlatformActivationToken, "/activar-plataforma")
    )
    link = token_user(db, model, row, route)
    audit(db, request, "platform.staff_access_link", "user", actor=account.user.id, record=row.id)
    db.commit()
    return {"id": row.id, "email": row.email, "activation_link": link}


def valid_staff(db, row):
    user = db.get(User, row.user_id)
    if not user or not user.active or user.verified_at or not platform_roles(db, user.id):
        raise HTTPException(400, "El enlace no es válido o ha expirado.")
    return user


@auth.post("/platform-invitation-info")
def preview(body: Token, db: DB, request: Request):
    from app.core.security import digest

    throttle(db, "platform_invitation_info", source(request), 30, commit=True)
    row = db.scalar(
        select(PlatformActivationToken).where(PlatformActivationToken.digest == digest(body.token))
    )
    if not row or row.used_at or row.expires_at <= utcnow():
        raise HTTPException(400, "El enlace no es válido o ha expirado.")
    valid_staff(db, row)
    return {"business": "Raíz Digital", "existing_account": False}


@auth.post("/accept-platform-invitation")
def accept(body: InvitationAcceptance, db: DB, request: Request):
    throttle(db, "platform_invitation", source(request), 20, commit=True)
    row = consume(db, PlatformActivationToken, body.token)
    user = valid_staff(db, row)
    user.verified_at = utcnow()
    user.password_hash = passwords.hash(body.password)
    audit(db, request, "platform.staff_activated", "user", actor=user.id, record=user.id)
    db.commit()
    return {"ok": True}
