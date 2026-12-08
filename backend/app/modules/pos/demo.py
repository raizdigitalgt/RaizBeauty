from datetime import timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.database.base import utcnow
from app.modules.appointments import models as a
from app.modules.commercial.models import PlanVersion
from app.modules.commercial.service import subscription
from app.modules.operations import models as o
from app.modules.pos import models as m
from app.modules.pos.checkout import apply_deposit, checkout, finish, refund
from app.modules.pos.schemas import Checkout, Create, FundCorrection, Refund
from app.modules.pos.service import cart, from_appointment, get_lines, movement, number
from app.modules.tenants.models import Branch, Tenant, TenantMembership
from app.modules.users.models import User


def seed_demo_finance(db):
    for tenant in db.scalars(select(Tenant).where(Tenant.is_demo.is_(True))):
        branch = db.scalar(
            select(Branch).filter_by(tenant_id=tenant.id, is_primary=True, active=True)
        )
        owner = db.scalar(
            select(User)
            .join(TenantMembership, TenantMembership.user_id == User.id)
            .where(
                TenantMembership.tenant_id == tenant.id,
                User.username == "propietario." + tenant.slug,
            )
        )
        service = db.scalar(
            select(o.Service)
            .filter_by(tenant_id=tenant.id, state="ACTIVE")
            .order_by(o.Service.code)
            .limit(1)
        )
        if not branch or not owner or not service:
            continue
        ctx = SimpleNamespace(
            id=tenant.id,
            tenant=tenant,
            branches=[branch],
            identity=SimpleNamespace(user=owner),
            membership=SimpleNamespace(all_branches=True),
            permissions=set(),
            roles={"OWNER"},
        )
        ctx.query = lambda model: select(model).where(model.tenant_id == tenant.id)
        configure_demo_service(db, ctx, service)
        if db.scalar(select(m.Sale.id).filter_by(tenant_id=tenant.id, origin="DEMO").limit(1)):
            seed_demo_credit(db, ctx, branch, service)
            seed_editable_examples(db, ctx, branch, service)
            seed_deposit_example(db, ctx, branch, service)
            recover_demo_accounts(db, ctx)
            continue
        product = m.Product(
            tenant_id=tenant.id,
            code="DEMO-POS",
            sku="DEMO-POS",
            name="Producto comercial de muestra",
            data={
                "barcode": "",
                "category": "Cuidado personal",
                "description": "",
                "unit": "unidad",
                "price_minor": 2500,
                "cost_minor": 1500,
                "state": "ACTIVE",
                "branches": [branch.id],
                "sellable": True,
            },
        )
        register = m.Register(
            tenant_id=tenant.id,
            branch_id=branch.id,
            code="DEMO-POS",
            name="Caja de demostración",
            data={"active": True, "user_ids": []},
        )
        db.add_all([product, register])
        db.flush()
        drawer = m.CashSession(
            tenant_id=tenant.id,
            branch_id=branch.id,
            register_id=register.id,
            actor_id=owner.id,
            currency=tenant.currency,
        )
        row = m.Sale(
            tenant_id=tenant.id,
            branch_id=branch.id,
            actor_id=owner.id,
            origin="DEMO",
            code=number(db, tenant.id, branch.id, "CTA"),
            currency=tenant.currency,
        )
        db.add_all([drawer, row])
        db.flush()
        movement(db, ctx, drawer, "OPENING", 7000, drawer.id)
        cart(
            db,
            ctx,
            row,
            branch,
            Create(
                branch_id=branch.id, lines=[{"service_id": service.id}, {"product_id": product.id}]
            ),
        )
        db.flush()
        checkout(
            db,
            ctx,
            row,
            Checkout(
                version=1,
                cash_session_id=drawer.id,
                payments=[
                    {"method": "CASH", "amount_minor": 2500},
                    {"method": "CARD", "amount_minor": row.total_minor - 2500},
                ],
            ),
            None,
        )
        seed_demo_credit(db, ctx, branch, service)
        seed_editable_examples(db, ctx, branch, service)
        seed_deposit_example(db, ctx, branch, service)
        recover_demo_accounts(db, ctx)


def recover_demo_accounts(db, ctx):
    if not subscription(db, ctx.id):
        return
    for appointment in db.scalars(
        ctx.query(a.Appointment).filter_by(origin="DEMO", status="COMPLETED")
    ):
        from_appointment(db, appointment, ctx.identity.user.id)


