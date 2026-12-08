from datetime import date
from typing import Literal
from uuid import UUID

from sqlalchemy import func, select

from app.dependencies.access import DB
from app.modules.appointments import models as a
from app.modules.audit.models import AuditLog
from app.modules.operations.service import authorize, get_branch
from app.modules.pos import models as m
from app.modules.pos.receivables import local_day
from app.modules.pos.router import router
from app.modules.pos.service import (
    balance,
    cash_balance,
    deposit_allocated,
    deposit_returns,
    percentage,
    recognized_deposit,
    remaining_deposit,
)


@router.get("/finance/reconciliation/payments")
def payment_queue(
    db: DB,
    branch_id: UUID,
    status: Literal["PENDING", "CONFIRMED", "REJECTED", "VOIDED"] = "PENDING",
    start: date | None = None,
    end: date | None = None,
    ctx=authorize("sales.payments.confirm"),
):
    branch = get_branch(db, ctx, branch_id)
    query = (
        select(m.Payment, m.Sale)
        .join(m.Sale, m.Payment.sale_id == m.Sale.id)
        .where(
            m.Sale.tenant_id == ctx.id,
            m.Sale.branch_id == branch.id,
            m.Payment.status == status,
            m.Payment.session_id.is_(None),
        )
        .order_by(m.Payment.created_at.desc(), m.Payment.id)
    )
    items = []
    for payment, sale in db.execute(query):
        day = local_day(payment.confirmed_at or payment.created_at, branch)
        if (start and day < start) or (end and day > end):
            continue
        items.append(
            {
                "id": payment.id,
                "sale_id": sale.id,
                "code": sale.code,
                "version": sale.version,
                "date": day,
                "method": payment.method,
                "amount_minor": payment.amount_minor,
                "currency": sale.currency,
                "reference": payment.reference,
                "status": payment.status,
                "actor_id": payment.actor_id,
                "has_attachment": payment.file_id is not None,
            }
        )
        if len(items) == 200:
            break
    return {"items": items}


@router.get("/finance/reconciliation/deposits")
def deposit_queue(db: DB, branch_id: UUID, ctx=authorize("sales.deposits.reconcile")):
    branch = get_branch(db, ctx, branch_id)
    query = (
        select(a.Deposit, m.Sale, m.DepositRecognition)
        .join(m.Sale, a.Deposit.appointment_id == m.Sale.appointment_id)
        .outerjoin(m.DepositRecognition, m.DepositRecognition.deposit_id == a.Deposit.id)
        .where(
            a.Deposit.tenant_id == ctx.id,
            m.Sale.tenant_id == ctx.id,
            m.Sale.branch_id == branch.id,
            a.Deposit.status.in_(("CONFIRMED", "REFUND_REQUIRED", "REFUNDED")),
        )
        .order_by(a.Deposit.created_at.desc())
        .limit(200)
    )
    return {
        "items": [
            {
                "id": deposit.id,
                "sale_id": sale.id,
                "code": sale.code,
                "currency": sale.currency,
                "amount_minor": deposit.amount_minor,
                "available_minor": available if deposit.status != "REFUNDED" else 0,
                "applied_minor": applied,
                "recognized_minor": recognized_deposit(db, deposit),
                "recognition_id": recognition.id if recognition else None,
                "created_at": deposit.created_at,
                "method": deposit.method,
                "deposit_status": deposit.status,
                "status": "APPLIED"
                if applied > 0 and available == 0
                else "PARTIALLY_APPLIED"
                if applied > 0
                else "RECOGNIZED"
                if recognition
                else "UNRECONCILED",
            }
            for deposit, sale, recognition in db.execute(query)
            for applied, available in [
                (deposit_allocated(db, deposit), remaining_deposit(db, deposit))
            ]
        ]
    }


