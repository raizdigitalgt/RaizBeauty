from base64 import b64encode
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from secrets import token_urlsafe
from uuid import uuid4

import pytest
from conftest import API, HEADERS, login
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_operations import branch, change, onboard, sample_service, save
from test_tenants import get, patch, post

from app.database.connection import engine
from app.modules.appointments.models import Allocation, Appointment, Hold, ManagementToken
from app.modules.automation.worker import process_jobs
from app.modules.notifications.models import Notification

START = datetime(2030, 7, 1, 15, tzinfo=UTC)


def setup(client, count=2, capacity=None, public=False):
    location = branch(client)
    requirements = []
    if capacity:
        station = save(
            client,
            "resources",
            {
                "code": "P4-EST",
                "name": "Estación de agenda",
                "branch_id": location,
                "resource_type": "Estación",
                "capacity": capacity,
            },
        )
        requirements = [{"resource_id": station["id"]}]
    service = sample_service(
        client,
        public=public,
        offers=[
            {
                "branch_id": location,
                "requirements": requirements,
            }
        ],
    )
    shift = {"weekday": START.weekday(), "start": "09:00", "end": "18:00"}
    change(client, f"branches/{location}/business-hours", {"shifts": [shift]})
    people = [
        save(
            client,
            "specialists",
            {
                "code": f"P4-{index}",
                "name": f"Profesional agenda {index}",
                "branches": [location],
                "shifts": [{**shift, "branch_id": location}],
                "assignments": [{"service_id": service["id"]}],
                "public": public,
                "accepts_public": public,
            },
        )["id"]
        for index in range(count)
    ]
    return location, service["id"], people


def payload(location, service, person=None, start=START):
    return {
        "branch_id": location,
        "start": start.isoformat(),
        "services": [{"service_id": service, "specialist_id": person}],
        "customer": {"name": "Cliente Agenda", "phone": "55551234"},
    }


def send(client, body, key=None):
    return client.post(
        API + "/tenant/appointments", json=body, headers={"Idempotency-Key": key or str(uuid4())}
    )


def independent(client, call):
    with TestClient(
        client.app, base_url="http://localhost:3000", headers=HEADERS, cookies=dict(client.cookies)
    ) as other:
        return call(other)


@pytest.mark.parametrize("capacity,requests,expected", [(None, 2, 1), (1, 2, 1), (3, 4, 3)])
def test_simultaneous_same_specialist_or_station_capacity(client, capacity, requests, expected):
    assert login(client).status_code == 200
    location, service, people = setup(client, requests if capacity else 1, capacity)
    with ThreadPoolExecutor(max_workers=requests) as pool:
        results = list(
            pool.map(
                lambda index: independent(
                    client,
                    lambda other: send(
                        other, payload(location, service, people[index if capacity else 0])
                    ),
                ),
                range(requests),
            )
        )
    assert sorted(response.status_code for response in results) == [201] * expected + [409] * (
        requests - expected
    ), [response.text for response in results]
    with Session(engine()) as db:
        occupied = list(db.scalars(select(Allocation).where(Allocation.released.is_(False))))
        assert sum(bool(item.specialist_id) for item in occupied) == expected
        assert sum(bool(item.resource_id) for item in occupied) == (expected if capacity else 0)


