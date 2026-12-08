from collections import Counter
from datetime import timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select

from app.database.base import utcnow
from app.modules.appointments import models as a
from app.modules.operations.service import require
from app.modules.pos import models as m
from app.modules.pos.service import (
    OPEN,
    adjustment_query,
    attach_financial_proof,
    balance,
    deposit_allocated,
    employee,
    event,
    fail,
    financial_policy,
    get_lines,
    live_session,
    method,
    movement,
    number,
    percentage,
    recognized_deposit,
    remaining_deposit,
    view_sale,
)
from app.modules.tenants.models import Branch, TenantSettings
from app.shared.api import required
from app.shared.files import store_file


def version(row, expected):
    if row.version != expected:
        fail("La operación cambió. Actualiza antes de intentar nuevamente.")


def apply_deposit(db, ctx, sale, identifier, request, *, amount_minor=None):
    if sale.status not in OPEN - {"ON_HOLD"} or not sale.appointment_id:
        fail("Esta cuenta no admite anticipos.")
    deposit = required(
        db.scalar(
            select(a.Deposit).filter_by(
                id=str(identifier),
                tenant_id=ctx.id,
                appointment_id=sale.appointment_id,
            )
        )
    )
    appointment = db.get(a.Appointment, sale.appointment_id)
    if (
        deposit.status != "CONFIRMED"
        or appointment.currency != sale.currency
        or appointment.branch_id != sale.branch_id
        or appointment.customer_id != sale.customer_id
    ):
        fail("El anticipo no está disponible para esta cuenta.")
    recognized = recognized_deposit(db, deposit)
    if not recognized:
        fail("Reconcilia el anticipo histórico antes de aplicarlo.")
    available = remaining_deposit(db, deposit)
    recognized_available = recognized - deposit_allocated(db, deposit)
    pending = db.scalar(
        select(func.coalesce(func.sum(m.Payment.amount_minor), 0)).filter_by(
            sale_id=sale.id, status="PENDING"
        )
    )
    amount = recognized_available if amount_minor is None else amount_minor
    if not 0 < amount <= min(available, recognized_available, balance(db, sale) - pending):
        fail("El anticipo supera el saldo pendiente.")
    application = m.DepositApplication(sale_id=sale.id, deposit_id=deposit.id, amount_minor=amount)
    db.add(application)
    db.flush()
    sale.deposit_minor += amount
    receipt(
        db,
        ctx,
        sale,
        "ANT",
        {
            "amount_minor": amount,
            "currency": sale.currency,
            "reference": deposit.id,
            "application_id": application.id,
            "method": deposit.method,
        },
        sale=sale.id,
    )
    event(
        db,
        request,
        ctx,
        sale,
        "deposit_applied",
        deposit_id=deposit.id,
        application_id=application.id,
        available_minor=available - amount,
        amount_minor=amount,
    )


def receipt(db, ctx, row, kind, snapshot, *, sale=None):
    branch = db.get(Branch, row.branch_id)
    policy = financial_policy(db, ctx.id)
    appearance = db.scalar(select(TenantSettings).filter_by(tenant_id=ctx.id))
    logo = (
        f"/api/v1/public/logos/{appearance.logo_file_id}"
        if appearance and appearance.logo_file_id
        else ctx.tenant.logo_url
    )
    result = m.Receipt(
        tenant_id=ctx.id,
        branch_id=branch.id,
        sale_id=sale,
        code=number(db, ctx.id, branch.id, kind),
        kind=kind,
        source_id=row.id,
        snapshot={
            "business": policy.receipt_business_name or ctx.tenant.name,
            "nit": (policy.receipt_nit or ctx.tenant.nit) if policy.receipt_show_nit else None,
            "branch": branch.name,
            "address": policy.receipt_address or branch.address,
            "phone": policy.receipt_phone or branch.phone,
            "cashier": ctx.identity.user.name,
            "issued_at": utcnow().isoformat(),
            "thanks": policy.receipt_text,
            "policy": policy.receipt_policy,
            "paper": policy.receipt_paper,
            "logo_url": logo if policy.receipt_show_logo else None,
            **snapshot,
        },
    )
    db.add(result)
    db.flush()
    return result


def payment_receipt(db, ctx, sale, payment):
    return receipt(
        db,
        ctx,
        sale,
        "ABO",
        {
            "currency": sale.currency,
            "code": sale.code,
            "payment_id": payment.id,
            "amount_minor": payment.amount_minor,
            "method": payment.method,
            "reference": payment.reference,
            "remaining_minor": balance(db, sale),
        },
        sale=sale.id,
    )


