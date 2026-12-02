from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import select

from app.database.base import utcnow
from app.dependencies.access import DB, require_platform
from app.modules.billing.models import BillingDocument, Payment
from app.modules.billing.service import document_view, refund_total
from app.modules.commercial.models import Plan, PlanVersion, Subscription, SubscriptionEvent
from app.modules.commercial.service import MONTHS, add_months, effective_state
from app.modules.settings.models import PlatformSettings
from app.modules.support.models import Ticket
from app.modules.support.router import ticket_view
from app.modules.tenants.models import Tenant
from app.shared.documents import csv_export, pdf, xlsx_export

router = APIRouter(prefix="/platform", tags=["Reportes"])
Report = Literal["revenue", "subscriptions", "businesses", "payments", "support"]


def bounds(db, start, end):
    conf = db.scalar(select(PlatformSettings).where(PlatformSettings.key == "general"))
    zone = ZoneInfo(
        conf.value.get("timezone", "America/Guatemala") if conf else "America/Guatemala"
    )
    now = utcnow().astimezone(zone)
    a = (
        datetime.combine(start, datetime.min.time(), zone)
        if start
        else now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    )
    b = datetime.combine(end + timedelta(days=1), datetime.min.time(), zone) if end else now
    if b < a or b - a > timedelta(days=740):
        raise HTTPException(422, "Escoge un rango válido de hasta dos años.")
    return a, b


def tenant_ids(demo):
    return select(Tenant.id).where(Tenant.is_demo.is_(demo))


def confirmed(db, a, b, demo):
    return db.scalars(
        select(Payment)
        .where(
            Payment.state.in_(["CONFIRMED", "REFUNDED"]),
            Payment.paid_at >= a,
            Payment.paid_at < b,
            Payment.tenant_id.in_(tenant_ids(demo)),
        )
        .order_by(Payment.paid_at)
    )


def report_rows(db, name, a, b, demo):
    now = utcnow()
    if name == "businesses":
        header = ["Negocio", "Tipo", "Estado", "Creado"]
        query = (
            select(Tenant)
            .where(Tenant.created_at >= a, Tenant.created_at < b, Tenant.is_demo.is_(demo))
            .order_by(Tenant.created_at)
        )
        rows = [
            [row.name, row.business_type, row.status, row.created_at.isoformat()]
            for row in db.scalars(query)
        ]
    elif name == "payments":
        header = ["Referencia", "Estado", "Moneda", "Importe menor", "Fecha"]
        query = (
            select(Payment)
            .where(
                Payment.paid_at >= a, Payment.paid_at < b, Payment.tenant_id.in_(tenant_ids(demo))
            )
            .order_by(Payment.paid_at)
        )
        rows = [
            [row.reference, row.state, row.currency, row.amount_minor, row.paid_at.isoformat()]
            for row in db.scalars(query)
        ]
    elif name == "subscriptions":
        header = ["Negocio", "Plan", "Estado", "Ciclo", "Moneda", "Importe menor", "Vencimiento"]
        query = (
            select(Subscription)
            .where(
                Subscription.started_at >= a,
                Subscription.started_at < b,
                Subscription.tenant_id.in_(tenant_ids(demo)),
            )
            .order_by(Subscription.period_end)
        )
        rows = [
            [
                db.get(Tenant, row.tenant_id).name,
                db.get(Plan, row.plan_id).name,
                effective_state(row, now),
                row.cycle,
                row.currency,
                row.price_minor,
                row.period_end.isoformat(),
            ]
            for row in db.scalars(query)
        ]
    elif name == "support":
        header = [
            "Negocio",
            "Asunto",
            "Estado",
            "Prioridad",
            "Creado",
            "Primera respuesta en segundos",
        ]
        query = (
            select(Ticket)
            .where(
                Ticket.created_at >= a,
                Ticket.created_at < b,
                Ticket.tenant_id.in_(tenant_ids(demo)),
            )
            .order_by(Ticket.created_at)
        )
        rows = [
            [
                db.get(Tenant, row.tenant_id).name,
                row.subject,
                row.state,
                row.priority,
                row.created_at.isoformat(),
                ticket_view(db, row, detail=True, staff=True)["first_response_seconds"],
            ]
            for row in db.scalars(query)
        ]
    else:
        header = ["Mes", "Plan", "Moneda", "Cobrado neto en unidades menores"]
        amounts = {}
        for row in confirmed(db, a, b, demo):
            document = db.get(BillingDocument, row.document_id)
            plan = db.get(Plan, db.get(PlanVersion, document.version_id).plan_id)
            key = (row.paid_at.astimezone(a.tzinfo).strftime("%Y-%m"), plan.name, row.currency)
            amounts[key] = amounts.get(key, 0) + row.amount_minor - refund_total(db, row.id)
        rows = [[*key, value] for key, value in sorted(amounts.items())]
    return header, rows


