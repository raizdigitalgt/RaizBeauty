from concurrent.futures import ThreadPoolExecutor
from datetime import date
from uuid import uuid4

import pytest
from conftest import HEADERS, login
from fastapi import HTTPException
from fastapi.testclient import TestClient
from test_operations import branch, change, sample_service, save
from test_tenants import get, patch, post

from app.modules.operations.service import local_interval


def apply(client, payload):
    return post(client, "/tenant/schedule-changes/apply", payload)


def preview(client, payload):
    return post(client, "/tenant/schedule-changes/preview", payload)


def test_schedule_preview_and_concurrent_recheck(client):
    assert login(client).status_code == 200
    loc = branch(client)
    first = save(
        client, "specialists", {"name": "Primera especialista", "code": "Q1", "branches": [loc]}
    )
    second = save(
        client, "employees", {"name": "Segunda empleada", "code": "Q2", "branches": [loc]}
    )
    turn = {
        "weekday": 0,
        "start": "09:00",
        "end": "16:00",
        "breaks": [{"start": "12:00", "end": "13:00"}],
    }
    template = save(client, "schedule-templates", {"name": "Turno con pausa", "shifts": [turn]})
    payload = {
        "employee_ids": [first["id"], second["id"]],
        "branch_id": loc,
        "start": "2035-07-02",
        "end": "2035-07-08",
        "source": "TEMPLATE",
        "template_id": template["id"],
    }
    proof = preview(client, payload).json()
    assert len(proof["employees"]) == 2 and not proof["conflicts"]
    confirmation = {**payload, "confirmation": proof["confirmation"]}

    def submit(_):
        with TestClient(
            client.app,
            base_url="http://localhost:3000",
            headers=HEADERS,
            cookies=dict(client.cookies),
        ) as browser:
            return apply(browser, confirmation).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(submit, range(2))) == [200, 409]
    for worker in [first, second]:
        result = get(client, f"/tenant/employees/{worker['id']}/schedules").json()
        assert len(result) == 1 and len(result[0]["breaks"]) == 1
    copy = {
        "employee_ids": [second["id"]],
        "branch_id": loc,
        "start": "2035-07-09",
        "end": "2035-07-15",
        "source": "EMPLOYEE",
        "source_employee_id": first["id"],
        "source_branch_id": loc,
        "source_week": "2035-07-02",
        "source_weekday": 0,
        "weekdays": [2, 4],
    }
    result = preview(client, copy).json()
    assert {row["weekday"] for row in result["employees"][0]["added"]} == {2, 4}
    assert apply(client, {**copy, "confirmation": result["confirmation"]}).status_code == 200
    duplicate = post(
        client,
        f"/tenant/schedule-templates/{template['id']}/duplicate",
        {"name": "Copia con pausa"},
    )
    assert duplicate.status_code == 201 and duplicate.json()["shifts"] == template["shifts"]


def test_replacement_preserves_historical_and_unrelated_turns(client):
    assert login(client).status_code == 200
    loc = branch(client)
    worker = save(
        client, "employees", {"name": "Empleado histórico", "code": "HIST", "branches": [loc]}
    )
    path = f"employees/{worker['id']}/schedules"
    existing = {
        "weekday": 0,
        "branch_id": loc,
        "start": "09:00",
        "end": "11:00",
        "valid_from": "2020-01-01",
    }
    afternoon = {**existing, "start": "13:00", "end": "15:00"}
    change(client, path, [existing, afternoon])
    payload = {
        "employee_ids": [worker["id"]],
        "branch_id": loc,
        "start": "2035-07-02",
        "end": "2035-07-02",
        "source": "MANUAL",
        "shifts": [],
        "replace": True,
        "source_weekday": 0,
        "replace_start": "09:00",
    }
    response = preview(client, payload).json()
    assert len(response["employees"][0]["removed"]) == 1
    assert apply(client, {**payload, "confirmation": response["confirmation"]}).status_code == 200
    rows = get(client, "/tenant/" + path).json()
    assert len(rows) == 3
    assert {row["valid_until"] for row in rows} == {"2035-07-01", None}
    assert any(row["valid_from"] == "2035-07-03" for row in rows)
    assert (
        preview(client, {**payload, "start": "2020-01-01", "end": "2020-01-02"}).status_code == 422
    )


