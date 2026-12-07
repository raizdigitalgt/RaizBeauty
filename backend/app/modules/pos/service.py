from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import func, select

from app.database.base import utcnow
from app.modules.appointments import models as a
from app.modules.appointments.service import appointment_steps
from app.modules.audit.service import audit
from app.modules.commercial.service import enforce_operation
from app.modules.operations import models as o
from app.modules.operations.appointments_prep import assignment_for
from app.modules.operations.router import policy
from app.modules.operations.service import branch_ids, estimate, record, require
from app.modules.pos import models as m
from app.modules.pos.schemas import Method, Policy
from app.modules.tenants.models import Branch, Tenant
from app.shared.api import required

OPEN = {"OPEN", "ON_HOLD", "PARTIALLY_PAID", "CREDIT"}
METHODS = {
    "CASH": "Efectivo",
    "CARD": "Tarjeta",
    "TRANSFER": "Transferencia",
    "BANK_DEPOSIT": "Depósito bancario",
    "OTHER": "Otro",
}


def fail(detail, code=409):
    raise HTTPException(code, detail)


def scoped(ctx, model):
    return ctx.query(model).where(model.branch_id.in_(branch_ids(ctx)))


def find(db, ctx, model, identifier):
    return required(db.scalar(scoped(ctx, model).where(model.id == str(identifier))))


def event(db, request, ctx, row, action, **details):
    audit(
        db,
        request,
        "pos." + action,
        row.__tablename__,
        record=row.id,
        tenant=ctx.id,
        branch=getattr(row, "branch_id", None),
        actor=ctx.identity.user.id,
        details=details,
    )


def number(db, tenant, branch, kind):
    counter = db.get(m.Sequence, (tenant, branch, kind))
    if counter is None:
        counter = m.Sequence(tenant_id=tenant, branch_id=branch, kind=kind, number=0)
        db.add(counter)
    counter.number += 1
    return f"{kind}-{counter.number:06d}"


def financial_policy(db, tenant):
    row = policy(db, tenant, "finance")
    return Policy.model_validate(row.data if row else {})


