import hmac
from datetime import timedelta
from hashlib import sha256
from typing import Annotated
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Header, HTTPException, Request
from sqlalchemy import delete, select

from app.core.config import settings as config
from app.database.base import utcnow
from app.dependencies.access import DB
from app.modules.appointments import models as a
from app.modules.appointments import schemas as s
from app.modules.appointments.realtime import signal
from app.modules.appointments.router import Idempotency, availability
from app.modules.appointments.service import (
    allocate,
    appointment_view,
    create_customer,
    exact_plan,
    idempotent,
    persist_appointment,
    release,
    reschedule,
    settings,
    transition,
)
from app.modules.operations import models as m
from app.modules.operations.public import (
    active_branches,
    public_context,
    public_service_rows,
    public_staff,
)
from app.modules.operations.service import offer_for, record
from app.modules.tenants.models import Branch, Tenant
from app.shared.api import required

router = APIRouter(prefix="/public", tags=["Reservaciones públicas"])
SessionToken = Annotated[str, Header(alias="X-Booking-Session", pattern=r"^[A-Za-z0-9_-]{43,90}$")]
Management = Annotated[str, Header(alias="X-Booking-Token", pattern=r"^[a-f0-9]{64}$")]


def digest(value):
    return sha256(value.encode()).hexdigest()


def opaque(value):
    return hmac.new(
        config().secret_key.get_secret_value().encode(), value.encode(), sha256
    ).hexdigest()


def rate(db, request, action, limit):
    bucket = utcnow().replace(minute=0, second=0, microsecond=0)
    key = opaque(f"{request.client.host if request.client else ''}:{action}:{bucket.isoformat()}")
    row = db.get(a.BookingRate, key)
    if row and row.count >= limit:
        raise HTTPException(
            429, "Demasiadas solicitudes. Intenta más tarde.", headers={"Retry-After": "3600"}
        )
    if row:
        row.count += 1
    else:
        db.add(a.BookingRate(key=key, bucket=bucket, count=1))
    db.execute(delete(a.BookingRate).where(a.BookingRate.bucket < bucket - timedelta(hours=2)))
    db.commit()


def branch_for(db, tenant, identifier):
    return required(
        db.scalar(select(Branch).filter_by(tenant_id=tenant, id=str(identifier), active=True))
    )


@router.get("/businesses/{slug}/booking-options")
def booking_options(slug: str, db: DB):
    tenant, _ = public_context(db, slug, "appointments")
    rules = settings(db, tenant.id)
    addons = {
        item.id: {"id": item.id, "name": item.name, "max_quantity": item.data["max_quantity"]}
        for item in db.scalars(select(m.Addon).filter_by(tenant_id=tenant.id, state="ACTIVE"))
    }
    services = [
        {
            "id": row.id,
            "name": row.name,
            "branches": [branch.id for branch in branches if offer_for(row, branch.id) is not None],
            "variants": [
                {"code": item["code"], "name": item["name"]}
                for item in row.data["variants"]
                if item["state"] == "ACTIVE"
            ],
            "addons": [addons[key] for key in row.data["addon_ids"] if key in addons],
        }
        for row, _, branches in public_service_rows(db, tenant)
    ]
    by_id = {item["id"]: set(item["branches"]) for item in services}
    packages = []
    if rules.multiple_services:
        for item in db.scalars(
            select(m.Package)
            .filter_by(tenant_id=tenant.id, state="ACTIVE")
            .order_by(m.Package.name)
        ):
            if not item.data.get("public"):
                continue
            steps = item.data["items"]
            if not steps or any(step["service_id"] not in by_id for step in steps):
                continue
            available = set.intersection(*(by_id[step["service_id"]] for step in steps))
            if item.data["branches"]:
                available.intersection_update(item.data["branches"])
            if available:
                packages.append(
                    {
                        "id": item.id,
                        "name": item.name,
                        "branches": sorted(available),
                        "steps": steps,
                    }
                )
    return {
        "branches": [
            {"id": row.id, "name": row.name, "timezone": row.timezone}
            for row in active_branches(db, tenant)
        ],
        "services": services,
        "packages": packages,
        "specialists": [
            {
                "id": row.id,
                "name": row.data["professional_name"] or row.name,
                "branches": row.data["branches"],
            }
            for row in public_staff(db, tenant)
            if row.data["accepts_public"]
        ],
        "rules": {
            key: getattr(rules, key)
            for key in (
                "choose_specialist",
                "automatic_specialist",
                "multiple_services",
                "public_parallel",
                "require_email",
                "cancellation",
                "rescheduling",
                "public_cancel",
                "public_reschedule",
            )
        },
        "currency": tenant.currency,
    }


