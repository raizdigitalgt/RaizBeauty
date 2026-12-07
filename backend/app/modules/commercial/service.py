from calendar import monthrange
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import exists, func, or_, select

from app.database.base import utcnow
from app.modules.auth.models import UserInvitation
from app.modules.commercial.models import (
    Feature,
    Plan,
    PlanVersion,
    Subscription,
    SubscriptionEvent,
    SubscriptionPeriod,
)
from app.modules.operations.access import PERMISSIONS
from app.modules.tenants.models import Branch, Tenant, TenantMembership
from app.modules.users.models import User
from app.shared.api import required

MONTHS = {"MONTHLY": 1, "QUARTERLY": 3, "SEMIANNUAL": 6, "ANNUAL": 12}
OPERABLE = {"TRIALING", "ACTIVE", "GRACE_PERIOD"}
OPERATIONS = {
    "tenant.dashboard.view": "dashboard",
    "tenant.users.view": "user_management",
    "tenant.users.create": "user_management",
    "tenant.users.update": "user_management",
    "tenant.users.deactivate": "user_management",
    "tenant.roles.view": "user_management",
    "tenant.roles.manage": "user_management",
    "tenant.settings.view": "business_settings",
    "tenant.settings.manage": "business_settings",
}
OPERATIONS.update(PERMISSIONS)
CONTROLLED = {*OPERATIONS, "tenant.branches.view", "tenant.branches.manage", "tenant.audit.view"}


def add_months(at, months, anchor=None):
    year, month = divmod(at.year * 12 + at.month - 1 + months, 12)
    return at.replace(
        year=year, month=month + 1, day=min(anchor or at.day, monthrange(year, month + 1)[1])
    )


def model_view(row, *omit):
    return {
        column.key: getattr(row, column.key)
        for column in row.__table__.columns
        if column.key not in omit
    }


def locked_tenant(db, tenant_id):
    return required(db.scalar(select(Tenant).where(Tenant.id == str(tenant_id)).with_for_update()))


def latest_version(db, plan_id):
    return db.scalar(
        select(PlanVersion)
        .where(PlanVersion.plan_id == plan_id)
        .order_by(PlanVersion.number.desc())
        .limit(1)
    )


def publish(db, plan, terms, actor_id):
    known = set(
        db.scalars(
            select(Feature.code).where(
                Feature.code.in_(terms.features), Feature.marketable.is_(True)
            )
        )
    )
    if known != set(terms.features):
        raise HTTPException(422, "Hay funcionalidades fuera del catálogo comercial.")
    last = latest_version(db, plan.id)
    row = PlanVersion(
        plan_id=plan.id,
        number=last.number + 1 if last else 1,
        limits={"users": terms.users, "branches": terms.branches, "storage_mb": terms.storage_mb},
        features=sorted(known),
        author_id=actor_id,
        **terms.model_dump(exclude={"users", "branches", "storage_mb", "features"}),
    )
    db.add(row)
    db.flush()
    return row


def subscription(db, tenant_id):
    return db.scalar(select(Subscription).where(Subscription.tenant_id == tenant_id))


def effective_state(row, now):
    if row is None:
        return "UNASSIGNED"
    if row.state in {"CANCELLED", "SUSPENDED"}:
        return row.state
    if now < row.period_end:
        return "TRIALING" if row.trial_end and now < row.trial_end else "ACTIVE"
    if now < row.grace_end:
        return "GRACE_PERIOD"
    return "EXPIRED" if row.trial_end else "PAST_DUE"


