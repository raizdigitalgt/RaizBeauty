from collections import Counter, defaultdict

from sqlalchemy import select

from app.database.base import utcnow
from app.modules.appointments import models as appointment
from app.modules.inventory import models as m
from app.modules.inventory.vendor_returns import credit_minor
from app.modules.pos import models as pos
from app.modules.pos.reconciliation import reconcile_finance


def reconcile_inventory(db, tenant_id=None):
    def rows(model):
        query = select(model)
        return db.scalars(query.filter_by(tenant_id=tenant_id) if tenant_id else query)

    issues = []

    def flag(code, row):
        issues.append({"issue": code, "id": row.id, "branch_id": getattr(row, "branch_id", None)})

    warehouses = {row.id: row for row in rows(m.Warehouse)}
    items = {row.id: row for row in rows(m.Item)}
    lots = {row.id: row for row in rows(m.Lot)}
    documents = {row.id: row for row in rows(m.Document)}
    events = {row.id: row for row in rows(m.DocumentEvent)}
    openings = {row.id: row for row in rows(m.Opening)}
    fulfillments = {row.id: row for row in rows(m.Fulfillment)}
    opened = {(row.tenant_id, row.branch_id): row for row in openings.values() if row.confirmed_at}
    origins = {
        "OPENING": openings,
        "PURCHASE": events,
        "TRANSFER_IN": events,
        "TRANSFER_OUT": documents,
        "COUNT_IN": documents,
        "COUNT_OUT": documents,
        "CONSUMPTION": fulfillments,
        "DELIVERY": fulfillments,
        "RETURN": fulfillments,
        "SUPPLIER_RETURN": events,
    }
    totals = defaultdict(lambda: [0, 0])
    lot_totals = Counter()
    event_keys = set()
    movements = sorted(rows(m.StockMove), key=lambda row: (row.created_at, row.id))
    for move in movements:
        identity = (move.tenant_id, move.event_key)
        if identity in event_keys:
            flag("duplicate_inventory_event", move)
        event_keys.add(identity)
        wh, item, lot = (
            warehouses.get(move.warehouse_id),
            items.get(move.item_id),
            lots.get(move.lot_id),
        )
        if (
            not wh
            or not item
            or wh.tenant_id != move.tenant_id
            or item.tenant_id != move.tenant_id
            or wh.branch_id != move.branch_id
        ):
            flag("invalid_stock_scope", move)
        opened_branch = opened.get((move.tenant_id, move.branch_id))
        if (
            not opened_branch
            or opened_branch.currency != move.currency
            or (move.kind != "OPENING" and move.created_at < opened_branch.confirmed_at)
        ):
            flag("movement_without_opening", move)
        if (
            move.lot_id
            and (not lot or lot.tenant_id != move.tenant_id or lot.item_id != move.item_id)
            or item
            and item.lot_required
            and not move.lot_id
        ):
            flag("invalid_inventory_lot", move)
        origin = origins.get(move.kind, {}).get(move.origin_id)
        if not origin or origin.tenant_id != move.tenant_id:
            flag("movement_without_origin", move)
        key = (move.tenant_id, move.warehouse_id, move.item_id)
        bucket = totals[key]
        bucket[0] += move.quantity_milli
        bucket[1] += move.value_minor
        lot_totals[(*key, move.lot_id)] += move.quantity_milli
        if (
            bucket != [move.balance_milli, move.balance_minor]
            or bucket[1] < 0
            or (not bucket[0] and bucket[1])
        ):
            flag("stock_value_mismatch", move)
        if lot_totals[(*key, move.lot_id)] < 0 or bucket[0] < 0:
            flag("negative_stock", move)

    pending = []
    reviews = defaultdict(list)
    for event in events.values():
        if event.action == "confirm":
            reviews[event.document_id].append(event)
    for doc in documents.values():
        if doc.kind != "COUNT" or doc.status != "CONFIRMED":
            continue
        confirmations = reviews[doc.id]
        if len(confirmations) != 1 or any(
            event.actor_id in {doc.actor_id, doc.data.get("assignee_id")}
            or event.version != doc.version
            or event.tenant_id != doc.tenant_id
            or event.branch_id != doc.branch_id
            for event in confirmations
        ):
            flag("unauthorized_count_adjustment", doc)
    for row in documents.values():
        if row.kind != "TRANSFER":
            continue
        if row.kind == "TRANSFER" and row.status in {"IN_TRANSIT", "PARTIAL"}:
            pending.append({"kind": "transfer_in_transit", "id": row.id})
        if row.kind == "TRANSFER" and row.status == "RECEIVED" and row.data.get("transit"):
            flag("unbalanced_transfer", row)
        transfer_events = {
            event.id: event
            for event in events.values()
            if event.document_id == row.id and event.tenant_id == row.tenant_id
        }
        shipped = [
            move
            for move in movements
            if move.kind == "TRANSFER_OUT"
            and move.origin_id == row.id
            and move.tenant_id == row.tenant_id
        ]
        received = [
            move
            for move in movements
            if move.kind == "TRANSFER_IN"
            and move.origin_id in transfer_events
            and move.tenant_id == row.tenant_id
        ]
        transit = list(row.data.get("transit", []))
        for event in transfer_events.values():
            if event.action == "resolve" and event.data.get("disposition") == "MISSING":
                transit.extend(event.data["lines"])
        for field in ("quantity_milli", "value_minor"):
            if sum(getattr(move, field) for move in [*shipped, *received]) + sum(
                chunk[field] for chunk in transit
            ):
                flag("transfer_conservation_mismatch", row)
                break
    returns = Counter()
    delivery_moves = {row.id: row for row in movements if row.kind == "DELIVERY"}
    moves_by_origin = defaultdict(list)
    for move in movements:
        moves_by_origin[move.origin_id].append(move)
    for row in fulfillments.values():
        if row.kind in {"DELIVERY", "POS_SERVICE"}:
            line = db.get(pos.Line, row.source_id)
            sale = db.get(pos.Sale, line.sale_id) if line else None
            if not sale or (sale.tenant_id, sale.branch_id) != (row.tenant_id, row.branch_id):
                flag("inventory_sale_origin_mismatch", row)
        elif row.kind == "APPOINTMENT_SERVICE":
            step = db.get(appointment.AppointmentService, row.source_id)
            visit = db.get(appointment.Appointment, step.appointment_id) if step else None
            if (
                not visit
                or step.status != "COMPLETED"
                or (visit.tenant_id, visit.branch_id) != (row.tenant_id, row.branch_id)
            ):
                flag("inventory_service_origin_mismatch", row)
        if row.kind != "PHYSICAL_RETURN" and row.snapshot.get("actual_minor") is not None:
            if row.snapshot["actual_minor"] != -sum(
                move.value_minor for move in moves_by_origin[row.id]
            ):
                flag("inventory_fulfillment_cost_mismatch", row)
        if row.snapshot.get("status") == "PENDING":
            pending.append({"kind": "pending_consumption", "id": row.id})
        if row.kind == "PHYSICAL_RETURN":
            for move_id, quantity in row.snapshot.get("allocations", {}).items():
                delivery = delivery_moves.get(move_id)
                returns[move_id] += quantity
                if (
                    not delivery
                    or delivery.tenant_id != row.tenant_id
                    or returns[move_id] > -delivery.quantity_milli
                ):
                    flag("invalid_return_quantity", row)
    payments = Counter()
    payables = {row.id: row for row in rows(m.Payable)}
    for row in rows(m.SupplierPayment):
        payable = payables.get(row.payable_id)
        payments[row.payable_id] += row.amount_minor
        if not payable or payable.tenant_id != row.tenant_id or payable.branch_id != row.branch_id:
            flag("invalid_payable_scope", row)
    for row in payables.values():
        receipt = events.get(row.receipt_id)
        if (
            payments[row.id] + credit_minor(db, row) > row.total_minor
            or not receipt
            or receipt.tenant_id != row.tenant_id
        ):
            flag("invalid_payable_balance", row)
    reservations = Counter()
    for row in rows(m.Reservation):
        wh, item = warehouses.get(row.warehouse_id), items.get(row.item_id)
        if (
            not wh
            or not item
            or wh.tenant_id != row.tenant_id
            or wh.branch_id != row.branch_id
            or item.tenant_id != row.tenant_id
        ):
            flag("invalid_reservation_scope", row)
        if row.status == "ACTIVE" and row.expires_at > utcnow():
            key = (row.tenant_id, row.warehouse_id, row.item_id)
            reservations[key] += row.quantity_milli
            if reservations[key] > totals[key][0] or not row.sale_line_id:
                flag("reservation_exceeds_stock", row)
    return {
        "mode": "read_only",
        "movements_checked": len(movements),
        "openings_checked": len(opened),
        "stock_positions_checked": len(totals),
        "issues": issues,
        "pending": pending,
        "financial_issues": reconcile_finance(db, tenant_id)["issues"],
    }