@router.get("/reports/{name}")
def report(
    name: Report,
    db: DB,
    start: date | None = None,
    end: date | None = None,
    page: int = 1,
    demo: bool = False,
    _account=require_platform("platform.reports.view"),
):
    if not 1 <= page <= 10000:
        raise HTTPException(422, "La página no es válida.")
    columns, rows = report_rows(db, name, *bounds(db, start, end), demo)
    return {
        "columns": columns,
        "rows": rows[(page - 1) * 50 : page * 50],
        "total": len(rows),
        "page": page,
        "size": 50,
    }


@router.get("/reports/{name}/export")
def export(
    name: Report,
    request: Request,
    db: DB,
    format: Literal["csv", "xlsx", "pdf"] = "csv",
    start: date | None = None,
    end: date | None = None,
    demo: bool = False,
    _account=require_platform("platform.reports.export"),
):
    columns, rows = report_rows(db, name, *bounds(db, start, end), demo)
    if len(rows) > 5000:
        raise HTTPException(422, "Acota el reporte a 5000 registros para exportarlo.")
    if format == "csv":
        return csv_export(columns, rows, name)
    if format == "xlsx":
        return xlsx_export(columns, rows, name)
    return pdf(
        [
            "RAÍZ BEAUTY | Reporte de plataforma",
            " · ".join(columns),
            *[" · ".join(str(v or "") for v in row) for row in rows],
        ],
        name,
    )


def recurring_series(db, start, end, demo):
    stop = min(end, utcnow())
    events = iter(
        db.scalars(
            select(SubscriptionEvent)
            .where(
                SubscriptionEvent.tenant_id.in_(tenant_ids(demo)),
                SubscriptionEvent.created_at < stop,
            )
            .order_by(SubscriptionEvent.created_at)
        )
    )
    pending = next(events, None)
    snapshots, result = {}, []
    month = start.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    while month < stop:
        next_month = add_months(month, 1)
        cutoff = min(stop, next_month)
        totals = {}
        while pending and pending.created_at < cutoff:
            snapshots[pending.subscription_id] = pending.current
            pending = next(events, None)
        for agreement in snapshots.values():
            if agreement.get("state") not in {"ACTIVE", "GRACE_PERIOD"}:
                continue
            version = db.get(PlanVersion, agreement["version_id"])
            if (
                datetime.fromisoformat(agreement["period_end"]) + timedelta(days=version.grace_days)
                < cutoff
            ):
                continue
            currency = agreement["currency"]
            totals[currency] = (
                totals.get(currency, Decimal(0))
                + Decimal(agreement["price_minor"]) / MONTHS[agreement["cycle"]]
            )
        result.extend(
            {
                "month": month.strftime("%Y-%m"),
                "currency": code,
                "mrr_minor": int(amount.quantize(Decimal(1), rounding=ROUND_HALF_UP)),
            }
            for code, amount in totals.items()
        )
        month = next_month
    return result


