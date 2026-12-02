from datetime import timedelta
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, Response
from sqlalchemy import or_, select

from app.core.security import SESSION_DAYS, check_password, digest, dummy_hash, passwords
from app.database.base import utcnow
from app.dependencies.access import DB, Account, available_branches, available_tenants, enabled_mfa
from app.modules.audit.service import audit
from app.modules.auth.models import UserMFA
from app.modules.auth.schemas import BranchChoice, Login, TenantChoice
from app.modules.auth.service import (
    clear_attempts,
    clear_cookies,
    issue,
    source,
    throttle,
    verify_factor,
)
from app.modules.commercial.service import visible_permissions
from app.modules.roles.policy import (
    member_roles,
    platform_mfa_required,
    platform_roles,
    role_permissions,
)
from app.modules.sessions.models import RefreshToken, UserSession
from app.modules.tenants.models import TenantMembership
from app.modules.users.models import User
from app.shared.api import required

router = APIRouter(prefix="/auth", tags=["Autenticación"])


def set_tenant(db, session, tenant_id):
    tenant = next(
        (item for item in available_tenants(db, session.user_id) if item.id == tenant_id), None
    )
    if not tenant:
        raise HTTPException(403, "El negocio no está disponible para esta cuenta.")
    membership = db.scalar(
        select(TenantMembership).where(
            TenantMembership.tenant_id == tenant_id,
            TenantMembership.user_id == session.user_id,
        )
    )
    branches = available_branches(db, membership)
    session.area = "tenant"
    session.tenant_id = tenant.id
    session.branch_id = branches[0].id if branches else None
    return branches


def profile(db, account):
    user, session = account.user, account.session
    tenants = available_tenants(db, user.id)
    roles = platform_roles(db, user.id)
    mfa = bool(enabled_mfa(db, user.id))
    mfa_required = platform_mfa_required(db, user.id)
    tenant = next((candidate for candidate in tenants if candidate.id == session.tenant_id), None)
    branches = []
    membership_roles = []
    permissions = set()
    commercial_state = None
    if session.area == "platform" and (mfa or not mfa_required):
        permissions = role_permissions(db, [role.id for role in roles], "PLATFORM")
    if tenant:
        membership = db.scalar(
            select(TenantMembership).where(
                TenantMembership.tenant_id == tenant.id,
                TenantMembership.user_id == user.id,
            )
        )
        membership_roles = member_roles(db, membership)
        permissions = role_permissions(db, [role.id for role in membership_roles], "TENANT")
        permissions, commercial_state = visible_permissions(db, tenant.id, permissions)
        branches = available_branches(db, membership)
    return {
        "user": {"id": user.id, "name": user.name, "username": user.username, "email": user.email},
        "area": session.area,
        "platform_available": bool(roles),
        "mfa_enabled": mfa,
        "mfa_enrollment_required": mfa_required and not mfa,
        "mfa_mandatory": mfa_required,
        "tenants": [{"id": row.id, "name": row.name} for row in tenants],
        "tenant": {
            "id": tenant.id,
            "name": tenant.name,
            "is_demo": tenant.is_demo,
            "timezone": tenant.timezone,
            "logo_url": tenant.logo_url,
        }
        if tenant
        else None,
        "branches": [
            {"id": row.id, "name": row.name, "timezone": row.timezone} for row in branches
        ],
        "branch_id": session.branch_id,
        "permissions": sorted(permissions),
        "commercial_state": commercial_state,
        "roles": [
            role.name for role in (roles if session.area == "platform" else membership_roles)
        ],
    }


@router.post("/login")
def login(body: Login, request: Request, response: Response, db: DB):
    identifier = body.identifier.lower()
    throttle(db, "login_source", source(request), 40)
    user = db.scalar(
        select(User)
        .where(or_(User.email == identifier, User.username == identifier))
        .with_for_update()
    )
    subject = throttle(db, "login_account", user.id if user else identifier, 7)
    valid = check_password(user.password_hash if user else dummy_hash(), body.password)
    if not user or not valid or not user.active or not user.verified_at:
        audit(
            db, request, "auth.login", "session", actor=user.id if user else None, result="failure"
        )
        db.commit()
        raise HTTPException(401, "No pudimos iniciar sesión con esas credenciales.")
    mfa = db.scalar(
        select(UserMFA)
        .where(UserMFA.user_id == user.id, UserMFA.enabled.is_(True))
        .with_for_update()
    )
    if mfa and not body.code:
        db.commit()
        return {"mfa_required": True}
    if mfa and not verify_factor(db, mfa, body.code):
        audit(db, request, "auth.login", "session", actor=user.id, result="failure")
        db.commit()
        raise HTTPException(401, "El código de autenticación no es válido.")
    if passwords.check_needs_rehash(user.password_hash):
        user.password_hash = passwords.hash(body.password)
    now = utcnow()
    session = UserSession(
        user_id=user.id,
        expires_at=now + timedelta(days=SESSION_DAYS),
        last_seen_at=now,
        user_agent=request.headers.get("user-agent", "")[:250],
    )
    tenants = available_tenants(db, user.id)
    if platform_roles(db, user.id) and not (platform_mfa_required(db, user.id) and not mfa):
        session.area = "platform"
    elif len(tenants) == 1:
        set_tenant(db, session, tenants[0].id)
    db.add(session)
    db.flush()
    issue(db, response, session)
    clear_attempts(db, "login_account", subject)
    audit(
        db,
        request,
        "auth.login",
        "session",
        actor=user.id,
        record=session.id,
        tenant=session.tenant_id,
        branch=session.branch_id,
    )
    db.commit()
    from app.dependencies.access import Identity

    return profile(db, Identity(user, session))


