from datetime import timedelta
from logging import getLogger
from secrets import token_hex

import pyotp
from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, Response
from sqlalchemy import delete, select, update

from app.core.security import check_password, digest, encryptor, passwords
from app.database.base import utcnow
from app.dependencies.access import DB, Account
from app.modules.audit.service import audit
from app.modules.auth.delivery import deliver
from app.modules.auth.invitations import invitation_roles, valid_invitation
from app.modules.auth.models import (
    EmailVerificationToken,
    MFARecoveryCode,
    PasswordResetToken,
    UserMFA,
)
from app.modules.auth.schemas import (
    Change,
    Confirm,
    Email,
    Factor,
    InvitationAcceptance,
    Reset,
    Token,
)
from app.modules.auth.service import (
    clear_cookies,
    consume,
    consume_totp,
    mint_one_time,
    revoke_sessions,
    source,
    throttle,
    verify_factor,
)
from app.modules.commercial.service import ensure_slot, notify_trial_start, subscription
from app.modules.communications.service import queue_tenant
from app.modules.roles.policy import platform_mfa_required
from app.modules.users.models import User

router = APIRouter(prefix="/auth", tags=["Cuenta y doble factor"])
ACK = {"ok": True}
logger = getLogger(__name__)


def finish_password(db, request, user, password, action, except_id=None):
    user.password_hash = passwords.hash(password)
    db.execute(
        update(PasswordResetToken)
        .where(
            PasswordResetToken.user_id == user.id,
            PasswordResetToken.used_at.is_(None),
        )
        .values(used_at=utcnow())
    )
    revoke_sessions(db, user.id, except_id)
    audit(db, request, action, "user", actor=user.id, record=user.id)
    db.commit()


def deliver_account_link(*args):
    try:
        deliver(*args)
    except (HTTPException, OSError):
        logger.warning("No se pudo entregar un correo de autenticación.")


def send_link(db, request, background, email, *, verification):
    category = "request_verification" if verification else "request_reset"
    throttle(db, category, source(request), 15)
    throttle(db, category, email.lower(), 3, commit=True)
    user = db.scalar(
        select(User).where(User.email == email.lower(), User.active.is_(True)).with_for_update()
    )
    if user and (
        (verification and not user.verified_at) or (not verification and user.verified_at)
    ):
        model = EmailVerificationToken if verification else PasswordResetToken
        title = "Verifica tu correo" if verification else "Restablece tu contraseña"
        route = "/verificar" if verification else "/restablecer"
        token = mint_one_time(db, model, timedelta(minutes=30), user_id=user.id)
        db.commit()
        background.add_task(deliver_account_link, user.email, title, route, token)
    return ACK


@router.post("/forgot-password")
def forgot(body: Email, request: Request, background: BackgroundTasks, db: DB):
    return send_link(db, request, background, body.email, verification=False)


@router.post("/request-verification")
def request_verification(body: Email, request: Request, background: BackgroundTasks, db: DB):
    return send_link(db, request, background, body.email, verification=True)


@router.post("/verify-email")
def verify_email(body: Token, request: Request, db: DB):
    throttle(db, "verify_email", source(request), 25, commit=True)
    row = consume(db, EmailVerificationToken, body.token)
    user = db.get(User, row.user_id)
    if not user.active:
        raise HTTPException(400, "El enlace no es válido o ha expirado.")
    user.verified_at = user.verified_at or utcnow()
    audit(db, request, "auth.verify_email", "user", actor=user.id, record=user.id)
    db.commit()
    return ACK


@router.post("/reset-password")
def reset(body: Reset, request: Request, db: DB):
    throttle(db, "reset_password", source(request), 25, commit=True)
    row = consume(db, PasswordResetToken, body.token)
    user = db.get(User, row.user_id)
    if not user.active:
        raise HTTPException(400, "El enlace no es válido o ha expirado.")
    finish_password(db, request, user, body.password, "auth.password_reset")
    return ACK


@router.post("/change-password")
def change(body: Change, request: Request, account: Account, db: DB):
    throttle(db, "password_change", account.user.id, 7)
    if not check_password(account.user.password_hash, body.current_password):
        db.commit()
        raise HTTPException(400, "La contraseña actual no es correcta.")
    finish_password(
        db, request, account.user, body.password, "auth.password_change", account.session.id
    )
    return ACK


