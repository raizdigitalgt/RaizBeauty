from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from conftest import API, HEADERS, login
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.websockets import WebSocketDisconnect
from test_appointments import START, independent, payload, send, setup
from test_operations import change, onboard, save
from test_tenants import get, patch, post

from app.database.connection import engine
from app.modules.appointments import messages
from app.modules.appointments.models import Appointment, BookingEvent, CustomerMessage


def parallel_fixture(client, capacity=2):
    assert login(client).status_code == 200
    branch, service, people = setup(client, 2, capacity)
    original = get(client, "/tenant/services/" + service).json()
    second = save(
        client,
        "services",
        {
            "name": "Servicio paralelo de pruebas",
            "code": "PAR41",
            "category_id": original["category_id"],
            "duration": 45,
            "offers": original["offers"],
        },
    )["id"]
    change(client, f"specialists/{people[1]}/services", [{"service_id": second}])
    body = payload(branch, service, people[0])
    body["services"].append(
        {"service_id": second, "specialist_id": people[1], "offset_minutes": 20}
    )
    return branch, service, second, people, body


@pytest.mark.parametrize("capacity", [1, 2])
def test_explicit_overlap_and_capacity_under_concurrency(client, capacity):
    branch, service, second, people, body = parallel_fixture(client, capacity)
    assert send(client, body).status_code == 409
    assert (
        patch(
            client,
            "/tenant/booking-settings",
            {
                "parallel_services": [{"branch_id": branch, "service_ids": [service, second]}],
            },
        ).status_code
        == 200
    )
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(
            pool.map(lambda _: independent(client, lambda other: send(other, body)), range(2))
        )
    assert sorted(item.status_code for item in results) == (
        [409, 409] if capacity == 1 else [201, 409]
    )
    if capacity == 1:
        with Session(engine()) as db:
            assert not list(db.scalars(select(Appointment)))
        return
    path = "/tenant/appointments/" + next(
        item.json()["id"] for item in results if item.status_code == 201
    )
    row = get(client, path).json()
    assert row["price_minor"] == 12950
    assert datetime.fromisoformat(row["end"]) - datetime.fromisoformat(row["start"]) == timedelta(
        minutes=65
    )
    step = row["services"][1]
    resized = post(
        client,
        path + "/reschedule",
        {"start": START.isoformat(), "version": 1, "step_id": step["id"], "duration_minutes": 35},
    )
    assert resized.status_code == 200, resized.text
    assert resized.json()["price_minor"] == row["price_minor"]
    assert (
        post(
            client,
            path + "/reschedule",
            {
                "start": START.isoformat(),
                "version": 1,
                "step_id": step["id"],
                "duration_minutes": 50,
            },
        ).status_code
        == 409
    )


def test_websocket_cursor_authorization_and_revocation(client):
    assert login(client).status_code == 200
    location, service, people = setup(client, 1)
    profile = get(client, "/auth/me").json()
    scope = f"{profile['tenant']['id']}:{profile['branch_id'] or ''}"
    url = "ws://localhost:3000" + API + "/tenant/calendar/live?scope=" + scope
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(url, headers={"origin": "https://invalid.example"}):
            pass
    with client.websocket_connect(url, headers={"origin": HEADERS["Origin"]}) as socket:
        cursor = socket.receive_json()["cursor"]
    assert send(client, payload(location, service, people[0])).status_code == 201
    with client.websocket_connect(
        url + "&after=" + str(cursor), headers={"origin": HEADERS["Origin"]}
    ) as socket:
        update = socket.receive_json()
        assert update["cursor"] > cursor and update["events"] == [
            {"sequence": update["cursor"], "kind": "appointment.created"}
        ]
        post(client, "/auth/logout", {})
        socket.send_text("check")
        with pytest.raises(WebSocketDisconnect) as closed:
            socket.receive_json()
        assert closed.value.code == 1008


