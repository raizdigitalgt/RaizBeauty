from datetime import timedelta
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import select

from app.database.base import utcnow
from app.modules.appointments import models as a
from app.modules.appointments.schemas import Selection
from app.modules.appointments.service import exact_plan, persist_appointment
from app.modules.operations import models as m
from app.modules.tenants.models import Branch, Tenant, TenantMembership
from app.modules.users.models import User


def seed_demo_appointments(db):
    for tenant in db.scalars(select(Tenant).where(Tenant.is_demo.is_(True))):
        for branch in db.scalars(select(Branch).filter_by(tenant_id=tenant.id, active=True)):
            if branch.is_primary:
                link_demo_specialist(db, tenant, branch)
            seed_branch(db, tenant, branch)


def link_demo_specialist(db, tenant, branch):
    member = db.scalar(
        select(TenantMembership.id)
        .join(User, User.id == TenantMembership.user_id)
        .where(
            TenantMembership.tenant_id == tenant.id,
            TenantMembership.active.is_(True),
            User.username == "especialista." + tenant.slug,
        )
    )
    if not member or db.scalar(
        select(m.Employee.id).filter_by(tenant_id=tenant.id, membership_id=member)
    ):
        return
    worker = next(
        (
            item
            for item in db.scalars(
                select(m.Employee)
                .where(
                    m.Employee.tenant_id == tenant.id,
                    m.Employee.membership_id.is_(None),
                    m.Employee.state == "ACTIVE",
                    m.Employee.code.startswith("DEMO-E"),
                )
                .order_by(m.Employee.code)
            )
            if item.data["specialist"] and branch.id in item.data["branches"]
        ),
        None,
    )
    if worker:
        worker.membership_id = member


def seed_branch(db, tenant, branch):
    if db.scalar(
        select(a.Appointment.id)
        .filter_by(tenant_id=tenant.id, branch_id=branch.id, origin="DEMO")
        .limit(1)
    ):
        return
    customers = [
        row
        for row in db.scalars(
            select(m.Customer)
            .filter_by(tenant_id=tenant.id, state="ACTIVE")
            .order_by(m.Customer.code)
        )
        if row.code.startswith("DEMO-C") and row.data["branch_id"] == branch.id
    ]
    workers = [
        row
        for row in db.scalars(
            select(m.Employee)
            .filter_by(tenant_id=tenant.id, state="ACTIVE")
            .order_by(m.Employee.code)
        )
        if row.code.startswith("DEMO-E")
        and branch.id in row.data["branches"]
        and row.data["assignments"]
    ]
    if not customers or not workers:
        return
    zone = ZoneInfo(branch.timezone)
    today = utcnow().astimezone(zone)
    status = ["COMPLETED", "NO_SHOW", "CANCELLED", "CONFIRMED", "PENDING_CONFIRMATION"]
    inserted = 0
    for offset in (-4, -3, -2, -1, 0, 1, 2, 3, 4, 5, 6):
        start = (today + timedelta(days=offset)).replace(hour=10, minute=0, second=0, microsecond=0)
        position = inserted if start < today else max(inserted, 3)
        if position >= len(status):
            break
        worker = workers[position % len(workers)]
        choices = [
            {"service_id": entry["service_id"], "specialist_id": worker.id}
            for entry in worker.data["assignments"][: 2 if position == 3 else 1]
        ]
        selection = Selection(branch_id=branch.id, start=start, services=choices)
        try:
            plan = exact_plan(db, tenant.id, branch, selection)
        except HTTPException:
            continue
        row = persist_appointment(
            db,
            tenant,
            branch,
            selection,
            plan,
            customers[position % len(customers)],
            None,
            origin="DEMO",
            pending=position == 4,
        )
        row.status = status[position]
        if row.status in {"NO_SHOW", "CANCELLED"}:
            from app.modules.appointments.service import release

            release(db, a.Allocation.appointment_id == row.id)
        if row.status == "CANCELLED":
            row.cancelled_at = row.start - timedelta(hours=1)
            row.cancellation_reason = "Demostración"
        inserted = position + 1