def enforce_public_selection(db, tenant, selection, branch, rules, *, exact):
    if not rules.multiple_services and (len(selection.services) > 1 or selection.package_id):
        raise HTTPException(422, "El negocio permite reservar un servicio por cita.")
    if not rules.choose_specialist and any(choice.specialist_id for choice in selection.services):
        raise HTTPException(422, "El salón asignará al especialista.")
    if not rules.automatic_specialist and (
        any(not choice.specialist_id for choice in selection.services)
        or (
            selection.package_id
            and len(selection.services)
            != len(record(db, tenant, m.Package, selection.package_id, active=True).data["items"])
        )
    ):
        raise HTTPException(422, "Selecciona un especialista para cada servicio.")
    if exact:
        local = selection.start.astimezone(ZoneInfo(branch.timezone))
        now = utcnow()
        if (
            not now + timedelta(hours=rules.minimum_hours)
            <= selection.start
            <= now + timedelta(days=rules.maximum_days)
            or (local.hour * 60 + local.minute) % rules.interval
            or local.second
            or local.microsecond
        ):
            raise HTTPException(409, "El horario queda fuera de la política de reservación.")


def public_plan(plan):
    known = all(step["price_type"] in {"FIXED", "FROM"} for step in plan["steps"])
    return {
        "start": plan["start"],
        "end": plan["end"],
        "price_minor": plan["price_minor"] if known else None,
        "steps": [
            {
                key: step[key]
                for key in ("service_name", "specialist_name", "start", "end", "price_type")
            }
            for step in plan["steps"]
        ],
    }


@router.post("/businesses/{slug}/availability", response_model=s.PublicSearchResult)
def search_public(slug: str, body: s.Search, db: DB, request: Request):
    rate(db, request, "search", 120)
    tenant, _ = public_context(db, slug, "appointments")
    branch = branch_for(db, tenant.id, body.branch_id)
    rules = settings(db, tenant.id)
    enforce_public_selection(db, tenant.id, body, branch, rules, exact=False)
    return {
        "items": [
            public_plan(plan)
            for plan in availability(db, tenant.id, branch, body, rules, public=True)
        ],
        "currency": tenant.currency,
    }


@router.post("/businesses/{slug}/holds", status_code=201)
def hold_slot(
    slug: str, body: s.Selection, db: DB, request: Request, session: SessionToken, key: Idempotency
):
    rate(db, request, "hold", 25)
    tenant, _ = public_context(db, slug, "appointments")
    branch = branch_for(db, tenant.id, body.branch_id)
    rules = settings(db, tenant.id)
    owner = digest(session)

    def execute():
        enforce_public_selection(db, tenant.id, body, branch, rules, exact=True)
        now = utcnow()
        existing = db.scalar(
            select(a.Hold).where(
                a.Hold.session_hash == owner,
                a.Hold.tenant_id == tenant.id,
                a.Hold.status == "ACTIVE",
                a.Hold.expires_at > now,
            )
        )
        if existing:
            raise HTTPException(409, "Libera el horario anterior antes de elegir otro.")
        plan = exact_plan(db, tenant.id, branch, body, public=True)
        row = a.Hold(
            tenant_id=tenant.id,
            branch_id=branch.id,
            session_hash=owner,
            expires_at=min(body.start, now + timedelta(minutes=rules.hold_minutes)),
            selection=body.model_dump(mode="json"),
        )
        db.add(row)
        db.flush()
        for step in plan["steps"]:
            allocate(db, tenant.id, branch.id, step, hold=row.id)
        signal(db, tenant.id, branch.id, "availability.changed")
        return {"id": row.id, "expires_at": row.expires_at, "summary": public_plan(plan)}

    return idempotent(db, tenant.id, owner, "hold", key, body.model_dump(mode="json"), execute)


def owned_hold(db, tenant, identifier, session):
    return required(
        db.scalar(
            select(a.Hold).filter_by(
                tenant_id=tenant,
                id=str(identifier),
                session_hash=digest(session),
            )
        )
    )


@router.delete("/businesses/{slug}/holds/{identifier}")
def release_hold(slug: str, identifier: UUID, db: DB, session: SessionToken):
    tenant, _ = public_context(db, slug, "appointments")
    row = owned_hold(db, tenant.id, identifier, session)
    if row.status == "ACTIVE":
        row.status = "EXPIRED" if row.expires_at <= utcnow() else "RELEASED"
        release(db, a.Allocation.hold_id == row.id)
        signal(
            db,
            tenant.id,
            row.branch_id,
            "reservation_hold.expired" if row.status == "EXPIRED" else "availability.changed",
        )
        db.commit()
    return {"status": row.status}