def configure_demo_service(db, ctx, service):
    if not service.code.startswith("DEMO-"):
        return
    addon = db.scalar(ctx.query(o.Addon).filter_by(name="Decoración de muestra"))
    if not addon:
        addon = o.Addon(
            tenant_id=ctx.id,
            name="Decoración de muestra",
            state="ACTIVE",
            data={"description": "", "price_minor": 500, "duration": 5, "max_quantity": 2},
        )
        db.add(addon)
        db.flush()
    if any(item["code"] == "DEMO-POS-52" for item in service.data["variants"]):
        return
    service.data = {
        **service.data,
        "addon_ids": [*service.data["addon_ids"], addon.id],
        "variants": [
            *service.data["variants"],
            {
                "code": "DEMO-POS-52",
                "name": "Acabado de muestra",
                "state": "ACTIVE",
                "price_minor": service.data["price_minor"] + 2000,
                "duration": service.data["duration"] + 10,
            },
        ],
    }


def seed_editable_examples(db, ctx, branch, service):
    contract = subscription(db, ctx.id)
    if not contract or not any(item["code"] == "DEMO-POS-52" for item in service.data["variants"]):
        return
    for label in ("Cuenta editable de demostración", "Pago parcial de demostración"):
        existing = db.scalar(ctx.query(m.Sale).filter_by(origin="DEMO", notes=label).limit(1))
        if existing:
            continue
        addon = db.scalar(ctx.query(o.Addon).filter_by(name="Decoración de muestra"))
        row = m.Sale(
            tenant_id=ctx.id,
            branch_id=branch.id,
            actor_id=ctx.identity.user.id,
            origin="DEMO",
            currency=ctx.tenant.currency,
            code=number(db, ctx.id, branch.id, "CTA"),
        )
        db.add(row)
        db.flush()
        cart(
            db,
            ctx,
            row,
            branch,
            Create(
                branch_id=branch.id,
                notes=label,
                lines=[
                    {
                        "service_id": service.id,
                        "variant_code": "DEMO-POS-52",
                        "addons": [{"id": addon.id, "quantity": 1}],
                    }
                ],
            ),
        )
        if label == "Pago parcial de demostración":
            db.flush()
            checkout(
                db,
                ctx,
                row,
                Checkout(
                    version=1,
                    partial=True,
                    payments=[
                        {
                            "method": "TRANSFER",
                            "amount_minor": row.total_minor // 2,
                            "reference": "DEMO-PARCIAL-52",
                        }
                    ],
                ),
                None,
            )


