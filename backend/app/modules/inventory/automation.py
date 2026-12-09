from datetime import timedelta
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import or_, select, update

from app.modules.commercial.service import enforce_operation
from app.modules.inventory import ledger as stock
from app.modules.inventory import models as m
from app.modules.inventory.schemas import AlertPolicy
from app.modules.notifications.models import Notification
from app.modules.notifications.service import recipients
from app.modules.operations.router import policy
from app.modules.pos.models import Product
from app.modules.tenants.models import Branch, BranchMembership, Tenant, TenantMembership


def branch_recipients(db, tenant_id, branch_id, *, owners=False):
    assigned = select(BranchMembership.membership_id).filter_by(
        branch_id=branch_id, tenant_id=tenant_id
    )
    branch_members = set(
        db.scalars(
            select(TenantMembership.user_id)
            .filter_by(tenant_id=tenant_id, active=True)
            .where(
                or_(TenantMembership.all_branches.is_(True), TenantMembership.id.in_(assigned)),
            )
        )
    )
    return recipients(db, tenant_id, owners=owners).intersection(branch_members)


def inventory_tick(db, job, now, dedup):
    db.execute(
        update(m.Reservation)
        .where(
            m.Reservation.status == "ACTIVE",
            m.Reservation.expires_at <= now,
        )
        .values(status="EXPIRED")
    )
    for opening in db.scalars(select(m.Opening).where(m.Opening.confirmed_at.is_not(None))):
        tenant = db.get(Tenant, opening.tenant_id)
        branch = db.get(Branch, opening.branch_id)
        if not tenant or tenant.status != "ACTIVE" or not branch or not branch.active:
            continue
        try:
            enforce_operation(db, tenant.id, "tenant.inventory.view")
        except HTTPException as error:
            if error.status_code == 403:
                continue
            raise
        today = now.astimezone(ZoneInfo(branch.timezone)).date()
        configured = policy(db, tenant.id, "branch:inventory:" + branch.id)
        config = AlertPolicy.model_validate(configured.data) if configured else AlertPolicy()
        if not config.enabled:
            continue
        audience = (
            branch_recipients(db, tenant.id, branch.id, owners=True)
            if config.recipients is None
            else branch_recipients(db, tenant.id, branch.id).intersection(config.recipients)
        )
        for wh in db.scalars(
            select(m.Warehouse).filter_by(tenant_id=tenant.id, branch_id=branch.id, active=True)
        ):
            if wh.kind == "QUARANTINE":
                continue
            items = (
                select(m.StockMove.item_id)
                .filter_by(tenant_id=tenant.id, warehouse_id=wh.id)
                .distinct()
            )
            for item in db.scalars(
                select(m.Item).where(m.Item.tenant_id == tenant.id, m.Item.id.in_(items))
            ):
                product = db.get(Product, item.product_id)
                if not product or product.tenant_id != tenant.id:
                    continue
                available = 0
                notices = []
                for lot_id, quantity in stock.lots_on_hand(db, wh, item.id):
                    lot = db.get(m.Lot, lot_id) if lot_id else None
                    if lot and (lot.tenant_id != tenant.id or lot.item_id != item.id):
                        continue
                    expires_on = lot.expires_on if lot else None
                    if not (lot and lot.blocked) and (not expires_on or today <= expires_on):
                        available += quantity
                    if expires_on and expires_on <= today + timedelta(
                        days=config.expiry_notice_days
                    ):
                        kind = "expired" if expires_on < today else "expiring"
                        label = "Lote vencido" if kind == "expired" else "Lote próximo a vencer"
                        notices.append((f"{lot.id}:{kind}:{expires_on}", label, lot.code))
                if available - stock.reserved_amount(db, wh, item.id) < item.minimum_milli:
                    period = today.toordinal() // config.minimum_notice_days
                    notices.append(
                        (
                            f"{item.id}:minimum:{config.minimum_notice_days}:{period}",
                            "Existencias por debajo del mínimo",
                            "",
                        )
                    )
                for key, title, info in notices:
                    if dedup(db, job, f"inventory:{wh.id}:{key}"):
                        for user_id in audience:
                            db.add(
                                Notification(
                                    tenant_id=tenant.id,
                                    user_id=user_id,
                                    title=title,
                                    body=" · ".join(
                                        filter(None, (branch.name, wh.name, product.name, info))
                                    ),
                                    kind="INVENTORY",
                                    link="/app/inventario",
                                )
                            )