def test_catalog_reference_archive_filters_and_customer_selector(client):
    assert login(client).status_code == 200
    path = "operational-catalogs/customer-origins"
    origin = save(client, path, {"name": "Recomendación", "code": "REF"})
    assert (
        post(client, "/tenant/" + path, {"name": "recomendación", "code": "OTRO"}).status_code
        == 409
    )
    tag = save(client, "operational-catalogs/customer-tags", {"name": "Frecuente", "code": "FREQ"})
    row = save(
        client,
        "customers",
        {
            "name": "Ada Pruebas",
            "code": "ADA",
            "phone": "5555-1122",
            "email": "ada@example.com",
            "origin_id": origin["id"],
            "tag_ids": [tag["id"]],
        },
    )
    assert row["origin"] == "Recomendación" and row["tags"] == ["Frecuente"]
    assert (
        get(client, f"/tenant/customers?origin_id={origin['id']}&tag_id={tag['id']}").json()[
            "total"
        ]
        == 1
    )
    for term in ["5555-1122", "ada@example.com", "Ada Pruebas", "ADA"]:
        assert get(client, "/tenant/customers/options?q=" + term).json() == [
            {"id": row["id"], "name": "Ada Pruebas", "code": "ADA"}
        ]
    assert patch(client, f"/tenant/{path}/{origin['id']}", {"state": "ARCHIVED"}).status_code == 200
    assert (
        patch(client, f"/tenant/customers/{row['id']}", {"name": "Ada Actualizada"}).status_code
        == 200
    )
    assert (
        post(
            client,
            "/tenant/customers",
            {"name": "Otra persona", "code": "OT", "origin_id": origin["id"]},
        ).status_code
        == 422
    )
    assert login(client, "propietario.glamour-nails").status_code == 200
    assert patch(client, f"/tenant/{path}/{origin['id']}", {"name": "Cruzada"}).status_code == 404


def test_candidates_resource_capacity_continuity_and_package_estimate(client):
    assert login(client).status_code == 200
    loc = branch(client)
    first = save(
        client,
        "resources",
        {
            "name": "Silla 1",
            "code": "S1",
            "branch_id": loc,
            "resource_type": "Silla",
            "capacity": 1,
            "shifts": [{"weekday": 0, "start": "09:00", "end": "10:00"}],
        },
    )
    second = save(
        client,
        "resources",
        {
            "name": "Silla 2",
            "code": "S2",
            "branch_id": loc,
            "resource_type": "Silla",
            "capacity": 1,
            "shifts": [{"weekday": 0, "start": "10:00", "end": "12:00"}],
        },
    )
    service = sample_service(
        client,
        offers=[{"branch_id": loc, "requirements": [{"resource_type": "Silla", "quantity": 1}]}],
    )
    change(
        client,
        f"branches/{loc}/business-hours",
        {"shifts": [{"weekday": 0, "start": "09:00", "end": "12:00"}]},
    )
    worker = save(
        client,
        "specialists",
        {
            "name": "Especialista para cálculo",
            "code": "CAL",
            "branches": [loc],
            "assignments": [
                {"service_id": service["id"], "price_minor": 17700, "ends_on": "2035-07-02"}
            ],
            "shifts": [{"weekday": 0, "branch_id": loc, "start": "09:00", "end": "12:00"}],
        },
    )
    estimate = {"branch_id": loc, "service_id": service["id"]}
    endpoint = "/tenant/availability/candidates"
    query = {**estimate, "start": "2035-07-02T15:30:00Z", "end": "2035-07-02T18:00:00Z"}
    candidates = post(client, endpoint, query).json()["items"]
    assert (
        candidates[0]["start"].startswith("2035-07-02T16:00")
        and candidates[0]["estimate"]["price_minor"] == 17700
    )
    assert candidates[0]["estimate"]["total_minutes"] == 60
    detail = post(
        client,
        "/tenant/services/estimate-detail",
        {**estimate, "employee_id": worker["id"], "day": "2035-07-02"},
    ).json()
    assert detail["compatible_specialists"][0]["id"] == worker["id"]
    assert detail["breakdown"][0]["price_minor"] == 17700
    path = "/tenant/services/" + service["id"]
    assert (
        patch(
            client,
            path,
            {
                "offers": [
                    {
                        "branch_id": loc,
                        "resource_ids": [first["id"]],
                        "requirements": [{"resource_type": "Silla", "quantity": 1}],
                    }
                ]
            },
        ).status_code
        == 200
    )
    assert post(client, endpoint, query).json()["items"] == []
    assert (
        patch(
            client,
            path,
            {
                "offers": [
                    {"branch_id": loc, "requirements": [{"resource_type": "Silla", "quantity": 2}]}
                ]
            },
        ).status_code
        == 200
    )
    assert post(client, endpoint, query).json()["items"] == []
    assert patch(client, "/tenant/resources/" + second["id"], {"capacity": 2}).status_code == 200
    assert len(post(client, endpoint, query).json()["items"]) == 1
    pack = save(
        client,
        "service-packages",
        {
            "name": "Paquete unitario",
            "items": [{"service_id": service["id"]}],
            "price_minor": 18900,
        },
    )
    calculated = post(
        client, f"/tenant/service-packages/{pack['id']}/estimate", {"branch_id": loc}
    ).json()
    assert calculated["price_minor"] == 18900 and calculated["total_minutes"] == 60
    window = {key: query[key] for key in ("branch_id", "start", "end")}
    availability = post(client, f"/tenant/service-packages/{pack['id']}/availability", window)
    assert availability.status_code == 200 and availability.json()["steps"][0]["id"] == worker["id"]
    assert patch(client, path + "/specialists", {worker["id"]: False}).json() == []
    assert (
        post(client, f"/tenant/service-packages/{pack['id']}/availability", window).json()["steps"]
        == []
    )
    assert (
        patch(client, path + "/specialists", {worker["id"]: True}).json()[0]["price_minor"] == 17700
    )
    assert (
        post(
            client,
            f"/tenant/service-packages/{pack['id']}/estimate",
            {"branch_id": loc, "selections": [{"service_id": str(uuid4())}]},
        ).status_code
        == 422
    )