@router.post("/businesses/{slug}/appointments", status_code=201)
def reserve(
    slug: str,
    body: s.PublicCreate,
    db: DB,
    request: Request,
    session: SessionToken,
    key: Idempotency,
):
    rate(db, request, "book", 25)
    tenant, _ = public_context(db, slug, "appointments")
    rules = settings(db, tenant.id)

    def execute():
        hold = owned_hold(db, tenant.id, body.hold_id, session)
        if hold.status != "ACTIVE" or hold.expires_at <= utcnow():
            raise HTTPException(409, "El bloqueo temporal venció. Selecciona un nuevo horario.")
        if not any(character.isdigit() for character in body.customer.phone) or (
            rules.require_email and not body.customer.email
        ):
            raise HTTPException(422, "Completa los datos de contacto requeridos.")
        branch = branch_for(db, tenant.id, hold.branch_id)
        selection = s.Selection.model_validate(hold.selection)
        enforce_public_selection(db, tenant.id, selection, branch, rules, exact=False)
        plan = exact_plan(db, tenant.id, branch, selection, public=True, hold=hold.id)
        customer = create_customer(db, tenant.id, branch.id, body.customer, "Portal público")
        row = persist_appointment(
            db,
            tenant,
            branch,
            selection,
            plan,
            customer,
            request,
            origin="PUBLIC",
            pending=rules.manual_confirmation,
            notes=body.notes,
            booking=rules,
        )
        release(db, a.Allocation.hold_id == hold.id)
        hold.status = "CONSUMED"
        token = opaque(f"{session}:{row.id}:management")
        db.add(
            a.ManagementToken(
                token_hash=digest(token),
                appointment_id=row.id,
                expires_at=row.end + timedelta(days=14),
            )
        )
        return {"appointment": appointment_view(db, row, private=False)}

    result = idempotent(
        db, tenant.id, digest(session), "book", key, body.model_dump(mode="json"), execute
    )
    return {
        **result,
        "management_token": opaque(f"{session}:{result['appointment']['id']}:management"),
    }


def managed(db, token):
    row = required(
        db.scalar(
            select(a.Appointment)
            .join(
                a.ManagementToken,
                a.ManagementToken.appointment_id == a.Appointment.id,
            )
            .join(Tenant, Tenant.id == a.Appointment.tenant_id)
            .where(
                a.ManagementToken.token_hash == digest(token),
                a.ManagementToken.revoked_at.is_(None),
                a.ManagementToken.expires_at > utcnow(),
                Tenant.status == "ACTIVE",
            )
        )
    )
    return row


@router.get("/appointments/manage")
def manage(db: DB, token: Management):
    row = managed(db, token)
    return appointment_view(db, row, private=False)


@router.post("/appointments/cancel")
def public_cancel(body: s.Version, db: DB, request: Request, token: Management):
    rate(db, request, "manage", 40)
    row = managed(db, token)
    rules = settings(db, row.tenant_id)
    if not rules.public_cancel or row.start <= utcnow():
        raise HTTPException(403, "Contacta al salón para cancelar.")
    transition(db, row, "cancel", body, None, request)
    db.commit()
    return appointment_view(db, row, private=False)


@router.post("/appointments/reschedule")
def public_reschedule(body: s.Reschedule, db: DB, request: Request, token: Management):
    rate(db, request, "manage", 40)
    row = managed(db, token)
    rules = settings(db, row.tenant_id)
    if (
        not rules.public_reschedule
        or row.start <= utcnow()
        or body.specialist_id
        or body.duration_minutes
    ):
        raise HTTPException(403, "Contacta al salón para reprogramar.")
    if (
        not utcnow() + timedelta(hours=rules.minimum_hours)
        <= body.start
        <= utcnow() + timedelta(days=rules.maximum_days)
    ):
        raise HTTPException(422, "La fecha no cumple la política.")
    branch = branch_for(db, row.tenant_id, row.branch_id)
    local = body.start.astimezone(ZoneInfo(branch.timezone))
    if (local.hour * 60 + local.minute) % rules.interval or local.second or local.microsecond:
        raise HTTPException(422, "Selecciona un horario permitido.")
    reschedule(db, row, branch, body, None, request, public=True)
    db.commit()
    return appointment_view(db, row, private=False)