@router.get("/commercial-dashboard")
def dashboard(
    db: DB,
    start: date | None = None,
    end: date | None = None,
    demo: bool = False,
    _account=require_platform("platform.reports.view"),
):
    a, b = bounds(db, start, end)
    now = utcnow()
    ids = tenant_ids(demo)
    contracts = list(
        db.scalars(
            select(Subscription)
            .where(Subscription.tenant_id.in_(ids))
            .order_by(Subscription.period_end)
        )
    )
    states, plans, currencies = {}, {}, {}
    series, upcoming = {}, []
    for row in contracts:
        state = effective_state(row, now)
        states[state] = states.get(state, 0) + 1
        name = db.get(Plan, row.plan_id).name
        plans[name] = plans.get(name, 0) + 1
        totals = currencies.setdefault(
            row.currency, {"mrr_minor": Decimal(0), "collected_minor": 0, "balance_minor": 0}
        )
        if state in {"ACTIVE", "GRACE_PERIOD"}:
            totals["mrr_minor"] += Decimal(row.price_minor) / MONTHS[row.cycle]
        if now <= row.period_end <= now + timedelta(days=30) and state not in {
            "CANCELLED",
            "SUSPENDED",
        }:
            upcoming.append(
                {
                    "id": row.id,
                    "business": db.get(Tenant, row.tenant_id).name,
                    "ends_at": row.period_end,
                    "plan": name,
                }
            )
    payments = list(confirmed(db, a, b, demo))
    for row in payments:
        net = row.amount_minor - refund_total(db, row.id)
        currency = currencies.setdefault(
            row.currency, {"mrr_minor": Decimal(0), "collected_minor": 0, "balance_minor": 0}
        )
        currency["collected_minor"] += net
        key = (row.paid_at.astimezone(a.tzinfo).strftime("%Y-%m"), row.currency)
        series[key] = series.get(key, 0) + net
    for row in db.scalars(
        select(BillingDocument).where(
            BillingDocument.state.not_in(["DRAFT", "VOIDED"]), BillingDocument.tenant_id.in_(ids)
        )
    ):
        currency = currencies.setdefault(
            row.currency, {"mrr_minor": Decimal(0), "collected_minor": 0, "balance_minor": 0}
        )
        currency["balance_minor"] += document_view(db, row)["balance_minor"]
    for value in currencies.values():
        value["arr_minor"] = int(
            (value["mrr_minor"] * 12).quantize(Decimal(1), rounding=ROUND_HALF_UP)
        )
        value["mrr_minor"] = int(value["mrr_minor"].quantize(Decimal(1), rounding=ROUND_HALF_UP))
    businesses, changes = {}, {}
    for row in db.scalars(
        select(Tenant).where(
            Tenant.created_at >= a, Tenant.created_at < b, Tenant.is_demo.is_(demo)
        )
    ):
        key = row.created_at.astimezone(a.tzinfo).strftime("%Y-%m")
        businesses[key] = businesses.get(key, 0) + 1
    for row in db.scalars(
        select(SubscriptionEvent).where(
            SubscriptionEvent.created_at >= a,
            SubscriptionEvent.created_at < b,
            SubscriptionEvent.action.in_(["RENEWED", "CANCELLED"]),
            SubscriptionEvent.tenant_id.in_(ids),
        )
    ):
        month = row.created_at.astimezone(a.tzinfo).strftime("%Y-%m")
        values = changes.setdefault(month, {"renewals": 0, "cancellations": 0})
        values["renewals" if row.action == "RENEWED" else "cancellations"] += 1
    tickets = list(
        db.scalars(
            select(Ticket)
            .where(Ticket.state.not_in(["CLOSED", "RESOLVED"]), Ticket.tenant_id.in_(ids))
            .order_by(Ticket.created_at.desc())
        )
    )
    return {
        "states": states,
        "plans": plans,
        "money": currencies,
        "upcoming": upcoming[:20],
        "upcoming_count": len(upcoming),
        "recurring": recurring_series(db, a, b, demo),
        "collected": [
            {"month": month, "currency": currency, "amount_minor": value}
            for (month, currency), value in sorted(series.items())
        ],
        "businesses": [{"month": key, "count": value} for key, value in sorted(businesses.items())],
        "changes": [{"month": key, **value} for key, value in sorted(changes.items())],
        "recent_payments": [
            {
                "id": row.id,
                "reference": row.reference,
                "currency": row.currency,
                "amount_minor": row.amount_minor,
                "paid_at": row.paid_at,
            }
            for row in reversed(payments[-5:])
        ],
        "open_tickets": len(tickets),
        "recent_tickets": [
            {"id": row.id, "subject": row.subject, "state": row.state} for row in tickets[:5]
        ],
    }