def test_idempotency_version_schedule_conflict_and_status_history(client):
    assert login(client).status_code == 200
    location, service, people = setup(client)
    body = payload(location, service, people[0])
    responses = []
    key = str(uuid4())
    for _ in range(2):
        responses.append(send(client, body, key))
    assert [result.status_code for result in responses] == [201, 201], responses[0].text
    row = responses[0].json()
    assert row == responses[1].json()
    assert send(client, {**body, "notes": "Otro contenido"}, key).status_code == 409
    path = "/tenant/appointments/" + row["id"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(
            pool.map(
                lambda offset: independent(
                    client,
                    lambda other: post(
                        other,
                        path + "/reschedule",
                        {
                            "start": (START + timedelta(hours=offset)).isoformat(),
                            "version": 1,
                        },
                    ),
                ),
                [1, 2],
            )
        )
    assert sorted(response.status_code for response in responses) == [200, 409]
    assert client.put(API + f"/tenant/employees/{people[0]}/schedules", json=[]).status_code == 409
    details = patch(client, path, {"version": 2, "notes": "Nota operativa"}).json()
    assert details["notes"] == "Nota operativa"
    assert post(client, path + "/complete", {"version": 3}).status_code == 409
    assert post(client, path + "/check-in", {"version": 3}).status_code == 200
    service_path = path + "/steps/" + details["services"][0]["id"]
    assert post(client, service_path, {"version": 4, "status": "IN_PROGRESS"}).status_code == 200
    assert post(client, service_path, {"version": 5, "status": "COMPLETED"}).status_code == 200
    assert post(client, path + "/complete", {"version": 6}).json()["status"] == "COMPLETED"
    assert post(client, path + "/cancel", {"version": 7, "reason": "Inválido"}).status_code == 409
    assert [event["kind"] for event in get(client, path + "/history").json()] == [
        "created",
        "rescheduled",
        "updated",
        "check_in",
        "service_state",
        "service_state",
        "complete",
    ]
    assert login(client, "propietario.glamour-nails").status_code == 200
    assert get(client, path).status_code == 404


def test_schedule_edit_and_creation_are_serialized(client):
    assert login(client).status_code == 200
    location, service, people = setup(client, 1)
    with ThreadPoolExecutor(max_workers=2) as pool:
        booking = pool.submit(
            independent, client, lambda other: send(other, payload(location, service, people[0]))
        )
        edit = pool.submit(
            independent,
            client,
            lambda other: other.put(
                API + f"/tenant/employees/{people[0]}/schedules",
                json=[],
            ),
        )
    codes = (booking.result().status_code, edit.result().status_code)
    assert codes in {(201, 409), (409, 200)}


def test_public_hold_competes_and_management_is_private(client):
    onboard(client)
    location, service, people = setup(client, 1, public=True)
    assert (
        patch(
            client,
            "/tenant/booking-settings",
            {
                "public": True,
                "minimum_hours": 0,
                "maximum_days": 15,
                "manual_confirmation": False,
            },
        ).status_code
        == 200
    )
    profile = get(client, "/tenant/profile").json()
    slug = profile["slug"]
    now = datetime.now(UTC)
    days = (START.weekday() - now.weekday()) % 7 or 7
    start = (now + timedelta(days=days)).replace(hour=15, minute=0, second=0, microsecond=0)
    internal = payload(location, service, people[0], start)
    selection = {key: value for key, value in internal.items() if key != "customer"}
    path = "/public/businesses/" + slug
    public_headers = {"Idempotency-Key": str(uuid4()), "X-Booking-Session": token_urlsafe(32)}
    with ThreadPoolExecutor(max_workers=2) as pool:
        booking = pool.submit(independent, client, lambda other: send(other, internal))
        hold = pool.submit(
            independent,
            client,
            lambda other: other.post(API + path + "/holds", json=selection, headers=public_headers),
        )
    assert sorted([booking.result().status_code, hold.result().status_code]) == [201, 409], (
        hold.result().text
    )
    if hold.result().status_code == 409:
        assert (
            post(
                client,
                "/tenant/appointments/" + booking.result().json()["id"] + "/cancel",
                {"version": 1, "reason": "Prueba"},
            ).status_code
            == 200
        )
        hold_response = client.post(API + path + "/holds", json=selection, headers=public_headers)
    else:
        hold_response = hold.result()
    assert hold_response.status_code == 201, hold_response.text
    hold_id = hold_response.json()["id"]
    request = {
        "hold_id": hold_id,
        "customer": internal["customer"],
        "notes": "Dato privado",
        "accepted_policy": True,
    }
    result = client.post(API + path + "/appointments", json=request, headers=public_headers)
    assert result.status_code == 201, result.text
    appointment = result.json()["appointment"]
    token = result.json()["management_token"]
    assert "customer_name" not in appointment and "notes" not in appointment
    assert "resources" not in appointment["services"][0]
    retry = client.post(API + path + "/appointments", json=request, headers=public_headers)
    assert retry.json() == result.json()
    with Session(engine()) as db:
        assert db.get(Appointment, appointment["id"]).origin == "PUBLIC"
        assert db.scalar(select(ManagementToken.token_hash)) != token
    assert get(client, "/public/appointments/manage").status_code == 422
    assert (
        client.get(
            API + "/public/appointments/manage", headers={"X-Booking-Token": token}
        ).status_code
        == 200
    )
    cancelled = client.post(
        API + "/public/appointments/cancel",
        json={"version": 1, "reason": "Prueba"},
        headers={"X-Booking-Token": token},
    )
    assert cancelled.json()["status"] == "CANCELLED"

    new_hold = client.post(
        API + path + "/holds",
        json=selection,
        headers={**public_headers, "Idempotency-Key": str(uuid4())},
    )
    assert new_hold.status_code == 201, new_hold.text
    expired_id = new_hold.json()["id"]
    with Session(engine().execution_options(write=True)) as db, db.begin():
        db.get(Hold, expired_id).expires_at = datetime.now(UTC) - timedelta(seconds=1)
    expired = client.post(
        API + path + "/appointments",
        json={**request, "hold_id": expired_id},
        headers={**public_headers, "Idempotency-Key": str(uuid4())},
    )
    assert expired.status_code == 409
    assert process_jobs(force=True)
    with Session(engine()) as db:
        assert db.get(Hold, expired_id).status == "EXPIRED"
    assert send(client, internal).status_code == 201


def test_waitlist_deposit_recurring_and_reports(client):
    assert login(client).status_code == 200
    location, service, people = setup(client, 2, 1)
    customer = save(
        client, "customers", {"name": "Contacto agenda", "code": "P4-C", "branch_id": location}
    )
    selection = {
        "branch_id": location,
        "customer_id": customer["id"],
        "start": START.isoformat(),
        "services": [{"service_id": service, "specialist_id": people[0]}],
    }
    assert (
        patch(
            client,
            "/tenant/booking-settings",
            {
                "deposit_required": True,
                "deposit_mode": "PERCENT",
                "deposit_amount": 2500,
            },
        ).status_code
        == 200
    )
    response = post(
        client, "/tenant/waitlist", {**selection, "end": (START + timedelta(hours=8)).isoformat()}
    )
    assert response.status_code == 422  # The waiting list limits the range to one year.
    now = datetime.now(UTC)
    days = (START.weekday() - now.weekday()) % 7 or 7
    upcoming = (now + timedelta(days=days)).replace(hour=15, minute=0, second=0, microsecond=0)
    response = post(
        client,
        "/tenant/waitlist",
        {
            **selection,
            "start": upcoming.isoformat(),
            "end": (upcoming + timedelta(hours=8)).isoformat(),
        },
    )
    assert response.status_code == 201, response.text
    waiting = "/tenant/waitlist/" + response.json()["id"]
    assert (
        post(client, waiting + "/offer", {"start": upcoming.isoformat()}).json()["status"]
        == "OFFERED"
    )
    assert send(client, payload(location, service, people[1], upcoming)).status_code == 409
    converted = post(client, waiting + "/convert", {}).json()
    assert converted["status"] == "CONVERTED"
    assert converted == post(client, waiting + "/convert", {}).json()
    detail = "/tenant/appointments/" + converted["appointment_id"]
    row = get(client, detail).json()
    assert row["deposit_required"] == 3238 and row["status"] == "PENDING_DEPOSIT"
    assert post(client, detail + "/confirm", {"version": 1}).status_code == 409
    evidence = b"%PDF-1.7\n%%EOF"
    recorded = post(
        client,
        detail + "/deposits",
        {
            "version": 1,
            "amount_minor": 3238,
            "method": "TRANSFER",
            "attachment": {"name": "comprobante.pdf", "content": b64encode(evidence).decode()},
        },
    )
    assert recorded.status_code == 201, recorded.text
    deposit = "/tenant/deposits/" + recorded.json()["id"]
    assert get(client, deposit + "/attachment").content == evidence
    assert post(client, deposit + "/confirm", {"version": 2}).status_code == 200
    assert post(client, detail + "/confirm", {"version": 3}).json()["status"] == "CONFIRMED"
    report = "/tenant/reports/appointments"
    params = {
        "branch_id": location,
        "start": upcoming.isoformat(),
        "end": (upcoming + timedelta(days=1)).isoformat(),
    }
    report_result = client.get(API + report, params=params)
    assert report_result.status_code == 200, report_result.text
    assert report_result.json()["deposits_minor"] == 3238
    export = client.get(API + report, params={**params, "format": "csv"})
    assert export.status_code == 200 and row["code"].encode() in export.content
    assert (
        post(client, detail + "/cancel", {"version": 4, "reason": "Cambio de fecha"}).status_code
        == 200
    )
    assert get(client, detail + "/deposits").json()[0]["status"] == "REFUND_REQUIRED"
    recurrence = {**selection, "frequency": "WEEKLY", "count": 3}
    preview = post(client, "/tenant/appointment-series/preview", recurrence)
    assert [item["available"] for item in preview.json()["occurrences"]] == [True, True, True]
    result = client.post(
        API + "/tenant/appointment-series",
        json=recurrence,
        headers={"Idempotency-Key": str(uuid4())},
    )
    assert result.status_code == 201, result.text
    assert len(result.json()["appointments"]) == 3
    cancelled = client.post(
        API + "/tenant/appointment-series/" + result.json()["series"] + "/cancel",
        params={"reason": "Cierre de serie"},
    )
    assert cancelled.json()["cancelled"] == 3


def test_midnight_capacity_and_worker_reminders(client):
    assert login(client).status_code == 200
    location, service, people = setup(client, 1, 1)
    # Monday at 23:30 and Tuesday morning in Guatemala.
    start = START + timedelta(hours=14, minutes=30)
    shifts = [
        {"weekday": 0, "start": "22:00", "end": "00:00"},
        {"weekday": 1, "start": "00:00", "end": "03:00"},
    ]
    change(client, f"branches/{location}/business-hours", {"shifts": shifts})
    change(
        client,
        f"employees/{people[0]}/schedules",
        [{**item, "branch_id": location} for item in shifts],
    )
    booked = send(client, payload(location, service, people[0], start))
    assert booked.status_code == 201, booked.text
    assert (
        get(client, "/tenant/appointments/" + booked.json()["id"])
        .json()["end"]
        .startswith("2030-07-02T06:30")
    )
    assert (
        send(
            client, payload(location, service, people[0], start + timedelta(minutes=30))
        ).status_code
        == 409
    )
    assert (
        send(client, payload(location, service, people[0], start + timedelta(hours=1))).status_code
        == 201
    )
    assert patch(client, "/tenant/booking-settings", {"reminder_minutes": [120]}).status_code == 200
    with Session(engine().execution_options(write=True)) as db, db.begin():
        db.get(Appointment, booked.json()["id"]).start = datetime.now(UTC) + timedelta(minutes=30)
    assert process_jobs(force=True) and process_jobs(force=True)
    with Session(engine()) as db:
        notices = list(db.scalars(select(Notification).filter_by(kind="BOOKING")))
        assert notices and len({item.user_id for item in notices}) == len(notices)


def test_package_quotes_versions_resize_and_restored_history(client, monkeypatch, tmp_path):
    from sqlalchemy import create_engine

    from app.core.config import settings
    from app.modules.appointments.models import AppointmentService, BookingEvent, Deposit
    from app.modules.backups.models import BackupRecord
    from app.modules.backups.service import restore_isolated

    monkeypatch.setenv("BACKUP_DIR", str(tmp_path / "archives"))
    settings.cache_clear()
    assert login(client).status_code == 200
    location, service, people = setup(client, 1, 1)
    detail = get(client, "/tenant/services/" + service).json()
    variant = {"code": "EXTRA", "name": "Extendido", "duration": 60, "price_minor": 15000}
    assert post(client, "/tenant/services/" + service + "/variants", variant).status_code == 201
    addon = save(
        client,
        "service-addons",
        {
            "name": "Complemento agenda",
            "max_quantity": 2,
            "price_minor": 150,
            "duration": 10,
        },
    )
    change(client, "services/" + service + "/addons", [addon["id"]])
    second = save(
        client,
        "services",
        {
            "name": "Corte agenda",
            "code": "P4-S2",
            "category_id": detail["category_id"],
            "duration": 30,
        },
    )
    change(
        client,
        "specialists/" + people[0] + "/services",
        [{"service_id": service}, {"service_id": second["id"]}],
    )
    group = save(
        client,
        "service-packages",
        {
            "name": "Paquete de agenda",
            "price_minor": 19000,
            "items": [
                {"service_id": service, "variant_codes": ["EXTRA"]},
                {"service_id": second["id"]},
            ],
        },
    )
    selection = {
        "branch_id": location,
        "start": START.isoformat(),
        "package_id": group["id"],
        "services": [
            {
                "service_id": service,
                "variant_code": "EXTRA",
                "addons": [{"id": addon["id"], "quantity": 2}],
            }
        ],
    }
    answer = post(
        client,
        "/tenant/availability/packages",
        {**selection, "end": (START + timedelta(hours=3)).isoformat()},
    )
    assert answer.status_code == 200, answer.text
    estimate = answer.json()["items"][0]
    assert estimate["price_minor"] == 19300
    assert estimate["steps"][0]["end"] == estimate["steps"][1]["start"]
    made = send(client, {**selection, "customer": {"name": "Reserva de paquete"}})
    assert made.status_code == 201, made.text
    path = "/tenant/appointments/" + made.json()["id"]
    assert (
        post(
            client,
            path + "/reschedule",
            {"version": 1, "start": START.isoformat(), "duration_minutes": 30},
        ).status_code
        == 422
    )
    assert (
        post(
            client, path + "/deposits", {"version": 1, "amount_minor": 1000, "method": "CASH"}
        ).status_code
        == 201
    )
    assert patch(client, "/tenant/services/" + service, {"duration": 120}).status_code == 200
    moved = post(
        client,
        path + "/reschedule",
        {"version": 2, "start": (START + timedelta(hours=3)).isoformat()},
    )
    assert moved.status_code == 200 and moved.json()["price_minor"] == 19300
    assert moved.json()["services"][0]["duration"] == 80
    simple = send(client, payload(location, second["id"], people[0], START))
    assert simple.status_code == 201, simple.text
    resized = post(
        client,
        "/tenant/appointments/" + simple.json()["id"] + "/reschedule",
        {"version": 1, "start": START.isoformat(), "duration_minutes": 45},
    )
    assert resized.status_code == 200 and resized.json()["services"][0]["duration"] == 45
    assert login(client, "plataforma").status_code == 200
    backup = post(client, "/platform/backups")
    assert backup.status_code == 201
    with Session(engine()) as db:
        manifest = restore_isolated(
            db.get(BackupRecord, backup.json()["id"]), tmp_path / "restored"
        )
    assert manifest["revision"] == "0017_inventory_close"
    copy = create_engine("sqlite:///" + (tmp_path / "restored" / "restored.sqlite3").as_posix())
    try:
        with Session(copy) as db:
            row = db.get(Appointment, made.json()["id"])
            assert row.price_minor == 19300 and row.version == 3
            assert (
                len(list(db.scalars(select(AppointmentService).filter_by(appointment_id=row.id))))
                == 2
            )
            assert (
                len(
                    list(
                        db.scalars(
                            select(Allocation).filter_by(appointment_id=row.id, released=False)
                        )
                    )
                )
                == 3
            )
            assert db.scalar(select(Deposit).filter_by(appointment_id=row.id)).amount_minor == 1000
            assert db.scalar(
                select(BookingEvent).filter_by(appointment_id=row.id, kind="rescheduled")
            )
    finally:
        copy.dispose()


def test_staff_permissions_branch_filters_and_report_details(client):
    from app.modules.tenants.models import TenantMembership
    from app.modules.users.models import User

    assert login(client).status_code == 200
    location, service, people = setup(client, 2, 2)
    own = send(client, payload(location, service, people[0])).json()
    other = send(client, payload(location, service, people[1])).json()
    assert own.get("id") and other.get("id")
    with Session(engine()) as db:
        membership = db.scalar(
            select(TenantMembership.id)
            .join(User, TenantMembership.user_id == User.id)
            .where(User.username == "especialista.bella-studio")
        )
    assert membership
    assert (
        patch(client, "/tenant/specialists/" + people[0], {"membership_id": membership}).status_code
        == 200
    )
    period = {
        "start": START.isoformat(),
        "end": (START + timedelta(days=1)).isoformat(),
        "branch_id": location,
    }
    result = client.get(API + "/tenant/calendar", params={**period, "counts": True})
    assert result.status_code == 200 and result.json()["counts"] == {"2030-07-01": 2}
    for name in ("occupancy", "resources"):
        result = client.get(API + "/tenant/reports/" + name, params=period)
        assert result.status_code == 200 and result.json()["items"][0]["occupancy_percent"] > 0
    roster = client.get(
        API + "/tenant/calendar/specialists", params={"day": "2030-07-01", "branch_id": location}
    )
    assert any(item["id"] == people[0] and item["windows"] for item in roster.json()["items"])
    assert login(client, "especialista.bella-studio").status_code == 200
    result = client.get(API + "/tenant/calendar/my-agenda", params=period)
    assert result.status_code == 200
    rows = result.json()["items"]
    assert [row["id"] for row in rows] == [own["id"]] and "price_minor" not in rows[0]
    assert get(client, "/tenant/appointments/" + other["id"]).status_code == 404
    assert get(client, "/tenant/appointments/" + own["id"] + "/deposits").status_code == 403
    assert send(client, payload(location, service, people[0])).status_code == 403