def test_customer_mail_outbox_retry_and_no_plaintext(client, monkeypatch):
    onboard(client)
    location, service, people = setup(client, 1)
    assert (
        patch(
            client,
            "/tenant/booking-settings",
            {
                "appointment_templates": {
                    "appointment_confirmed": [
                        "Cita {{codigo}}",
                        "Hola {{cliente}} · {{servicios}}",
                    ],
                }
            },
        ).status_code
        == 200
    )
    body = payload(location, service, people[0])
    body["customer"]["email"] = "contacto-prueba@example.com"
    response = send(client, body)
    assert response.status_code == 201, response.text
    identifier = response.json()["id"]
    endpoint = "/tenant/appointments/" + identifier + "/communications"
    item = get(client, endpoint).json()[0]
    assert item["status"] == "PENDING" and "payload" not in item
    with Session(engine()) as db:
        row = db.get(CustomerMessage, item["id"])
        assert "contacto-prueba" not in row.payload and "Hola" not in row.payload
    attempts = []
    from fastapi import HTTPException

    def deliver(_config, email, subject, body, message_id):
        attempts.append((email, subject, body, message_id))
        if len(attempts) == 1:
            raise HTTPException(503)

    monkeypatch.setattr(messages, "get_settings_row", lambda db: SimpleNamespace(enabled=True))
    monkeypatch.setattr(messages, "send_configured", deliver)
    messages.deliver_customer_messages()
    with Session(engine().execution_options(write=True)) as db, db.begin():
        row = db.get(CustomerMessage, item["id"])
        assert row.status == "PENDING" and row.error_code == "SMTP_UNAVAILABLE"
        row.due_at = row.created_at
    messages.deliver_customer_messages()
    messages.deliver_customer_messages()
    assert len(attempts) == 2 and attempts[0] == attempts[1]
    delivered = get(client, endpoint).json()[0]
    assert delivered["status"] == "SENT" and delivered["attempts"] == 2
    target = endpoint + "/" + item["id"] + "/resend"
    assert post(client, target, {}).status_code == 202
    assert post(client, target, {}).status_code == 429


def test_series_summary_and_weighted_report(client):
    assert login(client).status_code == 200
    location, service, people = setup(client, 1)
    body = payload(location, service, people[0])
    series = {**body, "frequency": "CUSTOM", "weekdays": [0], "count": 3}
    assert (
        len(post(client, "/tenant/appointment-series/preview", series).json()["occurrences"]) == 3
    )
    reply = client.post(
        API + "/tenant/appointment-series",
        json=series,
        headers={"Idempotency-Key": "series-phase-41"},
    )
    assert reply.status_code == 201, reply.text
    saved = reply.json()
    data = client.get(API + "/tenant/appointment-series", params={"branch_id": location}).json()[
        "items"
    ][0]
    assert data["id"] == saved["series"] and data["frequency"] == "CUSTOM"
    path = "/tenant/appointment-series/" + data["id"] + "/reschedule/" + data["items"][1]["id"]
    result = post(
        client, path, {"version": 1, "start": (START + timedelta(days=7, hours=1)).isoformat()}
    )
    assert result.json() == {"changed": 2}, result.text
    query = {
        "branch_id": location,
        "start": START.isoformat(),
        "end": (START + timedelta(days=17)).isoformat(),
    }
    result = client.get(API + "/tenant/reports/consolidated-appointments", params=query)
    assert result.status_code == 200, result.text
    report = result.json()
    assert (
        report["total"] == 3
        and report["occupancy_percent"] == report["branches"][0]["occupancy_percent"]
    )
    for kind in ["csv", "xlsx", "pdf"]:
        assert (
            client.get(
                API + "/tenant/reports/consolidated-appointments", params={**query, "format": kind}
            ).status_code
            == 200
        )