def usage(db, tenant_id, *, exclude_member=None, now=None):
    now = now or utcnow()
    pending = exists().where(
        UserInvitation.tenant_id == tenant_id,
        UserInvitation.membership_id == TenantMembership.id,
        UserInvitation.used_at.is_(None),
        UserInvitation.revoked_at.is_(None),
        UserInvitation.expires_at > now,
    )
    users = db.scalar(
        select(func.count(TenantMembership.id))
        .join(User, User.id == TenantMembership.user_id)
        .where(
            TenantMembership.tenant_id == tenant_id,
            TenantMembership.id != (exclude_member or ""),
            User.active.is_(True),
            or_(TenantMembership.active.is_(True), pending),
        )
    )
    branches = db.scalar(
        select(func.count(Branch.id)).where(Branch.tenant_id == tenant_id, Branch.active.is_(True))
    )
    return {"users": users, "branches": branches}


def ensure_slot(db, tenant_id, resource, *, exclude_member=None):
    row = subscription(db, tenant_id)
    if row is None:
        return
    version = db.get(PlanVersion, row.version_id)
    used = usage(db, tenant_id, exclude_member=exclude_member)[resource]
    limit = version.limits[resource]
    if limit is not None and used >= limit:
        name = {"users": "usuarios e invitaciones", "branches": "sucursales"}[resource]
        raise HTTPException(409, f"El plan permite un máximo de {limit} {name}.")
    if resource == "branches" and used >= 1 and "multi_branch" not in version.features:
        raise HTTPException(409, "El plan no incluye la gestión de varias sucursales.")


def validate_limits(db, tenant_id, version):
    from app.shared.files import storage_usage

    used = usage(db, tenant_id)
    excess = [
        f"{resource}: {used[resource]} de {limit}"
        for resource, limit in version.limits.items()
        if resource in used and limit is not None and used[resource] > limit
    ]
    if used["branches"] > 1 and "multi_branch" not in version.features:
        excess.append("varias sucursales sin la funcionalidad multisucursal")
    storage = storage_usage(db, tenant_id, version.limits.get("storage_mb"))
    if storage["limit_bytes"] is not None and storage["used_bytes"] > storage["limit_bytes"]:
        excess.append("almacenamiento superior al límite del plan")
    if excess:
        raise HTTPException(
            409, "Resuelve los recursos excedentes antes del cambio (" + ", ".join(excess) + ")."
        )


def active_version(db, version_id, cycle):
    version = required(db.get(PlanVersion, str(version_id)))
    plan = db.get(Plan, version.plan_id)
    if (
        plan.state != "ACTIVE"
        or latest_version(db, plan.id).id != version.id
        or cycle not in version.prices_minor
    ):
        raise HTTPException(409, "La versión o el ciclo ya no están disponibles.")
    return version


def contract(row):
    return {
        "plan_id": row.plan_id,
        "version_id": row.version_id,
        "cycle": row.cycle,
        "price_minor": row.price_minor,
        "currency": row.currency,
        "state": row.state,
        "period_start": row.period_start.isoformat(),
        "period_end": row.period_end.isoformat(),
    }


def event(db, row, action, actor, previous=None, reason=""):
    entry = SubscriptionEvent(
        tenant_id=row.tenant_id,
        subscription_id=row.id,
        actor_id=actor,
        action=action,
        previous=previous or {},
        current=contract(row),
        reason=reason,
    )
    db.add(entry)
    code = {"RENEWED": "renewed", "REACTIVATED": "reactivated", "SUSPENDED": "suspended"}.get(
        action
    )
    if action == "CREATED" and row.trial_end:
        notify_trial_start(db, row)
    elif code and not db.get(Tenant, row.tenant_id).is_demo:
        db.flush()
        notify_lifecycle(db, row, code, entry.id)


def notify_trial_start(db, row, *, user_ids=None):
    if (
        row
        and effective_state(row, utcnow()) == "TRIALING"
        and not db.get(Tenant, row.tenant_id).is_demo
    ):
        notify_lifecycle(db, row, "trial_started", row.id, user_ids=user_ids)


def notify_lifecycle(db, row, code, key, *, user_ids=None):
    from app.modules.communications.service import queue_tenant

    queue_tenant(
        db,
        row.tenant_id,
        code,
        key,
        values={
            "vencimiento": row.period_end.date().isoformat(),
            "plan": db.get(Plan, row.plan_id).name,
        },
        user_ids=user_ids,
    )