def reconcile_finance(db, tenant_id=None):
    def query(model):
        statement = select(model)
        return statement.filter_by(tenant_id=tenant_id) if tenant_id else statement

    issues = []

    def flag(code, row, **details):
        issues.append({"issue": code, "id": row.id, **details})

    approvals = {row.id: row for row in db.scalars(query(m.FinancialApproval))}
    used = set()

    def verify_approval(identifier, operation, target, relation, version):
        approval = approvals.get(identifier)
        if (
            not approval
            or approval.operation != operation
            or approval.status != "CONSUMED"
            or approval.requester_id == approval.reviewer_id
            or not approval.reviewer_id
            or getattr(approval, relation) != target.id
            or approval.version != version
            or approval.tenant_id != target.tenant_id
            or approval.branch_id != target.branch_id
        ):
            flag("invalid_financial_approval", target, operation=operation, approval_id=identifier)
        elif identifier in used:
            flag("duplicate_approval_use", target, approval_id=identifier)
        else:
            used.add(identifier)

    sales = list(db.scalars(query(m.Sale)))
    for sale in sales:
        changes = list(
            db.scalars(
                select(m.FundCorrection).where(
                    (m.FundCorrection.sale_id == sale.id)
                    | (m.FundCorrection.target_sale_id == sale.id)
                )
            )
        )
        for change in changes:
            if change.sale_id == sale.id:
                verify_approval(
                    change.approval_id,
                    "FUND_CORRECTION",
                    sale,
                    "sale_id",
                    change.snapshot.get("version"),
                )
        lines = list(db.scalars(select(m.Line).filter_by(sale_id=sale.id)))
        if sale.finalized_at and not lines:
            flag("missing_lines", sale)
        if sale.total_minor != sum(
            line.total_minor for line in lines
        ) or sale.discount_minor != sum(line.discount_minor for line in lines):
            flag("line_totals", sale, total_minor=sale.total_minor)
        for line in lines:
            snapshot = line.snapshot
            if line.total_minor + line.discount_minor != line.unit_minor * line.quantity:
                flag("line_price", line, sale_id=sale.id)
            if line.step_id:
                step = db.get(a.AppointmentService, line.step_id)
                if (
                    not step
                    or step.appointment_id != sale.appointment_id
                    or step.service_id != line.service_id
                    or step.snapshot.get("variant_code") != snapshot.get("variant_code")
                    or step.snapshot.get("addons") != snapshot.get("addons")
                ):
                    flag("historical_line_changed", line, sale_id=sale.id)
            elif "package_base_minor" in snapshot:
                extras = sum(item["quantity"] * item["price_minor"] for item in snapshot["addons"])
                if line.unit_minor != snapshot["package_base_minor"] + extras:
                    flag("package_line_total", line, sale_id=sale.id)
            elif snapshot.get("quoted_unit_minor", line.unit_minor) != line.unit_minor:
                approval = approvals.get(snapshot.get("price_approval_id"))
                if not approval or approval.description.get("requested_minor") != line.unit_minor:
                    flag("price_without_approval", line, sale_id=sale.id)
            earning = db.scalar(select(m.Earning).filter_by(kind="COMMISSION", line_id=line.id))
            if earning:
                rule = snapshot.get("commission") or {}
                base = (
                    line.unit_minor * line.quantity
                    if rule.get("kind") == "GROSS"
                    else line.total_minor
                )
                expected = (
                    rule.get("amount", 0) * line.quantity
                    if rule.get("kind") == "FIXED"
                    else percentage(base, rule.get("amount", 0))
                )
                if earning.amount_minor != expected or earning.employee_id != line.specialist_id:
                    flag("commission_amount", earning, sale_id=sale.id)
        for row in db.scalars(select(m.DepositApplication).filter_by(sale_id=sale.id)):
            deposit = db.get(a.Deposit, row.deposit_id)
            recognized = db.scalar(
                select(m.DepositRecognition).filter_by(deposit_id=row.deposit_id)
            )
            if (
                not deposit
                or not recognized
                or deposit.tenant_id != sale.tenant_id
                or deposit.appointment_id != sale.appointment_id
                or row.amount_minor > deposit.amount_minor
                or remaining_deposit(db, deposit) < 0
            ):
                flag("deposit_application", row, sale_id=sale.id)
        for event in db.scalars(
            query(AuditLog).filter_by(action="pos.price_changed", record_id=sale.id)
        ):
            verify_approval(
                event.details.get("approval_id"),
                "PRICE",
                sale,
                "sale_id",
                event.details.get("version"),
            )
        for model, field in (
            (m.Payment, "paid_minor"),
            (m.DepositApplication, "deposit_minor"),
            (m.Refund, "refunded_minor"),
        ):
            statement = select(func.coalesce(func.sum(model.amount_minor), 0)).filter_by(
                sale_id=sale.id
            )
            if model == m.Payment:
                statement = statement.filter_by(status="CONFIRMED")
            actual = db.scalar(statement)
            if model == m.Payment:
                actual += sum(
                    change.amount_minor
                    if change.target_sale_id == sale.id
                    else -change.amount_minor
                    for change in changes
                    if change.kind in {"PAYMENT_REASSIGN", "PAYMENT_REVERSE"}
                )
            if model == m.DepositApplication:
                actual -= sum(
                    change.amount_minor for change in changes if change.kind == "DEPOSIT_RELEASE"
                )
            expected = getattr(sale, field)
            if actual != expected:
                flag(
                    "source_total", sale, field=field, expected_minor=expected, actual_minor=actual
                )
        if (
            sale.deposit_minor > sale.total_minor
            or balance(db, sale) < 0
            or (sale.status == "CREDIT" and balance(db, sale) <= 0)
        ):
            flag("balance", sale, balance_minor=balance(db, sale), status=sale.status)
        if sale.refunded_minor > max(
            0, min(sale.total_minor, sale.paid_minor + sale.deposit_minor - sale.tip_minor)
        ):
            flag("refund_limit", sale, refunded_minor=sale.refunded_minor)
        allocated = {}
        for refund in db.scalars(select(m.Refund).filter_by(sale_id=sale.id)):
            funds = refund.snapshot.get("funds")
            if not funds or sum(row["amount_minor"] for row in funds) != refund.amount_minor:
                flag("refund_funds_missing", refund, sale_id=sale.id)
                continue
            for fund in funds:
                key = (fund["kind"], fund["id"])
                allocated[key] = allocated.get(key, 0) + fund["amount_minor"]
                model = {
                    "PAYMENT": m.Payment,
                    "DEPOSIT": m.DepositApplication,
                    "REASSIGNED_PAYMENT": m.FundCorrection,
                }.get(key[0])
                source = db.get(model, key[1]) if model else None
                owner = (
                    source.target_sale_id
                    if isinstance(source, m.FundCorrection)
                    else source.sale_id
                    if source
                    else None
                )
                deductions = sum(
                    change.amount_minor
                    for change in changes
                    if (
                        change.application_id == key[1]
                        or (
                            change.payment_id == key[1]
                            and change.kind in {"PAYMENT_REVERSE", "PAYMENT_REASSIGN"}
                        )
                    )
                )
                if (
                    owner != sale.id
                    or fund["amount_minor"] <= 0
                    or allocated[key] + deductions > source.amount_minor
                ):
                    flag("refund_funds_invalid", refund, source_id=key[1])
        tip_sum = db.scalar(
            select(func.coalesce(func.sum(m.Earning.amount_minor), 0)).filter_by(
                sale_id=sale.id, kind="TIP"
            )
        )
        if tip_sum != sale.tip_minor:
            flag("tip_distribution", sale, expected_minor=sale.tip_minor, actual_minor=tip_sum)
        seen = set()
        for payment in db.scalars(select(m.Payment).filter_by(sale_id=sale.id, status="CONFIRMED")):
            reference = (payment.method, payment.reference.strip().casefold())
            if reference[1] and reference in seen:
                flag("duplicate_payment_reference", payment, sale_id=sale.id)
            seen.add(reference)

    for deposit in db.scalars(query(a.Deposit)):
        allocated = deposit_allocated(db, deposit)
        returned = deposit_returns(db, deposit)
        if allocated < 0 or allocated > deposit.amount_minor:
            flag("deposit_overallocated", deposit, allocated_minor=allocated)
        if (
            returned < 0
            or returned + allocated > deposit.amount_minor
            or (deposit.status == "REFUNDED" and (returned or allocated))
        ):
            flag("deposit_overreturned", deposit, returned_minor=returned)
        recognized = recognized_deposit(db, deposit)
        if not 0 <= allocated <= recognized <= deposit.amount_minor:
            flag(
                "deposit_recognition_balance",
                deposit,
                recognized_minor=recognized,
                allocated_minor=allocated,
            )
    for item in db.scalars(query(m.Settlement).filter_by(status="CONFIRMED")):
        actual = list(db.scalars(select(m.Earning).filter_by(settlement_id=item.id)))
        if (
            set(item.snapshot["entry_ids"]) != {row.id for row in actual}
            or item.snapshot["amount_minor"] != sum(row.amount_minor for row in actual)
            or any(
                row.employee_id != item.employee_id or row.currency != item.currency
                for row in actual
            )
        ):
            flag("settlement_total", item)
    for session in db.scalars(query(m.CashSession)):
        if session.closing and session.closing.get("review_required"):
            verify_approval(
                session.closing.get("approval_id"),
                "CASH_CLOSE",
                session,
                "cash_session_id",
                session.closing.get("version"),
            )
        if (
            session.closing_review
            and cash_balance(db, session) != session.closing_review["expected_minor"]
        ):
            flag("frozen_cash_changed", session)
    for entry in db.scalars(query(m.FinanceEntry).where(m.FinanceEntry.original_id.is_not(None))):
        original = db.get(m.FinanceEntry, entry.original_id)
        if (
            not original
            or original.branch_id != entry.branch_id
            or original.tenant_id != entry.tenant_id
            or original.currency != entry.currency
            or original.amount_minor * entry.amount_minor >= 0
            or abs(entry.amount_minor) > abs(original.amount_minor)
        ):
            flag("invalid_compensation", entry, original_id=entry.original_id)
        if original and entry.data.get("approval_required"):
            verify_approval(
                entry.data.get("approval_id"), "COMPENSATION", original, "finance_entry_id", 1
            )
    sources = {
        "COLLECTION": m.Payment,
        "REFUND": m.Refund,
        "OPENING": m.CashSession,
        "TIP_PAYOUT": m.Settlement,
        "COMMISSION_PAYOUT": m.Settlement,
        "EXPENSE": m.FinanceEntry,
        "INCOME": m.FinanceEntry,
        "FINANCE_REVERSAL": m.FinanceEntry,
        "DEPOSIT_RETURN": m.FundCorrection,
    }
    transfers = {}
    for item in db.scalars(query(m.Movement)):
        model = sources.get(item.kind)
        if model and (not item.reference or not db.get(model, item.reference)):
            flag("cash_source", item, kind=item.kind, reference=item.reference)
        if item.kind.startswith("TRANSFER_"):
            transfers.setdefault((item.tenant_id, item.reference), []).append(item)
    for entries in transfers.values():
        if len(entries) != 2 or sum(row.amount_minor for row in entries):
            flag("transfer_pair", entries[0], reference=entries[0].reference)
    for line_id, count in db.execute(
        query(m.Earning)
        .with_only_columns(m.Earning.line_id, func.count())
        .filter_by(kind="COMMISSION")
        .where(m.Earning.line_id.is_not(None))
        .group_by(m.Earning.line_id)
        .having(func.count() > 1)
    ):
        issues.append({"issue": "duplicate_commission", "id": line_id, "count": count})
    for row in db.scalars(query(m.Receipt)):
        kind, _, serial = row.code.partition("-")
        counter = db.get(m.Sequence, (row.tenant_id, row.branch_id, kind))
        if not counter or not serial.isdigit() or int(serial) > counter.number:
            flag("receipt_sequence", row, code=row.code)
    recovered = {sale.appointment_id for sale in sales if sale.appointment_id}
    for item in db.scalars(query(a.Appointment).filter_by(status="COMPLETED")):
        if item.id not in recovered:
            flag("pending_appointment_account", item)
    return {"mode": "read_only", "sales_checked": len(sales), "issues": issues}