def earn(db, sale):
    for line in get_lines(db, sale):
        rule = line.snapshot.get("commission")
        if not rule or not line.specialist_id or rule["kind"] == "NONE":
            continue
        base = line.unit_minor * line.quantity if rule["kind"] == "GROSS" else line.total_minor
        amount = (
            rule["amount"] * line.quantity
            if rule["kind"] == "FIXED"
            else percentage(base, rule["amount"])
        )
        if amount:
            db.add(
                m.Earning(
                    tenant_id=sale.tenant_id,
                    branch_id=sale.branch_id,
                    sale_id=sale.id,
                    line_id=line.id,
                    employee_id=line.specialist_id,
                    kind="COMMISSION",
                    currency=sale.currency,
                    amount_minor=amount,
                    snapshot={**rule, "base_minor": base, "line": line.snapshot["name"]},
                )
            )


def finish(db, ctx, sale, request, *, earn_commissions=True):
    if balance(db, sale) == 0:
        sale.status = "PAID"
        if earn_commissions and (
            "tenant.commissions.view_all" in ctx.permissions
            or any(line.snapshot.get("commission") for line in get_lines(db, sale))
        ):
            from fastapi import HTTPException

            from app.modules.commercial.service import enforce_operation

            try:
                enforce_operation(db, ctx.id, "tenant.commissions.view_all")
            except HTTPException:
                pass
            else:
                earn(db, sale)
    else:
        sale.status = "CREDIT" if sale.due_on else "PARTIALLY_PAID"
    sale.version += 1
    db.flush()
    if sale.status == "PAID":
        result = view_sale(db, sale, detail=True)
        snapshot = {
            key: result[key]
            for key in (
                "code",
                "customer",
                "currency",
                "total_minor",
                "deposit_minor",
                "paid_minor",
                "discount_minor",
                "tip_minor",
                "adjustment_minor",
                "payments",
                "lines",
            )
        }
        for item in snapshot["payments"]:
            item.pop("created_at")
        receipt(db, ctx, sale, "VTA", snapshot, sale=sale.id)
        event(db, request, ctx, sale, "sale_paid", total_minor=sale.total_minor)


