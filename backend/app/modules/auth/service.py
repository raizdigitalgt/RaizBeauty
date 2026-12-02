from datetime import timedelta
from secrets import token_urlsafe

import pyotp
from fastapi import HTTPException, Request, Response
from sqlalchemy import delete, func, select, update

from app.core.config import settings
from app.core.security import ACCESS_SECONDS, access_token, digest, encryptor
from app.database.base import utcnow
from app.modules.auth.models import LoginAttempt, MFARecoveryCode
from app.modules.sessions.models import RefreshToken, UserSession

REFRESH_PATH = "/api/v1/auth"
COOKIE_OPTIONS = {"httponly": True, "samesite": "lax"}


def set_access(response: Response, session: UserSession):
    response.set_cookie(
        "rb_access",
        access_token(session),
        path="/",
        max_age=ACCESS_SECONDS,
        secure=settings().secure,
        **COOKIE_OPTIONS,
    )


def issue(db, response, session):
    raw = token_urlsafe(48)
    db.add(RefreshToken(session_id=session.id, digest=digest(raw), expires_at=session.expires_at))
    remaining = max(0, int((session.expires_at - utcnow()).total_seconds()))
    response.set_cookie(
        "rb_refresh",
        raw,
        path=REFRESH_PATH,
        max_age=remaining,
        secure=settings().secure,
        **COOKIE_OPTIONS,
    )
    set_access(response, session)


def clear_cookies(response):
    response.delete_cookie("rb_access", path="/", secure=settings().secure, **COOKIE_OPTIONS)
    response.delete_cookie(
        "rb_refresh", path=REFRESH_PATH, secure=settings().secure, **COOKIE_OPTIONS
    )


def throttle(db, category, value, limit, *, commit=False):
    subject = digest(value)
    start = utcnow() - timedelta(minutes=15)
    count = db.scalar(
        select(func.count(LoginAttempt.id)).where(
            LoginAttempt.category == category,
            LoginAttempt.subject == subject,
            LoginAttempt.created_at > start,
        )
    )
    if count >= limit:
        raise HTTPException(
            429,
            "Demasiados intentos. Vuelve a intentarlo en unos minutos.",
            headers={"Retry-After": "900"},
        )
    db.add(LoginAttempt(category=category, subject=subject))
    if commit:
        db.commit()
    return subject


def source(request: Request):
    return request.client.host if request.client else "unknown"


def clear_attempts(db, category, subject):
    db.execute(
        delete(LoginAttempt).where(
            LoginAttempt.category == category, LoginAttempt.subject == subject
        )
    )


def mint_one_time(db, model, ttl, **fields):
    raw = token_urlsafe(32)
    db.add(model(digest=digest(raw), expires_at=utcnow() + ttl, **fields))
    return raw


def consume(db, model, raw):
    row = db.scalar(select(model).where(model.digest == digest(raw)).with_for_update())
    if not row or row.used_at or row.expires_at <= utcnow():
        raise HTTPException(400, "El enlace no es válido o ha expirado.")
    row.used_at = utcnow()
    return row


def revoke_sessions(db, user_id, except_id=None):
    statement = update(UserSession).where(
        UserSession.user_id == user_id, UserSession.revoked_at.is_(None)
    )
    if except_id:
        statement = statement.where(UserSession.id != except_id)
    db.execute(statement.values(revoked_at=utcnow()))


def consume_totp(mfa, code):
    if len(code) != 6 or not code.isascii() or not code.isdigit():
        return False
    totp = pyotp.TOTP(encryptor().decrypt(mfa.secret_encrypted.encode()).decode())
    counter = int(utcnow().timestamp()) // totp.interval
    for step in (counter, counter - 1, counter + 1):
        if mfa.last_counter is not None and step <= mfa.last_counter:
            continue
        if pyotp.utils.strings_equal(totp.generate_otp(step), code):
            mfa.last_counter = step
            return True
    return False


def verify_factor(db, mfa, code):
    if consume_totp(mfa, code):
        return True
    recovery = db.scalar(
        select(MFARecoveryCode)
        .where(
            MFARecoveryCode.user_id == mfa.user_id,
            MFARecoveryCode.digest == digest(code.upper()),
            MFARecoveryCode.used_at.is_(None),
        )
        .with_for_update()
    )
    if not recovery:
        return False
    recovery.used_at = utcnow()
    return True