def test_reminders_require_consent_and_cancel_pending_for_previous_time(client, monkeypatch):
    from app.modules.appointments import automation
    from app.modules.automation.models import ScheduledJob
    from app.modules.automation.worker import dedup
    from app.modules.operations.models import Customer

    onboard(client)
    location, service, people = setup(client, 1)
    body = payload(location, service, people[0])
    body["customer"]["email"] = "reminder-test@example.com"
    created = send(client, body)
    assert created.status_code == 201
    identifier = created.json()["id"]
    tick = START - timedelta(hours=2)
    with Session(engine().execution_options(write=True)) as db, db.begin():
        job = ScheduledJob(key="test-appointment-notices", due_at=tick, enabled=True)
        db.add(job)
        db.flush()
        automation.booking_tick(db, job, tick, dedup)
        assert not db.scalar(
            select(CustomerMessage).filter_by(
                appointment_id=identifier, kind="appointment_reminder"
            )
        )
        customer = db.get(Customer, db.get(Appointment, identifier).customer_id)
        customer_id = customer.id
    assert (
        post(
            client,
            "/tenant/customers/" + customer_id + "/consents",
            {
                "type": "REMINDERS",
                "text_version": "Política de pruebas",
                "granted": True,
            },
        ).status_code
        == 201
    )
    with Session(engine().execution_options(write=True)) as db, db.begin():
        # Use an earlier threshold that the worker has not processed for this occurrence.
        job = db.scalar(select(ScheduledJob).filter_by(key="test-appointment-notices"))
        early = START - timedelta(hours=24)
        automation.booking_tick(db, job, early, dedup)
        automation.booking_tick(db, job, early, dedup)
        assert (
            len(
                list(
                    db.scalars(
                        select(CustomerMessage).filter_by(
                            appointment_id=identifier, kind="appointment_reminder"
                        )
                    )
                )
            )
            == 1
        )
    moved = post(
        client,
        "/tenant/appointments/" + identifier + "/reschedule",
        {"version": 1, "start": (START + timedelta(hours=1)).isoformat()},
    )
    assert moved.status_code == 200, moved.text
    with Session(engine()) as db:
        notification = db.scalar(
            select(CustomerMessage).filter_by(
                appointment_id=identifier, kind="appointment_reminder"
            )
        )
        assert notification.status == "SKIPPED" and notification.payload == ""


def test_report_consolidates_authorized_branches_with_available_time(client):
    assert login(client).status_code == 200
    location, service, people = setup(client, 1)
    branches = [item["id"] for item in get(client, "/tenant/branches").json()["items"]]
    other = next(item for item in branches if item != location)
    shift = {
        "weekday": 0,
        "start": "09:00",
        "end": "13:00",
        "breaks": [{"start": "10:00", "end": "11:00"}],
    }
    change(client, f"branches/{other}/business-hours", {"shifts": [shift]})
    save(
        client,
        "specialists",
        {
            "name": "Especialista reporte alterno",
            "code": "P41-ALT",
            "branches": [other],
            "shifts": [{**shift, "branch_id": other}],
        },
    )
    assert send(client, payload(location, service, people[0])).status_code == 201
    path = API + "/tenant/reports/consolidated-appointments"
    params = {
        "start": START.isoformat(),
        "end": (START + timedelta(hours=9)).isoformat(),
        "branch_id": [location, other],
    }
    report = client.get(path, params=params).json()
    assert report["total"] == 1 and len(report["branches"]) == 2
    detail = report["branches"]
    assert report["occupancy_percent"] == round(
        sum(row["reserved_minutes"] for row in detail)
        * 100
        / sum(row["available_minutes"] for row in detail),
        2,
    )
    assert sum(row["available_minutes"] > 0 for row in detail) == 2
    assert login(client, "propietario.glamour-nails").status_code == 200
    assert client.get(path, params=params).status_code in {403, 404}


def test_resize_race_and_completion_handoff(client):
    assert login(client).status_code == 200
    location, service, people = setup(client, 1, 1)
    original = send(client, payload(location, service, people[0])).json()
    path = "/tenant/appointments/" + original["id"]
    extension = {"start": START.isoformat(), "version": 1, "duration_minutes": 90}
    preview = post(client, path + "/reschedule?preview=true", extension)
    assert preview.status_code == 200 and preview.json()["version"] == 2
    assert get(client, path).json()["version"] == 1
    with ThreadPoolExecutor(max_workers=2) as pool:
        resize = pool.submit(
            independent, client, lambda other: post(other, path + "/reschedule", extension)
        )
        create = pool.submit(
            independent,
            client,
            lambda other: send(
                other, payload(location, service, people[0], START + timedelta(hours=1, minutes=15))
            ),
        )
    assert (resize.result().status_code, create.result().status_code) in {(200, 409), (409, 201)}
    row = get(client, path).json()
    version = row["version"]
    body = {"version": version, "amount_minor": 1100, "method": "CASH"}
    url = API + path + "/deposits"
    first = client.post(url, json=body, headers={"Idempotency-Key": "deposit-41-attempt"})
    replay = client.post(url, json=body, headers={"Idempotency-Key": "deposit-41-attempt"})
    assert first.status_code == replay.status_code == 201 and first.json() == replay.json()
    assert (
        post(
            client, "/tenant/deposits/" + first.json()["id"] + "/confirm", {"version": version + 1}
        ).status_code
        == 200
    )
    assert post(client, path + "/check-in", {"version": version + 2}).status_code == 200
    step = path + "/steps/" + row["services"][0]["id"]
    assert post(client, step, {"version": version + 3, "status": "IN_PROGRESS"}).status_code == 200
    assert post(client, step, {"version": version + 4, "status": "COMPLETED"}).status_code == 200
    assert post(client, path + "/complete", {"version": version + 5}).status_code == 200
    assert post(client, path + "/complete", {"version": version + 6}).status_code == 409
    with Session(engine()) as db:
        event = db.scalars(
            select(BookingEvent).filter_by(appointment_id=row["id"], kind="complete")
        ).one()
        assert event.details["deposits"] == [{"id": first.json()["id"], "amount_minor": 1100}]
        assert event.details["items"][0]["price_minor"] == 12950


