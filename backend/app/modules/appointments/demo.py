from datetime import timedelta
from uuid import NAMESPACE_URL, uuid5
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import select

from app.database.base import utcnow
from app.modules.appointments import models as a
from app.modules.appointments.schemas import Selection
from app.modules.appointments.service import (
    appointment_steps,
    exact_plan,
    persist_appointment,
    release,
)
from app.modules.operations import models as m
from app.modules.operations.router import policy
from app.modules.tenants.models import Branch, Tenant, TenantMembership
from app.modules.users.models import User


def seed_demo_appointments(db):
    for tenant in db.scalars(select(Tenant).where(Tenant.is_demo.is_(True))):
        for branch in db.scalars(select(Branch).filter_by(tenant_id=tenant.id, active=True)):
            if branch.is_primary:
                link_demo_specialist(db, tenant, branch)
            seed_branch(db, tenant, branch)
            if branch.is_primary:
                seed_parallel_sample(db, tenant, branch)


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
        if row.status == "COMPLETED":
            for step in appointment_steps(db, row.id):
                step.status = "COMPLETED"
                step.actual_start, step.actual_end = step.start, step.end
                step.performed_by = step.specialist_id
        if row.status in {"NO_SHOW", "CANCELLED"}:
            release(db, a.Allocation.appointment_id == row.id)
        if row.status == "CANCELLED":
            row.cancelled_at = row.start - timedelta(hours=1)
            row.cancellation_reason = "Demostración"
        inserted = position + 1


def seed_parallel_sample(db, tenant, branch):
    series = str(uuid5(NAMESPACE_URL, f"raiz-demo-41:{tenant.id}"))
    if db.scalar(
        select(a.Appointment.id).filter_by(tenant_id=tenant.id, series_key=series).limit(1)
    ):
        return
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
    if len(workers) < 2:
        return
    first, second = workers[:2]
    left = first.data["assignments"][0]["service_id"]
    right = next(
        (item["service_id"] for item in second.data["assignments"] if item["service_id"] != left),
        None,
    )
    customer = next(
        (
            item
            for item in db.scalars(
                select(m.Customer)
                .filter_by(tenant_id=tenant.id, state="ACTIVE")
                .order_by(m.Customer.code)
            )
            if item.code.startswith("DEMO-C") and item.data["branch_id"] == branch.id
        ),
        None,
    )
    if not right or not customer:
        return
    booking = policy(db, tenant.id, "booking")
    if booking is None:
        booking = m.Policy(tenant_id=tenant.id, name="booking", data={})
        db.add(booking)
    prior = booking.data.get("parallel_services", [])
    if not any(
        item["branch_id"] == branch.id and set(item["service_ids"]) == {left, right}
        for item in prior
    ):
        booking.data = {
            **booking.data,
            "parallel_services": [*prior, {"branch_id": branch.id, "service_ids": [left, right]}],
        }
    now = utcnow().astimezone(ZoneInfo(branch.timezone))
    for weeks in (-2, 1, 2):
        start = (now + timedelta(days=(7 - now.weekday()) % 7, weeks=weeks)).replace(
            hour=14, minute=0, second=0, microsecond=0
        )
        selection = Selection(
            branch_id=branch.id,
            start=start,
            services=[
                {"service_id": left, "specialist_id": first.id},
                {"service_id": right, "specialist_id": second.id, "offset_minutes": 0},
            ],
        )
        try:
            with db.begin_nested():
                plan = exact_plan(db, tenant.id, branch, selection)
                row = persist_appointment(
                    db, tenant, branch, selection, plan, customer, None, origin="DEMO"
                )
                row.series_key = series
                if weeks < 0:
                    row.status = "COMPLETED"
                    performed, cancelled = appointment_steps(db, row.id)
                    performed.status = "COMPLETED"
                    performed.actual_start, performed.actual_end = performed.start, performed.end
                    performed.performed_by = performed.specialist_id
                    cancelled.status = "CANCELLED"
                    release(db, a.Allocation.step_id == cancelled.id)
        except HTTPException:
            continue