def seed_deposit_example(db, ctx, branch, service):
    from app.modules.pos.approvals import new_approval
    from app.modules.pos.funds import apply_correction, correction_details

    contract = subscription(db, ctx.id)
    plan = db.get(PlanVersion, contract.version_id) if contract else None
    if not plan or "advanced_finance" not in plan.features:
        return
    marker = "Anticipo y corrección de demostración"
    if db.scalar(ctx.query(a.Deposit).filter_by(notes=marker).limit(1)):
        return
    reviewer = db.scalar(select(User).where(User.username == "admin." + ctx.tenant.slug))
    if not reviewer:
        return
    appointments = db.scalars(
        ctx.query(a.Appointment)
        .filter_by(
            branch_id=branch.id,
            origin="DEMO",
            status="COMPLETED",
        )
        .where(~select(m.Sale.id).where(m.Sale.appointment_id == a.Appointment.id).exists())
        .order_by(a.Appointment.start.desc())
    )
    for appointment in list(appointments):
        if appointment.deposit_received or appointment.price_minor < 100:
            continue
        sale = from_appointment(db, appointment, ctx.identity.user.id)
        if sale:
            break
    else:
        return
    cart(
        db,
        ctx,
        sale,
        branch,
        Create(branch_id=branch.id, notes=marker, lines=[{"service_id": service.id}]),
    )
    inbound = min(appointment.price_minor, sale.total_minor) // 3
    deposit = a.Deposit(
        tenant_id=ctx.id,
        appointment_id=appointment.id,
        actor_id=ctx.identity.user.id,
        amount_minor=inbound,
        method="TRANSFER",
        status="CONFIRMED",
        notes=marker,
    )
    appointment.deposit_received += inbound
    db.add(deposit)
    db.flush()
    db.add_all(
        [
            m.DepositRecognition(
                tenant_id=ctx.id,
                deposit_id=deposit.id,
                actor_id=ctx.identity.user.id,
                amount_minor=inbound,
                note=marker,
            ),
            a.BookingEvent(
                tenant_id=ctx.id,
                appointment_id=appointment.id,
                actor_id=ctx.identity.user.id,
                kind="deposit_reviewed",
                details={"deposit": deposit.id, "status": "CONFIRMED"},
            ),
        ]
    )
    db.flush()
    apply_deposit(db, ctx, sale, deposit.id, None, amount_minor=inbound // 2)
    sale.finalized_at = utcnow()
    finish(db, ctx, sale, None)

    def correct(body):
        _, _, description = correction_details(db, ctx, sale, body)
        approval = new_approval(db, ctx, sale, "FUND_CORRECTION", body, description)
        approval.status, approval.reviewer_id = "APPROVED", reviewer.id
        apply_correction(db, ctx, sale, body.model_copy(update={"approval_id": approval.id}), None)

    application = db.scalar(select(m.DepositApplication).filter_by(deposit_id=deposit.id))
    ctx.permissions.add("tenant.sales.deposits.reconcile")
    try:
        correct(
            FundCorrection(
                kind="DEPOSIT_RELEASE",
                source_id=application.id,
                version=sale.version,
                amount_minor=1,
                reason="Liberación de demostración",
            )
        )
    finally:
        ctx.permissions.remove("tenant.sales.deposits.reconcile")
    checkout(
        db,
        ctx,
        sale,
        Checkout(
            version=sale.version,
            payments=[
                {
                    "method": "CARD",
                    "amount_minor": sale.total_minor - sale.deposit_minor,
                    "reference": "DEMO-52-ORIGINAL",
                }
            ],
        ),
        None,
    )
    payment = db.scalar(select(m.Payment).filter_by(sale_id=sale.id))
    correct(
        FundCorrection(
            kind="PAYMENT_DOCUMENT",
            source_id=payment.id,
            version=sale.version,
            reference="DEMO-52-CORREGIDO",
            reason="Conciliación de demostración",
        )
    )
    line = next(row for row in get_lines(db, sale) if row.step_id)
    if 0 < line.total_minor < sale.total_minor:
        refund(
            db,
            ctx,
            sale,
            Refund(
                version=sale.version,
                method="CARD",
                reason="Devolución de demostración",
                lines=[{"line_id": line.id, "quantity": 1}],
            ),
            None,
        )


def seed_demo_credit(db, ctx, branch, service):
    contract = subscription(db, ctx.id)
    plan = db.get(PlanVersion, contract.version_id) if contract else None
    if not plan or "advanced_finance" not in plan.features:
        return
    if not db.scalar(ctx.query(o.Policy).filter_by(name="finance")):
        db.add(o.Policy(tenant_id=ctx.id, name="finance", data={"credit_enabled": True}))
    customer = db.scalar(
        ctx.query(o.Customer)
        .where(
            o.Customer.code.like("DEMO-%"),
            o.Customer.state == "ACTIVE",
            o.Customer.data["branch_id"].as_string() == branch.id,
        )
        .order_by(o.Customer.code)
        .limit(1)
    )
    if not customer:
        return
    today = utcnow().astimezone(ZoneInfo(branch.timezone)).date()
    for label, offset, payment_minor in (
        ("VIGENTE", 15, 1000),
        ("VENCIDA", -16, 0),
        ("MORA", -68, 500),
    ):
        marker = "Demostración financiera 5.1 " + label
        if db.scalar(
            ctx.query(m.Sale).where(m.Sale.origin == "DEMO", m.Sale.notes == marker).limit(1)
        ):
            continue
        issued = utcnow() - timedelta(days=max(0, 10 - offset))
        row = m.Sale(
            tenant_id=ctx.id,
            branch_id=branch.id,
            actor_id=ctx.identity.user.id,
            code=number(db, ctx.id, branch.id, "CTA"),
            currency=ctx.tenant.currency,
            origin="DEMO",
            created_at=issued,
        )
        db.add(row)
        db.flush()
        cart(
            db,
            ctx,
            row,
            branch,
            Create(
                branch_id=branch.id,
                customer_id=customer.id,
                notes=marker,
                lines=[{"service_id": service.id}],
            ),
        )
        row.status, row.finalized_at, row.due_on = "CREDIT", issued, today + timedelta(days=offset)
        if 0 < payment_minor < row.total_minor:
            row.paid_minor = payment_minor
            db.add(
                m.Payment(
                    sale_id=row.id,
                    actor_id=ctx.identity.user.id,
                    amount_minor=payment_minor,
                    method="TRANSFER",
                    status="CONFIRMED",
                    reference="DEMO-51-" + label,
                    created_at=issued + timedelta(minutes=1),
                    confirmed_at=issued + timedelta(minutes=1),
                )
            )
        db.flush()