def checkout(db, ctx, sale, body, request, *, approval_preview=False):
    version(sale, body.version)
    if sale.status not in OPEN - {"ON_HOLD"} or not get_lines(db, sale):
        fail("La cuenta no está disponible para cobrar.")
    if body.credit_due or body.approval_id:
        require(db, ctx, "receivables.manage")
        if sale.finalized_at or not body.credit_due:
            fail("El vencimiento de una cuenta emitida se cambia mediante autorización.")
        branch = db.get(Branch, sale.branch_id)
        local = utcnow().astimezone(ZoneInfo(branch.timezone)).date()
        policy = financial_policy(db, ctx.id)
        if not policy.credit_enabled or not sale.customer_id or body.credit_due < local:
            fail(
                "El crédito requiere política activa, cliente identificado y vencimiento vigente.",
                422,
            )
        sale.due_on = body.credit_due
    if body.tips:
        require(db, ctx, "tips.manage")
        if sale.finalized_at or sale.tip_minor:
            fail("La distribución de propinas ya está cerrada.")
        seen = set()
        for tip in body.tips:
            specialist = (
                employee(db, ctx.id, sale.branch_id, tip.specialist_id)
                if tip.specialist_id
                else None
            )
            key = specialist.id if specialist else None
            if key in seen:
                fail("Consolida la propina por beneficiario.", 422)
            seen.add(key)
            sale.tip_minor += tip.amount_minor
            db.add(
                m.Earning(
                    tenant_id=ctx.id,
                    branch_id=sale.branch_id,
                    sale_id=sale.id,
                    employee_id=key,
                    currency=sale.currency,
                    kind="TIP",
                    amount_minor=tip.amount_minor,
                    snapshot={},
                )
            )
    for identifier in body.deposit_ids:
        apply_deposit(db, ctx, sale, identifier, request)
    for leg in body.payments:
        config = method(db, ctx.id, sale.branch_id, leg.method)
        if (
            config.requires_reference
            and not leg.reference
            or config.requires_attachment
            and not leg.attachment
        ):
            fail("Completa la referencia y el comprobante del método.", 422)
        tendered = leg.tendered_minor if leg.tendered_minor is not None else leg.amount_minor
        if tendered < leg.amount_minor or (config.kind != "CASH" and tendered != leg.amount_minor):
            fail("El vuelto solo corresponde al efectivo recibido.", 422)
        if config.kind == "CASH" and config.requires_confirmation:
            fail("El efectivo se confirma al recibirse.", 422)
        pending = db.scalar(
            select(func.coalesce(func.sum(m.Payment.amount_minor), 0)).filter_by(
                sale_id=sale.id, status="PENDING"
            )
        )
        if leg.amount_minor > balance(db, sale) - pending:
            fail("El pago supera el saldo disponible.")
        session = (
            live_session(db, ctx, sale.branch_id, body.cash_session_id, sale.currency)
            if config.kind == "CASH"
            else None
        )
        payment = m.Payment(
            sale_id=sale.id,
            actor_id=ctx.identity.user.id,
            session_id=session.id if session else None,
            amount_minor=leg.amount_minor,
            change_minor=tendered - leg.amount_minor,
            method=leg.method,
            reference=leg.reference,
            status="PENDING" if config.requires_confirmation else "CONFIRMED",
            confirmed_at=None if config.requires_confirmation else utcnow(),
            file_id=store_file(db, ctx.id, leg.attachment, "documents") if leg.attachment else None,
        )
        db.add(payment)
        db.flush()
        if payment.status == "CONFIRMED":
            sale.paid_minor += leg.amount_minor
            if session:
                movement(db, ctx, session, "COLLECTION", leg.amount_minor, payment.id)
            event(
                db,
                request,
                ctx,
                sale,
                "payment_confirmed",
                payment_id=payment.id,
                amount_minor=leg.amount_minor,
            )
            if sale.finalized_at or sale.due_on:
                payment_receipt(db, ctx, sale, payment)
    if body.tips and balance(db, sale):
        fail("La propina debe quedar efectivamente pagada en la misma operación.")
    if balance(db, sale) and not (body.partial or sale.due_on):
        fail("Completa los pagos confirmados o autoriza el saldo parcial.")
    if balance(db, sale) and not (body.payments or body.deposit_ids or sale.due_on):
        fail("Registra un pago o un crédito autorizado.", 422)
    if body.credit_due:
        from app.modules.pos.approvals import consume

        credit_balance = (
            m.Sale.total_minor
            + m.Sale.tip_minor
            - m.Sale.paid_minor
            - m.Sale.deposit_minor
            + adjustment_query(m.Sale.id).correlate(m.Sale).scalar_subquery()
        )
        open_accounts = list(
            db.execute(
                select(m.Sale.due_on, credit_balance, Branch.timezone)
                .join(Branch, Branch.id == m.Sale.branch_id)
                .where(
                    m.Sale.tenant_id == ctx.id,
                    m.Sale.customer_id == sale.customer_id,
                    m.Sale.currency == sale.currency,
                    m.Sale.id != sale.id,
                    m.Sale.status.in_(OPEN),
                    m.Sale.due_on.is_not(None),
                    credit_balance > 0,
                )
            )
        )
        exceeds_policy = balance(db, sale) > 0 and (
            body.credit_due > local + timedelta(days=policy.credit_days)
            or len(open_accounts) >= policy.credit_max_open
            or (
                policy.credit_limit_minor > 0
                and balance(db, sale) + sum(amount for _, amount, _ in open_accounts)
                > policy.credit_limit_minor
            )
            or (
                not policy.credit_overdue_allowed
                and any(
                    due < utcnow().astimezone(ZoneInfo(zone)).date()
                    for due, _, zone in open_accounts
                )
            )
        )
        if exceeds_policy and not policy.credit_exceptions_allowed:
            fail("El crédito excede las condiciones configuradas.", 422)
        if not approval_preview:
            approval = consume(db, ctx, sale, "CREDIT", body, mandatory=exceeds_policy)
            if approval and approval.description["amount_minor"] != balance(db, sale):
                fail("El saldo del crédito cambió desde la autorización.")
    sale.finalized_at = sale.finalized_at or utcnow()
    finish(db, ctx, sale, request)
    return view_sale(db, sale, detail=True)