def test_public_package_is_explicit_and_restore_preserves_signals_and_outbox(
    client, monkeypatch, tmp_path
):
    from sqlalchemy import create_engine

    from app.core.config import settings
    from app.modules.appointments.models import AgendaSignal
    from app.modules.backups.models import BackupRecord
    from app.modules.backups.service import restore_isolated

    monkeypatch.setenv("BACKUP_DIR", str(tmp_path / "archives"))
    settings.cache_clear()
    onboard(client)
    branch, service, people = setup(client, 1, public=True)
    group = save(
        client,
        "service-packages",
        {
            "name": "Paquete público explícito",
            "price_minor": 9000,
            "branches": [branch],
            "items": [{"service_id": service}],
        },
    )
    slug = get(client, "/tenant/profile").json()["slug"]
    assert (
        patch(
            client,
            "/tenant/booking-settings",
            {
                "public": True,
                "multiple_services": True,
            },
        ).status_code
        == 200
    )
    options = "/public/businesses/" + slug + "/booking-options"
    assert not get(client, options).json()["packages"]
    assert (
        patch(client, "/tenant/service-packages/" + group["id"], {"public": True}).status_code
        == 200
    )
    assert get(client, options).json()["packages"][0]["id"] == group["id"]
    body = payload(branch, service, people[0])
    body["package_id"] = group["id"]
    body["customer"]["email"] = "archivo-prueba@example.com"
    booking = send(client, body)
    assert booking.status_code == 201
    assert login(client, "plataforma").status_code == 200
    backup = post(client, "/platform/backups")
    assert backup.status_code == 201, backup.text
    with Session(engine()) as db:
        assert (
            restore_isolated(db.get(BackupRecord, backup.json()["id"]), tmp_path / "restore")[
                "revision"
            ]
            == "0017_inventory_close"
        )
    copy = create_engine("sqlite:///" + (tmp_path / "restore" / "restored.sqlite3").as_posix())
    try:
        with Session(copy) as db:
            record = db.get(Appointment, booking.json()["id"])
            assert record.package_id == group["id"]
            message = db.scalar(select(CustomerMessage).filter_by(appointment_id=record.id))
            assert message.status == "PENDING" and "archivo-prueba" not in message.payload
            assert db.scalar(
                select(AgendaSignal).filter_by(
                    tenant_id=record.tenant_id, kind="appointment.created"
                )
            )
    finally:
        copy.dispose()


def test_demonstration_parallel_series_are_idempotent(client):
    from app.modules.appointments.demo import seed_demo_appointments
    from app.modules.appointments.models import AppointmentService
    from app.modules.operations.demo import seed_demo_operations

    with Session(engine().execution_options(write=True)) as db, db.begin():
        seed_demo_operations(db)
        seed_demo_appointments(db)
        db.flush()
        initial = list(db.scalars(select(Appointment.id).order_by(Appointment.id)))
        assert initial
        series = list(db.scalars(select(Appointment).where(Appointment.series_key.is_not(None))))
        assert series
        assert any(
            len(set(db.scalars(select(AppointmentService.start).filter_by(appointment_id=item.id))))
            == 1
            for item in series
        )
        seed_demo_appointments(db)
        assert initial == list(db.scalars(select(Appointment.id).order_by(Appointment.id)))
        assert not list(db.scalars(select(CustomerMessage)))