def apply_terms(row, version, cycle):
    row.plan_id, row.version_id = version.plan_id, version.id
    row.cycle, row.currency, row.price_minor = cycle, version.currency, version.prices_minor[cycle]


def create_subscription(db, tenant_id, body, actor):
    if subscription(db, tenant_id):
        raise HTTPException(409, "El negocio ya tiene una suscripción.")
    version = active_version(db, body.version_id, body.cycle)
    validate_limits(db, tenant_id, version)
    now = utcnow()
    trial_end = (
        now + timedelta(days=version.trial_days) if body.trial and version.trial_days else None
    )
    end = trial_end or add_months(now, MONTHS[body.cycle])
    row = Subscription(
        tenant_id=tenant_id,
        state="TRIALING" if trial_end else "ACTIVE",
        started_at=now,
        period_start=now,
        period_end=end,
        anchor_day=end.day if trial_end else now.day,
        grace_end=end + timedelta(days=version.grace_days),
        trial_end=trial_end,
        automatic=body.automatic,
        notes=body.notes,
    )
    apply_terms(row, version, body.cycle)
    db.add(row)
    db.flush()
    event(db, row, "CREATED", actor, reason=body.notes[:500])
    return row


def renew_paid(db, row, start, end, version_id, actor):
    if (
        row.state in {"CANCELLED", "SUSPENDED"}
        or row.period_end != start
        or row.version_id != version_id
    ):
        return False
    before = contract(row)
    db.add(
        SubscriptionPeriod(
            tenant_id=row.tenant_id,
            subscription_id=row.id,
            version_id=version_id,
            starts_at=start,
            ends_at=end,
            price_minor=row.price_minor,
            currency=row.currency,
        )
    )
    row.period_start, row.period_end, row.trial_end, row.state = start, end, None, "ACTIVE"
    row.grace_end = end + timedelta(days=db.get(PlanVersion, row.version_id).grace_days)
    event(db, row, "RENEWED", actor, before)
    return True


def feature_view(db, row):
    codes = set(db.get(PlanVersion, row.version_id).features) if row else set()
    now = utcnow()
    operational = row is None or effective_state(row, now) in OPERABLE
    return [
        {
            "code": feature.code,
            "name": feature.name,
            "contracted": feature.code in codes,
            "implemented": feature.implemented,
            "available": operational
            and feature.implemented
            and feature.code in codes
            and (feature.available_at is None or feature.available_at <= now),
        }
        for feature in db.scalars(select(Feature).order_by(Feature.category, Feature.name))
    ]


def enforce_operation(db, tenant_id, permission):
    feature_code = OPERATIONS.get(permission)
    if permission not in CONTROLLED:
        return
    row = subscription(db, tenant_id)
    if row is None:
        return
    if effective_state(row, utcnow()) not in OPERABLE:
        raise HTTPException(
            403, "La suscripción requiere atención. Consulta el área de suscripción."
        )
    if not feature_code:
        return
    feature = db.scalar(select(Feature).where(Feature.code == feature_code))
    if (
        not feature
        or not feature.implemented
        or (feature.available_at and feature.available_at > utcnow())
        or feature_code not in db.get(PlanVersion, row.version_id).features
    ):
        raise HTTPException(403, "La operación no está disponible en el plan contratado.")


def visible_permissions(db, tenant_id, permissions):
    row = subscription(db, tenant_id)
    state = effective_state(row, utcnow())
    if row is None:
        return permissions, state
    if state not in OPERABLE:
        return permissions - CONTROLLED, state
    available = {feature["code"] for feature in feature_view(db, row) if feature["available"]}
    return {
        permission
        for permission in permissions
        if permission not in OPERATIONS or OPERATIONS[permission] in available
    }, state