def proportional(amount, weights):
    if not amount:
        return [0] * len(weights)
    if not sum(weights):
        weights = [1] * len(weights)
    total = sum(weights)
    values = [amount * weight // total for weight in weights]
    order = sorted(range(len(weights)), key=lambda index: -(amount * weights[index] % total))
    for index in order[: amount - sum(values)]:
        values[index] += 1
    return values


def percentage(value, rate):
    return (value * rate + 5000) // 10000


def amount_discount(db, ctx, discount, total):
    if not discount:
        return 0
    require(db, ctx, "sales.discount")
    if discount.kind == "PERCENT" and discount.amount > 10000:
        fail("El porcentaje no puede superar 100 %.", 422)
    amount = percentage(total, discount.amount) if discount.kind == "PERCENT" else discount.amount
    if amount > total:
        fail("El descuento supera el importe.", 422)
    if amount * 10000 > total * financial_policy(db, ctx.id).discount_limit_bps:
        require(db, ctx, "sales.discount.approve")
    return amount


def get_lines(db, sale):
    return list(
        db.scalars(select(m.Line).filter_by(sale_id=sale.id).order_by(m.Line.created_at, m.Line.id))
    )


def employee(db, tenant, branch, identifier):
    row = record(db, tenant, o.Employee, identifier, active=True)
    if not row.data["specialist"] or branch not in row.data["branches"]:
        fail("El especialista no está habilitado en esta sucursal.", 404)
    return row


def commission_rule(db, tenant, service_id, specialist_id, day):
    if not specialist_id:
        return None
    rows = db.scalars(select(o.Commission).filter_by(tenant_id=tenant, state="ACTIVE"))
    applicable = [
        item
        for item in rows
        if item.data["service_id"] in {None, service_id}
        and item.data["employee_id"] in {None, specialist_id}
        and (item.data["valid_from"] or "") <= day <= (item.data["valid_until"] or "9999")
    ]
    selected = max(
        applicable,
        key=lambda row: (
            2 * bool(row.data["employee_id"]) + bool(row.data["service_id"]),
            row.data["valid_from"] or "",
            row.created_at,
            row.id,
        ),
        default=None,
    )
    return (
        {"id": selected.id, "kind": selected.data["kind"], "amount": selected.data["amount"]}
        if selected
        else None
    )


def estimated_cost(db, service, variant):
    rows = {}
    for entry in sorted(
        service.data.get("materials", []), key=lambda item: bool(item["variant_code"])
    ):
        if entry["variant_code"] in {None, variant}:
            item = db.get(o.Material, entry["material_id"])
            if item and item.tenant_id == service.tenant_id:
                rows[item.id] = (
                    item.data["cost_minor"] * entry["quantity_milli"] * (10000 + entry["waste_bps"])
                    + 5_000_000
                ) // 10_000_000
    return sum(rows.values())


def line_values(db, ctx, branch, choice):
    specialist = (
        employee(db, ctx.id, branch.id, choice.specialist_id) if choice.specialist_id else None
    )
    specialist_id = specialist.id if specialist else None
    day = utcnow().astimezone(ZoneInfo(branch.timezone)).date()
    snapshot = {
        "commission": commission_rule(
            db,
            ctx.id,
            str(choice.service_id) if choice.service_id else None,
            specialist_id,
            day.isoformat(),
        )
    }
    if choice.product_id:
        product = required(
            db.scalar(ctx.query(m.Product).where(m.Product.id == str(choice.product_id)))
        )
        data = product.data
        if (
            data["state"] != "ACTIVE"
            or not data["sellable"]
            or (data["branches"] and branch.id not in data["branches"])
        ):
            fail("Producto no disponible en esta sucursal.", 404)
        unit = data["price_minor"]
        snapshot.update(name=product.name, cost_minor=data["cost_minor"], kind="PRODUCT")
    else:
        service = record(db, ctx.id, o.Service, choice.service_id, active=True)
        assignment = (
            assignment_for(specialist, service, branch.id, choice.variant_code, day)
            if specialist
            else None
        )
        if specialist and assignment is None:
            fail("Selecciona un especialista autorizado para este servicio.", 422)
        quote = estimate(db, ctx.id, service, branch.id, choice, assignment)
        unit = quote["price_minor"]
        snapshot.update(
            name=service.name,
            kind="SERVICE",
            variant_code=choice.variant_code,
            addons=[{"id": str(item.id), "quantity": item.quantity} for item in choice.addons],
            cost_minor=estimated_cost(db, service, choice.variant_code),
        )
    discount = amount_discount(db, ctx, choice.discount, unit * choice.quantity)
    snapshot["base_discount_minor"] = discount
    if choice.discount:
        snapshot["discount_reason"] = choice.discount.reason
    return m.Line(
        service_id=str(choice.service_id) if choice.service_id else None,
        product_id=str(choice.product_id) if choice.product_id else None,
        specialist_id=specialist_id,
        quantity=choice.quantity,
        unit_minor=unit,
        total_minor=unit * choice.quantity - discount,
        discount_minor=discount,
        snapshot=snapshot,
    )


def cart(db, ctx, sale, branch, body):
    if sale.status != "OPEN" or sale.paid_minor or sale.deposit_minor or sale.finalized_at:
        fail("La cuenta ya tiene operaciones financieras o está suspendida.")
    customer = str(body.customer_id) if body.customer_id else None
    if sale.appointment_id and customer and customer != sale.customer_id:
        fail("La cuenta conserva al cliente de la cita.", 422)
    if customer and not sale.appointment_id:
        row = record(db, ctx.id, o.Customer, customer, ctx, active=True)
        if row.data["branch_id"] not in {None, branch.id}:
            fail("Cliente no disponible en esta sucursal.", 404)
    if not sale.appointment_id:
        sale.customer_id = customer
    original = []
    for line in get_lines(db, sale):
        if line.step_id:
            original.append(line)
        else:
            db.delete(line)
    lines = [*original, *(line_values(db, ctx, branch, choice) for choice in body.lines)]
    bases = [
        line.unit_minor * line.quantity - line.snapshot.get("base_discount_minor", 0)
        for line in lines
    ]
    global_discount = amount_discount(db, ctx, body.discount, sum(bases))
    gross = sum(line.unit_minor * line.quantity for line in lines)
    total_discount = gross - sum(bases) + global_discount
    if total_discount * 10000 > gross * financial_policy(db, ctx.id).discount_limit_bps:
        require(db, ctx, "sales.discount.approve")
    for line, base, portion in zip(lines, bases, proportional(global_discount, bases), strict=True):
        line.sale_id = sale.id
        line.discount_minor = line.unit_minor * line.quantity - base + portion
        line.total_minor = base - portion
        line.snapshot = {
            **line.snapshot,
            "global_discount_reason": body.discount.reason if body.discount else None,
        }
        db.add(line)
    sale.total_minor = gross - total_discount
    sale.discount_minor = total_discount
    sale.notes = body.notes


def from_appointment(db, appointment, actor=None):
    existing = db.scalar(select(m.Sale).filter_by(appointment_id=appointment.id))
    if existing:
        return existing
    if appointment.status != "COMPLETED":
        fail("La atención debe estar completada.")
    branch = db.get(Branch, appointment.branch_id)
    performed = appointment_steps(db, appointment.id)
    eligible = [step for step in performed if step.status == "COMPLETED"]
    if not eligible:
        return None
    estimates = [step.snapshot["price_minor"] for step in performed]
    if appointment.package_id:
        estimates = proportional(appointment.price_minor, estimates)
    prices = {item.id: amount for item, amount in zip(performed, estimates, strict=True)}
    sale = m.Sale(
        tenant_id=appointment.tenant_id,
        branch_id=appointment.branch_id,
        customer_id=appointment.customer_id,
        appointment_id=appointment.id,
        actor_id=actor,
        origin="APPOINTMENT",
        currency=appointment.currency,
        code=number(db, appointment.tenant_id, appointment.branch_id, "CTA"),
        total_minor=sum(prices[step.id] for step in eligible),
    )
    db.add(sale)
    db.flush()
    for step in eligible:
        specialist_id = step.performed_by or step.specialist_id
        day = (step.actual_start or step.start).astimezone(ZoneInfo(branch.timezone)).date()
        service = db.get(o.Service, step.service_id)
        snapshot = {
            **step.snapshot,
            "name": step.snapshot["service_name"],
            "kind": "SERVICE",
            "catalog_price_minor": step.snapshot["price_minor"],
            "base_discount_minor": 0,
            "cost_minor": estimated_cost(db, service, step.snapshot.get("variant_code")),
            "commission": commission_rule(
                db, appointment.tenant_id, step.service_id, specialist_id, day.isoformat()
            ),
        }
        db.add(
            m.Line(
                sale_id=sale.id,
                step_id=step.id,
                service_id=step.service_id,
                specialist_id=specialist_id,
                quantity=1,
                unit_minor=prices[step.id],
                total_minor=prices[step.id],
                snapshot=snapshot,
            )
        )
    audit(
        db,
        None,
        "pos.account_created",
        "sales",
        actor=actor,
        tenant=sale.tenant_id,
        branch=sale.branch_id,
        record=sale.id,
        details={"appointment_id": appointment.id},
    )
    db.flush()
    return sale


def sync_accounts(db, limit=30):
    candidates = db.scalars(
        select(a.Appointment)
        .join(Tenant, Tenant.id == a.Appointment.tenant_id)
        .where(
            a.Appointment.status == "COMPLETED",
            Tenant.status == "ACTIVE",
            ~select(m.Sale.id).where(m.Sale.appointment_id == a.Appointment.id).exists(),
            select(a.AppointmentService.id)
            .where(
                a.AppointmentService.appointment_id == a.Appointment.id,
                a.AppointmentService.status == "COMPLETED",
            )
            .exists(),
        )
        .order_by(a.Appointment.updated_at.desc(), a.Appointment.id)
    )
    synced = 0
    eligibility = {}
    for row in candidates:
        if row.tenant_id not in eligibility:
            try:
                enforce_operation(db, row.tenant_id, "tenant.sales.create")
            except HTTPException:
                eligibility[row.tenant_id] = False
            else:
                eligibility[row.tenant_id] = True
        if not eligibility[row.tenant_id]:
            continue
        from_appointment(db, row)
        synced += 1
        if synced >= limit:
            break


def method(db, tenant, branch, code):
    row = db.scalar(select(m.PaymentMethod).filter_by(tenant_id=tenant, code=code))
    if row:
        value = Method.model_validate({"code": row.code, **row.data})
    elif code in METHODS:
        value = Method(code=code, name=METHODS[code], kind=code)
    else:
        fail("Método de pago no disponible.", 422)
    if not value.active or (
        value.branches and branch not in {str(item) for item in value.branches}
    ):
        fail("Método de pago no habilitado en la sucursal.", 422)
    return value


def live_session(db, ctx, branch, identifier, currency):
    if not identifier:
        fail("Selecciona una caja abierta para el movimiento en efectivo.")
    row = find(db, ctx, m.CashSession, identifier)
    register = db.get(m.Register, row.register_id)
    if (
        row.closed_at
        or row.branch_id != branch
        or row.currency != currency
        or (register.data["user_ids"] and ctx.identity.user.id not in register.data["user_ids"])
    ):
        fail("La sesión de caja no está disponible.")
    return row


def cash_balance(db, session):
    return db.scalar(
        select(func.coalesce(func.sum(m.Movement.amount_minor), 0)).filter_by(session_id=session.id)
    )


def movement(db, ctx, session, kind, amount, reference=None, note=""):
    if not amount:
        return None
    if amount < 0 and cash_balance(db, session) + amount < 0:
        fail("El efectivo esperado no cubre la salida.")
    row = m.Movement(
        tenant_id=ctx.id,
        branch_id=session.branch_id,
        session_id=session.id,
        actor_id=ctx.identity.user.id,
        kind=kind,
        amount_minor=amount,
        reference=reference,
        note=note,
    )
    db.add(row)
    return row


def balance(sale):
    return sale.total_minor + sale.tip_minor - sale.paid_minor - sale.deposit_minor


def view_sale(db, row, *, detail=False):
    result = {column.key: getattr(row, column.key) for column in m.Sale.__table__.columns}
    customer = db.get(o.Customer, row.customer_id) if row.customer_id else None
    result.update(
        balance_minor=max(0, balance(row)) if row.status != "VOIDED" else 0,
        customer=customer.name if customer else "Cliente ocasional",
    )
    if detail:
        result["lines"] = [
            {
                "id": line.id,
                "step_id": line.step_id,
                "quantity": line.quantity,
                "unit_minor": line.unit_minor,
                "total_minor": line.total_minor,
                "discount_minor": line.discount_minor,
                "specialist_id": line.specialist_id,
                **{
                    key: line.snapshot.get(key)
                    for key in ("name", "kind", "variant_code", "addons")
                },
            }
            for line in get_lines(db, row)
        ]
        result["payments"] = [
            {
                "id": item.id,
                "method": item.method,
                "amount_minor": item.amount_minor,
                "change_minor": item.change_minor,
                "status": item.status,
                "created_at": item.created_at,
            }
            for item in db.scalars(
                select(m.Payment).filter_by(sale_id=row.id).order_by(m.Payment.created_at)
            )
        ]
    return result