@router.post("/refresh")
def refresh(request: Request, response: Response, db: DB):
    error = HTTPException(401, "Tu sesión ha expirado. Inicia sesión de nuevo.")
    raw = request.cookies.get("rb_refresh")
    if not raw:
        raise error
    # Lock the session before inspecting token state, including in PostgreSQL.
    token_query = select(RefreshToken).where(RefreshToken.digest == digest(raw))
    session_id = db.scalar(token_query.with_only_columns(RefreshToken.session_id))
    if not session_id:
        raise error
    session = db.scalar(select(UserSession).where(UserSession.id == session_id).with_for_update())
    now = utcnow()
    token = db.scalar(token_query)
    user = db.get(User, session.user_id)
    if (
        session.revoked_at
        or session.expires_at <= now
        or token.expires_at <= now
        or not user.active
        or not user.verified_at
    ):
        raise error
    if token.used_at:
        session.revoked_at = now
        audit(
            db,
            request,
            "auth.refresh_reuse",
            "session",
            actor=user.id,
            record=session.id,
            tenant=session.tenant_id,
            branch=session.branch_id,
            result="failure",
        )
        db.commit()
        raise error
    token.used_at = now
    session.last_seen_at = now
    issue(db, response, session)
    db.commit()
    return {"ok": True}


@router.post("/logout")
def logout(request: Request, response: Response, db: DB):
    raw = request.cookies.get("rb_refresh")
    if raw:
        session = db.scalar(
            select(UserSession)
            .join(RefreshToken, RefreshToken.session_id == UserSession.id)
            .where(RefreshToken.digest == digest(raw))
            .with_for_update()
        )
        if session and not session.revoked_at:
            session.revoked_at = utcnow()
            audit(
                db,
                request,
                "auth.logout",
                "session",
                actor=session.user_id,
                record=session.id,
                tenant=session.tenant_id,
                branch=session.branch_id,
            )
            db.commit()
    clear_cookies(response)
    return {"ok": True}


@router.get("/me")
def me(account: Account, db: DB):
    return profile(db, account)


@router.post("/select-tenant")
def select_tenant(body: TenantChoice, account: Account, db: DB):
    set_tenant(db, account.session, str(body.tenant_id))
    db.commit()
    return profile(db, account)


@router.post("/select-platform")
def select_platform(account: Account, db: DB):
    if not platform_roles(db, account.user.id):
        raise HTTPException(403, "Se requiere un rol de plataforma.")
    if platform_mfa_required(db, account.user.id) and not enabled_mfa(db, account.user.id):
        raise HTTPException(403, "Activa la autenticación de dos factores.")
    account.session.area = "platform"
    account.session.tenant_id = None
    account.session.branch_id = None
    db.commit()
    return profile(db, account)


@router.post("/select-branch")
def select_branch(body: BranchChoice, account: Account, db: DB):
    session = account.session
    if session.area != "tenant":
        raise HTTPException(403, "Selecciona un negocio autorizado.")
    membership = db.scalar(
        select(TenantMembership).where(
            TenantMembership.tenant_id == session.tenant_id,
            TenantMembership.user_id == account.user.id,
            TenantMembership.active.is_(True),
        )
    )
    if not membership or session.tenant_id not in {
        tenant.id for tenant in available_tenants(db, account.user.id)
    }:
        raise HTTPException(403, "El negocio no está disponible para esta cuenta.")
    branch_id = str(body.branch_id)
    if branch_id not in {branch.id for branch in available_branches(db, membership)}:
        raise HTTPException(403, "La sucursal no está disponible para esta cuenta.")
    session.branch_id = branch_id
    db.commit()
    return profile(db, account)


@router.get("/sessions")
def list_sessions(account: Account, db: DB):
    return [
        {
            "id": row.id,
            "current": row.id == account.session.id,
            "user_agent": row.user_agent,
            "created_at": row.created_at,
            "last_seen_at": row.last_seen_at,
        }
        for row in db.scalars(
            select(UserSession)
            .where(
                UserSession.user_id == account.user.id,
                UserSession.revoked_at.is_(None),
                UserSession.expires_at > utcnow(),
            )
            .order_by(UserSession.last_seen_at.desc())
        )
    ]


@router.delete("/sessions/{session_id}")
def remove_session(
    session_id: UUID, request: Request, response: Response, account: Account, db: DB
):
    row = required(
        db.scalar(
            select(UserSession)
            .where(
                UserSession.id == str(session_id),
                UserSession.user_id == account.user.id,
            )
            .with_for_update()
        )
    )
    if not row.revoked_at:
        row.revoked_at = utcnow()
        audit(
            db,
            request,
            "session.revoke",
            "session",
            actor=account.user.id,
            record=row.id,
            tenant=row.tenant_id,
            branch=row.branch_id,
        )
        db.commit()
    if row.id == account.session.id:
        clear_cookies(response)
    return {"ok": True}