@pytest.mark.parametrize("day,expected", [("2035-03-11", "no existe"), ("2035-11-04", "ambigua")])
def test_ambiguous_and_missing_local_times(day, expected):
    with pytest.raises(HTTPException) as caught:
        local_interval(
            date.fromisoformat(day),
            "02:10" if "03" in day[5:7] else "01:10",
            "03:10",
            "America/New_York",
        )
    assert expected in caught.value.detail


def test_backup_carries_catalogs_images_and_storage_usage(client, monkeypatch, tmp_path):
    from base64 import b64encode
    from io import BytesIO
    from pathlib import Path

    from PIL import Image
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    from app.core.config import settings
    from app.database.connection import engine
    from app.modules.backups.models import BackupRecord
    from app.modules.backups.service import restore_isolated
    from app.modules.operations.models import Reference
    from app.shared.files import storage_usage

    monkeypatch.setenv("BACKUP_DIR", str(tmp_path / "archives"))
    settings.cache_clear()
    assert login(client).status_code == 200
    entry = save(
        client,
        "operational-catalogs/specialties",
        {"name": "Especialidad respaldada", "code": "RES"},
    )
    buffer = BytesIO()
    Image.new("RGB", (12, 12), "purple").save(buffer, "PNG")
    asset = save(
        client,
        "media/upload",
        {
            "name": "Foto respaldada",
            "file": {"name": "foto.png", "content": b64encode(buffer.getvalue()).decode()},
        },
    )
    usage = get(client, "/tenant/subscription/usage").json()["storage"]["used_bytes"]
    assert usage == asset["size"]
    assert login(client, "plataforma").status_code == 200
    response = post(client, "/platform/backups")
    assert response.status_code == 201
    with Session(engine()) as db:
        manifest = restore_isolated(
            db.get(BackupRecord, response.json()["id"]), tmp_path / "restored"
        )
    assert manifest["revision"] == "0017_inventory_close"
    copy = create_engine(
        "sqlite:///" + (Path(tmp_path) / "restored" / "restored.sqlite3").as_posix()
    )
    try:
        with Session(copy) as db:
            assert db.get(Reference, entry["id"]).name == "Especialidad respaldada"
            assert storage_usage(db, entry["tenant_id"], None)["used_bytes"] == usage
    finally:
        copy.dispose()
