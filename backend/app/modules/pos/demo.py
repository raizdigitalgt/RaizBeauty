from types import SimpleNamespace

from sqlalchemy import select

from app.modules.operations import models as o
from app.modules.pos import models as m
from app.modules.pos.checkout import checkout
from app.modules.pos.schemas import Checkout, Create
from app.modules.pos.service import cart, movement, number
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
        if (
            not branch
            or not owner
            or not service
            or db.scalar(select(m.Sale.id).filter_by(tenant_id=tenant.id, origin="DEMO").limit(1))
        ):
            continue
        ctx = SimpleNamespace(
            id=tenant.id,
            tenant=tenant,
            branches=[branch],
            identity=SimpleNamespace(user=owner),
            permissions=set(),
        )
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
        ctx.query = lambda model: select(model).where(model.tenant_id == tenant.id)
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