def refund_funds(db, sale, total):
    """Allocate merchant refunds to payments first, then deposit applications."""
    used = Counter()
    legacy = 0
    for item in db.scalars(select(m.Refund).filter_by(sale_id=sale.id)):
        funds = item.snapshot.get("funds")
        if funds is None:
            legacy += item.amount_minor
        else:
            for fund in funds:
                used[(fund["kind"], fund["id"])] += fund["amount_minor"]
    payments = list(
        db.scalars(
            select(m.Payment)
            .filter_by(sale_id=sale.id, status="CONFIRMED")
            .order_by(m.Payment.confirmed_at, m.Payment.id)
        )
    )
    deposits = list(
        db.scalars(
            select(m.DepositApplication)
            .filter_by(sale_id=sale.id)
            .order_by(m.DepositApplication.created_at, m.DepositApplication.id)
        )
    )
    incoming = list(
        db.scalars(
            select(m.FundCorrection)
            .filter_by(target_sale_id=sale.id)
            .order_by(m.FundCorrection.created_at, m.FundCorrection.id)
        )
    )
    for change in db.scalars(select(m.FundCorrection).filter_by(sale_id=sale.id)):
        if change.kind in {"PAYMENT_REVERSE", "PAYMENT_REASSIGN"}:
            used[("PAYMENT", change.payment_id)] += change.amount_minor
        elif change.kind == "DEPOSIT_RELEASE":
            used[("DEPOSIT", change.application_id)] += change.amount_minor
    if legacy and deposits:
        fail("La devolución histórica requiere conciliar sus orígenes antes de continuar.")
    funds = []
    reserved = sale.tip_minor + legacy
    for kind, records in (
        ("PAYMENT", payments),
        ("REASSIGNED_PAYMENT", incoming),
        ("DEPOSIT", deposits),
    ):
        for row in records:
            effective = max(0, row.amount_minor - used[(kind, row.id)])
            # Reserve tips against the original inflows before counting previous refunds.
            reserved_here = min(reserved, row.amount_minor)
            amount = min(total, max(0, effective - reserved_here))
            reserved -= reserved_here
            if amount:
                fund = {"kind": kind, "id": row.id, "amount_minor": amount}
                if kind == "DEPOSIT":
                    fund["deposit_id"] = row.deposit_id
                if kind == "REASSIGNED_PAYMENT":
                    fund["payment_id"] = row.payment_id
                funds.append(fund)
                total -= amount
            if not total:
                return funds
    fail("Las fuentes originales no cubren la devolución.")


def refund(db, ctx, sale, body, request):
    version(sale, body.version)
    if sale.status not in {"PAID", "PARTIALLY_REFUNDED"}:
        fail("La cuenta no admite una devolución.")
    returned = Counter()
    for item in db.scalars(select(m.Refund).filter_by(sale_id=sale.id)):
        for line in item.snapshot["lines"]:
            returned[line["id"]] += line["quantity"]
    lines = {line.id: line for line in get_lines(db, sale)}
    selections = []
    seen = set()
    for choice in body.lines:
        line = required(lines.get(str(choice.line_id)))
        previous = returned[line.id]
        if line.id in seen or previous + choice.quantity > line.quantity:
            fail("La cantidad supera el saldo de la línea.", 422)
        seen.add(line.id)
        value = (
            line.total_minor * (previous + choice.quantity) // line.quantity
            - line.total_minor * previous // line.quantity
        )
        selections.append(
            {
                "id": line.id,
                "quantity": choice.quantity,
                "amount_minor": value,
                "name": line.snapshot["name"],
            }
        )
        commission = db.scalar(select(m.Earning).filter_by(line_id=line.id, kind="COMMISSION"))
        if commission:
            adjustment = (
                commission.amount_minor * (previous + choice.quantity) // line.quantity
                - commission.amount_minor * previous // line.quantity
            )
            if adjustment:
                db.add(
                    m.Earning(
                        tenant_id=ctx.id,
                        branch_id=sale.branch_id,
                        sale_id=sale.id,
                        employee_id=commission.employee_id,
                        currency=sale.currency,
                        kind="ADJUSTMENT",
                        amount_minor=-adjustment,
                        snapshot={"line_id": line.id},
                    )
                )
    total = sum(item["amount_minor"] for item in selections)
    if total <= 0 or total > min(
        sale.total_minor - sale.refunded_minor,
        sale.paid_minor + sale.deposit_minor - sale.tip_minor - sale.refunded_minor,
    ):
        fail("La devolución excede el saldo efectivamente cobrado.")
    funds = refund_funds(db, sale, total)
    config = method(db, ctx.id, sale.branch_id, body.method)
    session = (
        live_session(db, ctx, sale.branch_id, body.cash_session_id, sale.currency)
        if config.kind == "CASH"
        else None
    )
    row = m.Refund(
        sale_id=sale.id,
        actor_id=ctx.identity.user.id,
        amount_minor=total,
        method=body.method,
        session_id=session.id if session else None,
        snapshot={"lines": selections, "reason": body.reason, "funds": funds},
    )
    db.add(row)
    db.flush()
    attach_financial_proof(db, ctx, "REFUND", row.id, body.attachment)
    if session:
        movement(db, ctx, session, "REFUND", -total, row.id)
    sale.refunded_minor += total
    sale.status = "REFUNDED" if sale.refunded_minor == sale.total_minor else "PARTIALLY_REFUNDED"
    sale.version += 1
    receipt(
        db,
        ctx,
        sale,
        "DEV",
        {"amount_minor": total, "currency": sale.currency, **row.snapshot},
        sale=sale.id,
    )
    event(db, request, ctx, sale, "sale_refunded", refund_id=row.id, amount_minor=total)
    return view_sale(db, sale, detail=True)