@router.post("/invitation-info")
def invitation_info(body: Token, request: Request, db: DB):
    throttle(db, "invitation_info", source(request), 60, commit=True)
    row, tenant, _member, user = valid_invitation(db, body.token)
    return {
        "business": tenant.name,
        "existing_account": bool(user.verified_at),
        "expires_at": row.expires_at,
    }


@router.post("/accept-invitation")
def accept_invitation(body: InvitationAcceptance, request: Request, db: DB):
    throttle(db, "invitation", source(request), 25, commit=True)
    row, tenant, member, user = valid_invitation(db, body.token, lock=True)
    ensure_slot(db, tenant.id, "users", exclude_member=member.id)
    if user.verified_at:
        if not check_password(user.password_hash, body.password):
            raise HTTPException(400, "Usa la contraseña de tu cuenta existente.")
    else:
        user.password_hash = passwords.hash(body.password)
        user.verified_at = utcnow()
    row.used_at = utcnow()
    queue_tenant(db, tenant.id, "welcome", row.id, user_ids=[user.id])
    member.active = True
    member.accepted_at = member.accepted_at or utcnow()
    if any(role.code == "OWNER" for role in invitation_roles(db, member)):
        notify_trial_start(db, subscription(db, tenant.id), user_ids=[user.id])
    audit(
        db,
        request,
        "auth.accept_invitation",
        "membership",
        actor=user.id,
        tenant=tenant.id,
        record=member.id,
    )
    db.commit()
    return ACK


def check_current(db, account, password):
    throttle(db, "mfa_account", account.user.id, 10, commit=True)
    if not check_password(account.user.password_hash, password):
        raise HTTPException(400, "La contraseña actual no es correcta.")


@router.post("/mfa/setup")
def mfa_setup(body: Confirm, request: Request, response: Response, account: Account, db: DB):
    check_current(db, account, body.password)
    mfa = db.scalar(select(UserMFA).where(UserMFA.user_id == account.user.id).with_for_update())
    if mfa and mfa.enabled:
        raise HTTPException(409, "El doble factor ya está activo.")
    secret = pyotp.random_base32()
    if mfa is None:
        mfa = UserMFA(user_id=account.user.id)
        db.add(mfa)
    mfa.secret_encrypted = encryptor().encrypt(secret.encode()).decode()
    mfa.last_counter = None
    db.commit()
    response.headers["Cache-Control"] = "no-store"
    return {
        "secret": secret,
        "uri": pyotp.TOTP(secret).provisioning_uri(account.user.email, issuer_name="Raíz Beauty"),
    }


@router.post("/mfa/verify")
def mfa_verify(body: Factor, request: Request, response: Response, account: Account, db: DB):
    check_current(db, account, body.password)
    mfa = db.scalar(select(UserMFA).where(UserMFA.user_id == account.user.id).with_for_update())
    if not mfa or mfa.enabled or not consume_totp(mfa, body.code):
        raise HTTPException(400, "El código de activación no es válido.")
    mfa.enabled = True
    codes = [token_hex(8).upper() for _ in range(10)]
    db.add_all(MFARecoveryCode(user_id=account.user.id, digest=digest(code)) for code in codes)
    revoke_sessions(db, account.user.id, account.session.id)
    audit(db, request, "auth.mfa_enabled", "user", actor=account.user.id, record=account.user.id)
    db.commit()
    response.headers["Cache-Control"] = "no-store"
    return {"recovery_codes": codes}


@router.post("/mfa/disable")
def mfa_disable(body: Factor, request: Request, account: Account, db: DB):
    if platform_mfa_required(db, account.user.id):
        raise HTTPException(403, "Esta cuenta debe conservar activo el doble factor.")
    check_current(db, account, body.password)
    mfa = db.scalar(select(UserMFA).where(UserMFA.user_id == account.user.id).with_for_update())
    if not mfa or not mfa.enabled or not verify_factor(db, mfa, body.code):
        raise HTTPException(400, "El código de autenticación no es válido.")
    db.delete(mfa)
    db.execute(delete(MFARecoveryCode).where(MFARecoveryCode.user_id == account.user.id))
    revoke_sessions(db, account.user.id)
    audit(db, request, "auth.mfa_disabled", "user", actor=account.user.id, record=account.user.id)
    db.commit()
    response = Response(status_code=204)
    clear_cookies(response)
    return response
