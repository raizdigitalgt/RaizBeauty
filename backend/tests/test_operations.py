import hashlib
import json
from base64 import b64encode, urlsafe_b64encode
from contextlib import closing
from datetime import datetime
from io import BytesIO
from pathlib import Path
from sqlite3 import connect
from zipfile import ZIP_DEFLATED, ZipFile

from conftest import API, PASSWORD, login
from cryptography.fernet import Fernet
from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_commercial import contract
from test_tenants import business_data, get, patch, post

from app.core.config import settings
from app.core.security import key
from app.database.connection import engine
from app.modules.backups import service
from app.modules.backups.models import BackupRecord
from app.modules.commercial.demo import seed_demo_commercial
from app.modules.operations import models as m
from app.modules.operations.demo import seed_demo_operations


def save(client, path, payload):
    result = post(client, "/tenant/" + path, payload)
    assert result.status_code == 201, result.text
    return result.json()


def change(client, path, payload):
    result = client.put(API + "/tenant/" + path, json=payload)
    assert result.status_code == 200, result.text
    return result.json()


def sample_service(client, **fields):
    category = save(client, "service-categories", {"name": "Uñas"})
    return save(
        client,
        "services",
        {
            "name": "Manicura",
            "code": "MANI",
            "category_id": category["id"],
            "price_minor": 12950,
            "duration": 45,
            "preparation": 5,
            "cleanup": 10,
            **fields,
        },
    )


def branch(client):
    return get(client, "/tenant/branches").json()["items"][0]["id"]


def onboard(client):
    assert login(client, "plataforma").status_code == 200
    created = post(client, "/platform/tenants", business_data()).json()
    token = created["invitation"]["activation_link"].split("#token=")[1]
    assert (
        post(client, "/auth/accept-invitation", {"token": token, "password": PASSWORD}).status_code
        == 200
    )
    assert login(client, "duena@example.com").status_code == 200
    return created


def test_catalog_price_variant_branch_addons_packages_and_isolation(client):
    assert login(client).status_code == 200
    service_row = sample_service(client)
    service_id = service_row["id"]
    base = "/tenant/services/" + service_id
    loc = branch(client)
    addon = save(
        client,
        "service-addons",
        {"name": "Hidratación", "price_minor": 160, "duration": 10, "max_quantity": 2},
    )
    assert change(client, "services/" + service_id + "/addons", [addon["id"]]) == [addon["id"]]
    variant = {"code": "LARGA", "name": "Larga", "price_minor": 17025, "duration": 70}
    assert post(client, base + "/variants", variant).status_code == 201
    assert post(client, base + "/variants", variant).status_code == 422
    assert (
        patch(
            client, base, {"offers": [{"branch_id": loc, "price_minor": 11000, "duration": 40}]}
        ).status_code
        == 200
    )
    request = {
        "service_id": service_id,
        "branch_id": loc,
        "addons": [{"id": addon["id"], "quantity": 2}],
    }
    price = post(client, "/tenant/services/estimate", request).json()
    assert price == {
        "price_minor": 11320,
        "duration": 60,
        "preparation": 5,
        "cleanup": 10,
        "price_type": "FIXED",
        "total_minutes": 75,
    }
    price = post(client, "/tenant/services/estimate", {**request, "variant_code": "LARGA"}).json()
    assert price["price_minor"] == 17345 and price["total_minutes"] == 105
    assert (
        post(
            client,
            "/tenant/services/estimate",
            {**request, "addons": [{"id": addon["id"], "quantity": 3}]},
        ).status_code
        == 422
    )
    group = save(
        client,
        "service-packages",
        {
            "name": "Combo",
            "items": [{"service_id": service_id, "variant_codes": ["LARGA"]}],
            "price_minor": 30000,
        },
    )
    assert group["items"][0]["variant_codes"] == ["LARGA"]
    assert (
        get(
            client, f"/tenant/services?category_id={service_row['category_id']}&branch_id={loc}"
        ).json()["total"]
        == 1
    )
    assert (
        post(client, base + "/duplicate", {"name": "Manicura de prueba", "code": "COPIA"}).json()[
            "state"
        ]
        == "INACTIVE"
    )
    assert post(client, base + "/archive").json()["state"] == "ARCHIVED"
    assert post(client, "/tenant/services/estimate", request).status_code == 404
    assert login(client, "propietario.glamour-nails").status_code == 200
    assert get(client, base).status_code == 404
    assert (
        post(
            client,
            "/tenant/service-packages",
            {"name": "Ajeno", "items": [{"service_id": service_id}]},
        ).status_code
        == 404
    )


def test_schedule_intersection_break_absence_closure_and_resource(client):
    assert login(client).status_code == 200
    loc = branch(client)
    resource = save(
        client,
        "resources",
        {"name": "Mesa 1", "code": "MESA", "resource_type": "Manicura", "branch_id": loc},
    )
    row = sample_service(client, offers=[{"branch_id": loc, "resource_ids": [resource["id"]]}])
    employee = save(
        client,
        "specialists",
        {
            "name": "Andrea",
            "code": "E01",
            "branches": [loc],
            "assignments": [{"service_id": row["id"], "branches": [loc]}],
        },
    )
    person = "employees/" + employee["id"]
    assert employee["membership_id"] is None and employee["specialist"]
    membership = get(client, "/tenant/users").json()["items"][0]["id"]
    assert (
        patch(client, "/tenant/" + person, {"membership_id": membership}).json()["membership_id"]
        == membership
    )
    change(
        client,
        f"branches/{loc}/business-hours",
        {
            "shifts": [{"weekday": 0, "start": "09:00", "end": "18:00"}],
            "closures": [
                {"start": "2030-07-08T22:00:00Z", "end": "2030-07-08T23:00:00Z", "kind": "HOLIDAY"}
            ],
        },
    )
    shift = {
        "branch_id": loc,
        "weekday": 0,
        "start": "08:00",
        "end": "15:00",
        "breaks": [{"start": "12:00", "end": "13:00"}],
    }
    change(
        client,
        person + "/schedules",
        [shift, {"branch_id": loc, "weekday": 0, "start": "15:30", "end": "18:00"}],
    )
    assert (
        client.put(API + "/tenant/" + person + "/schedules", json=[shift, shift]).status_code == 409
    )
    assert (
        client.put(
            API + "/tenant/" + person + "/schedules",
            json=[{**shift, "breaks": [{"start": "07:00", "end": "09:00"}]}],
        ).status_code
        == 422
    )
    assert (
        post(
            client,
            "/tenant/" + person + "/absences",
            {"start": "2030-07-08T16:00:00Z", "end": "2030-07-08T17:00:00Z", "kind": "MEETING"},
        ).status_code
        == 201
    )
    request = {
        "employee_id": employee["id"],
        "service_id": row["id"],
        "branch_id": loc,
        "day": "2030-07-08",
    }
    result = post(client, "/tenant/availability/preview", request)
    assert result.status_code == 200, result.text
    body = result.json()
    assert body["preliminary"] and body["timezone"] == "America/Guatemala"
    assert {key: datetime.fromisoformat(value) for key, value in body["intervals"][0].items()} == {
        "start": datetime.fromisoformat("2030-07-08T15:00:00Z"),
        "end": datetime.fromisoformat("2030-07-08T16:00:00Z"),
    }
    assert all(
        not (part["start"] < "2030-07-08T22:30:00Z" < part["end"]) for part in body["intervals"]
    )
    assert (
        patch(
            client, "/tenant/resources/" + resource["id"], {"operational_status": "MAINTENANCE"}
        ).status_code
        == 200
    )
    assert not post(client, "/tenant/availability/preview", request).json()["intervals"]
    assert patch(client, "/tenant/" + person, {"state": "INACTIVE"}).status_code == 200
    assert post(client, "/tenant/availability/preview", request).status_code == 404


def test_customer_consent_private_media_deduplication_and_exports(client):
    assert login(client).status_code == 200
    loc = branch(client)
    first = save(
        client,
        "customers",
        {
            "name": "Rosa",
            "code": "C001",
            "phone": "5555-1122",
            "email": "ROSA@example.com",
            "branch_id": loc,
        },
    )
    second = save(
        client, "customers", {"name": "Rose", "code": "C002", "phone": "55551122", "branch_id": loc}
    )
    first_path = "/tenant/customers/" + first["id"]
    assert first["email"] == "rosa@example.com"
    assert get(client, "/tenant/customers?q=55551122").json()["total"] == 2
    assert get(client, first_path + "/duplicates").json()[0]["id"] == second["id"]
    assert (
        post(
            client,
            "/tenant/customers/merge",
            {"source_id": second["id"], "destination_id": first["id"]},
        ).status_code
        == 200
    )
    note = {"category": "Cuidado", "content": "Información opcional", "sensitive": True}
    assert post(client, first_path + "/notes", note).status_code == 409
    for kind in ["OPTIONAL_DATA", "PRIVATE_PHOTO"]:
        assert (
            post(
                client,
                first_path + "/consents",
                {"type": kind, "granted": True, "text_version": "2026-01"},
            ).status_code
            == 201
        )
    assert post(client, first_path + "/notes", note).status_code == 201
    assert len(get(client, first_path + "/notes").json()) == 1
    image = BytesIO()
    Image.new("RGB", (8, 8), "red").save(image, "PNG")
    upload = {
        "name": "Fotografía",
        "purpose": "CUSTOMER_PHOTO",
        "customer_id": first["id"],
        "file": {"name": "demo.png", "content": b64encode(image.getvalue()).decode()},
    }
    row = save(client, "media/upload", upload)
    assert save(client, "media/upload", upload)["id"] == row["id"]
    asset = "/tenant/media/" + row["id"]
    assert get(client, asset + "/file").headers["content-type"] == "image/jpeg"
    assert (
        get(client, "/tenant/subscription/usage").json()["storage"]["categories"]["images"]
        == row["size"]
    )
    assert (
        post(
            client,
            "/tenant/galleries",
            {"name": "Álbum", "published": True, "items": [{"media_id": row["id"]}]},
        ).status_code
        == 409
    )
    assert b"ROSA" not in post(client, "/tenant/customers/export").content
    assert login(client, "especialista.bella-studio").status_code == 200
    assert get(client, first_path).status_code == 403
    assert login(client, "propietario.glamour-nails").status_code == 200
    assert get(client, first_path).status_code == 404
    assert get(client, asset + "/file").status_code == 404
    assert login(client).status_code == 200
    assert (
        post(
            client,
            first_path + "/consents",
            {"type": "OPTIONAL_DATA", "granted": False, "text_version": "2026-01"},
        ).status_code
        == 201
    )
    assert get(client, first_path + "/notes").json() == []
    assert get(client, f"/tenant/media?customer_id={first['id']}").json()["total"] == 1
    assert (
        post(
            client,
            first_path + "/consents",
            {"type": "PRIVATE_PHOTO", "granted": False, "text_version": "2026-01"},
        ).status_code
        == 201
    )
    assert get(client, f"/tenant/media?customer_id={first['id']}").json()["total"] == 0
    assert get(client, asset + "/file").status_code == 404
    assert client.delete(API + asset).status_code == 200
    assert get(client, "/tenant/subscription/usage").json()["storage"]["used_bytes"] == 0


def test_public_catalog_filters_fields_and_reacts_to_revocation_and_suspension(client):
    business = onboard(client)
    slug = business["slug"]
    public = "/public/businesses/" + slug
    service_row = sample_service(client, public=True, price_type="VARIABLE", aftercare="No público")
    assert get(client, public + "/services").status_code == 404
    assert (
        patch(
            client, "/tenant/booking-settings", {"public": True, "description": "Catálogo público"}
        ).status_code
        == 200
    )
    item = get(client, public + "/services").json()["items"][0]
    assert item["id"] == service_row["id"] and item["price_minor"] is None
    assert set(item).isdisjoint({"materials", "aftercare", "deposit", "tenant_id"})
    loc = branch(client)
    customer = save(client, "customers", {"name": "Privada", "code": "C01", "branch_id": loc})
    person = save(
        client,
        "specialists",
        {
            "name": "Nombre privado",
            "professional_name": "Luz",
            "code": "L01",
            "branches": [loc],
            "email": "privado@example.com",
            "public": True,
        },
    )
    assert get(client, public + "/specialists").json()[0]["id"] == person["id"]
    assert "privado@example.com" not in get(client, public + "/specialists").text
    endpoint = f"/tenant/customers/{customer['id']}/consents"
    for kind in ["PRIVATE_PHOTO", "PUBLIC_PHOTO"]:
        assert (
            post(
                client, endpoint, {"type": kind, "granted": True, "text_version": "Texto 1"}
            ).status_code
            == 201
        )
    image = BytesIO()
    Image.new("RGB", (5, 5), "blue").save(image, "WEBP")
    media = save(
        client,
        "media/upload",
        {
            "name": "Foto",
            "purpose": "CUSTOMER_PHOTO",
            "customer_id": customer["id"],
            "file": {"name": "foto.webp", "content": b64encode(image.getvalue()).decode()},
        },
    )
    assert get(client, public + "/media/" + media["id"]).status_code == 404
    save(
        client,
        "galleries",
        {"name": "Selección autorizada", "published": True, "items": [{"media_id": media["id"]}]},
    )
    assert get(client, public + "/media/" + media["id"]).status_code == 200
    assert (
        post(
            client, endpoint, {"type": "PUBLIC_PHOTO", "granted": False, "text_version": "Texto 1"}
        ).status_code
        == 201
    )
    assert get(client, public + "/gallery").json()[0]["items"] == []
    assert get(client, public + "/media/" + media["id"]).status_code == 404
    assert login(client, "plataforma").status_code == 200
    assert post(client, "/platform/tenants/" + business["id"] + "/suspend").status_code == 200
    assert get(client, public + "/services").status_code == 404


def test_material_and_commission_estimates_with_entitlements(client):
    assert login(client, "plataforma").status_code == 200
    contract(client, business="bella-studio", code="EMPRESARIAL")
    contract(client, code="BASICO")
    assert login(client).status_code == 200
    service_row = sample_service(client)
    staff = save(
        client, "specialists", {"name": "María", "code": "E01", "branches": [branch(client)]}
    )
    material = save(
        client, "materials", {"name": "Polvo", "code": "POLVO", "unit": "Gramo", "cost_minor": 125}
    )
    path = "services/" + service_row["id"]
    change(
        client,
        path + "/materials",
        [{"material_id": material["id"], "quantity_milli": 1500, "waste_bps": 1000}],
    )
    assert get(client, "/tenant/" + path + "/material-estimate").json()["cost_minor"] == 206
    save(
        client, "commission-rules", {"name": "Porcentaje general", "kind": "GROSS", "amount": 1500}
    )
    rule = save(
        client,
        "commission-rules",
        {
            "name": "Específica",
            "service_id": service_row["id"],
            "employee_id": staff["id"],
            "kind": "NET",
            "amount": 2000,
        },
    )
    query = {
        "employee_id": staff["id"],
        "service_id": service_row["id"],
        "gross_minor": 12950,
        "day": "2030-06-01",
    }
    assert post(client, "/tenant/commission-rules/preview", query).status_code == 422
    assert post(
        client, "/tenant/commission-rules/preview", {**query, "net_minor": 9999}
    ).json() == {"estimated": True, "amount_minor": 2000, "rule_id": rule["id"]}
    assert login(client, "propietario.glamour-nails").status_code == 200
    assert get(client, "/tenant/services").status_code == 200
    for endpoint in ["materials", "galleries", "commission-rules"]:
        assert get(client, "/tenant/" + endpoint).status_code == 403


def test_demo_preserves_population_and_is_idempotent(client):
    with Session(engine()) as db, db.begin():
        seed_demo_commercial(db)
        seed_demo_operations(db)
        seed_demo_operations(db)
        assert len(list(db.scalars(select(m.Customer)))) == 40
        assert len(list(db.scalars(select(m.Service)))) == 19
        assert len(list(db.scalars(select(m.Employee)))) == 7


def test_backup_streams_large_sqlite_and_restores_legacy(client, monkeypatch, tmp_path):
    monkeypatch.setenv("BACKUP_DIR", str(tmp_path / "backups"))
    settings.cache_clear()
    assert login(client, "plataforma").status_code == 200
    source = Path(settings().db_url().database)
    with closing(connect(source)) as conn, conn:
        conn.execute("CREATE TABLE phase3_backup_fixture (payload BLOB)")
        for _ in range(17):
            conn.execute("INSERT INTO phase3_backup_fixture VALUES (zeroblob(?))", (8 * 1024**2,))
    request = post(client, "/platform/backups")
    assert request.status_code == 201, request.text
    record = request.json()
    response = post(client, "/platform/backups/" + record["id"] + "/verify")
    assert response.json()["manifest"]["bytes"] > 128 * 1024**2
    with Session(engine()) as db:
        result = service.restore_isolated(db.get(BackupRecord, record["id"]), tmp_path / "isolated")
    assert result["format"] == service.FORMAT
    with closing(connect(tmp_path / "isolated" / "restored.sqlite3")) as restored:
        assert (
            restored.execute("SELECT sum(length(payload)) FROM phase3_backup_fixture").fetchone()[0]
            == 136 * 1024**2
        )
    with closing(connect(source)) as conn:
        conn.execute("DROP TABLE phase3_backup_fixture")
        conn.commit()
        conn.execute("VACUUM")
    snapshot = tmp_path / "legacy.db"
    with closing(connect(source)) as conn, closing(connect(snapshot)) as backup:
        conn.backup(backup)
        backup.execute("PRAGMA journal_mode=DELETE")
        backup.execute("UPDATE alembic_version SET version_num='0006'")
        backup.commit()
    content = snapshot.read_bytes()
    archive = BytesIO()
    with ZipFile(archive, "w", ZIP_DEFLATED) as packed:
        packed.writestr("database.sqlite3", content)
        packed.writestr(
            "manifest.json",
            json.dumps(
                {
                    "format": service.LEGACY_FORMAT,
                    "bytes": len(content),
                    "sha256": hashlib.sha256(content).hexdigest(),
                    "revision": "0006",
                }
            ),
        )
    sealed = Fernet(urlsafe_b64encode(key("backup-v1"))).encrypt(archive.getvalue())
    from uuid import uuid4

    legacy_id = str(uuid4())
    service.path_for(legacy_id).write_bytes(sealed)
    legacy = BackupRecord(
        id=legacy_id, size=len(sealed), sha256=hashlib.sha256(sealed).hexdigest(), revision="0006"
    )
    assert service.restore_isolated(legacy, tmp_path / "legacy-restored")["revision"] == "0006"
    ciphertext = service.path_for(record["id"])
    damaged = bytearray(ciphertext.read_bytes())
    damaged[-1] ^= 1
    ciphertext.write_bytes(damaged)
    with Session(engine()) as db, db.begin():
        db.get(BackupRecord, record["id"]).sha256 = hashlib.sha256(damaged).hexdigest()
    assert post(client, "/platform/backups/" + record["id"] + "/verify").status_code == 409

    def no_space(*args):
        raise ValueError("Espacio insuficiente")

    monkeypatch.setattr(service, "ensure_space", no_space)
    assert post(client, "/platform/backups").status_code == 503
    assert all(path.suffix == ".rbk" for path in service.root().iterdir())


def test_staff_role_and_branch_bounds_prevent_cross_branch_writes(client):
    assert login(client).status_code == 200
    locations = get(client, "/tenant/branches").json()["items"]
    first, other = (row["id"] for row in locations)
    confidential = save(
        client, "customers", {"name": "Persona de otra sede", "code": "OTRA", "branch_id": other}
    )
    service_row = sample_service(client, offers=[{"branch_id": other}])
    from app.modules.roles.models import MembershipRole, Role
    from app.modules.roles.policy import replace_permissions
    from app.modules.tenants.models import TenantMembership
    from app.modules.users.models import User

    with Session(engine()) as db, db.begin():
        member = db.scalar(
            select(TenantMembership)
            .join(User, User.id == TenantMembership.user_id)
            .where(User.username == "recepcion.bella-studio")
        )
        member.all_branches = False
        role = Role(
            tenant_id=member.tenant_id,
            scope=member.tenant_id,
            kind="TENANT",
            code="CIERRE",
            name="Acceso limitado",
            built_in=False,
        )
        db.add(role)
        db.flush()
        db.add(MembershipRole(tenant_id=member.tenant_id, role_id=role.id, membership_id=member.id))
        replace_permissions(
            db,
            role,
            {
                "tenant.customers.view",
                "tenant.customers.create",
                "tenant.services.view",
                "tenant.resources.manage",
                "tenant.branch_hours.manage",
            },
        )
    assert login(client, "recepcion.bella-studio").status_code == 200
    assert get(client, "/tenant/customers/" + confidential["id"]).status_code == 404
    assert get(client, "/tenant/services/" + service_row["id"]).status_code == 404
    assert (
        post(
            client, "/tenant/customers", {"name": "Cruzado", "code": "CRUZ", "branch_id": other}
        ).status_code
        == 404
    )
    assert client.put(API + f"/tenant/branches/{other}/business-hours", json={}).status_code == 404
    assert get(client, "/tenant/customers/export").status_code == 403
    assert (
        post(
            client,
            "/tenant/resources",
            {"name": "En otra sede", "code": "SILLA", "branch_id": other, "resource_type": "Silla"},
        ).status_code
        == 404
    )


def test_templates_resource_blocks_media_and_dashboard(client):
    assert login(client).status_code == 200
    loc = branch(client)
    staff = save(client, "specialists", {"name": "Eva Equipo", "code": "EVAL", "branches": [loc]})
    path = "/tenant/employees/" + staff["id"]
    template = save(
        client,
        "schedule-templates",
        {"name": "Turno base", "shifts": [{"weekday": 1, "start": "09:00", "end": "17:00"}]},
    )
    assert get(client, "/tenant/schedule-templates/" + template["id"]).status_code == 200
    assert (
        post(
            client, path + "/apply-template", {"template_id": template["id"], "branch_id": loc}
        ).status_code
        == 200
    )
    assert get(client, path + "/schedules").json()[0]["weekday"] == 1
    assert (
        post(
            client, path + "/apply-template", {"template_id": template["id"], "branch_id": loc}
        ).status_code
        == 409
    )
    assert (
        get(client, f"/tenant/availability/specialists?branch_id={loc}").json()[0]["id"]
        == staff["id"]
    )
    resource = save(
        client,
        "resources",
        {"code": "CAB", "name": "Cabina", "resource_type": "Spa", "branch_id": loc},
    )
    blocks = f"/tenant/resources/{resource['id']}/blocks"
    assert (
        post(
            client, blocks, {"start": "2030-07-08T17:00:00Z", "end": "2030-07-08T16:00:00Z"}
        ).status_code
        == 422
    )
    assert (
        post(
            client, blocks, {"start": "2030-07-08T17:00:00Z", "end": "2030-07-08T18:00:00Z"}
        ).status_code
        == 201
    )
    assert len(get(client, blocks).json()) == 1
    row = sample_service(client)
    roster = change(
        client,
        f"services/{row['id']}/specialists",
        [{"employee_id": staff["id"], "branches": [loc]}],
    )
    assert roster[0]["id"] == staff["id"]
    assert get(client, f"/tenant/services?specialist_id={staff['id']}").json()["total"] == 1
    assert get(client, "/tenant/operations/dashboard").json()["specialists"] == 1
    assert (
        post(
            client,
            "/tenant/media/upload",
            {"name": "Formato inválido", "file": {"name": "mal.png", "content": "aG9sYQ=="}},
        ).status_code
        == 422
    )
    folder = save(client, "media/folders", {"name": "Fotos de catálogo"})
    image = BytesIO()
    Image.new("RGB", (5, 5), "violet").save(image, "PNG")
    asset = save(
        client,
        "media/upload",
        {
            "name": "Material visual",
            "folder_id": folder["id"],
            "file": {"name": "muestra.png", "content": b64encode(image.getvalue()).decode()},
        },
    )
    endpoint = "/tenant/media/" + asset["id"]
    assert get(client, "/tenant/media?folder_id=" + folder["id"]).json()["total"] == 1
    assert patch(client, endpoint, {"name": "Renombrada"}).status_code == 200
    assert (
        patch(client, "/tenant/services/" + row["id"], {"image_ids": [asset["id"]]}).status_code
        == 200
    )
    assert get(client, endpoint + "/usages").json()[0]["id"] == row["id"]
    assert client.delete(API + endpoint).status_code == 409


def test_operational_references_and_publication_validation(client):
    assert login(client).status_code == 200
    branch_one, branch_two = [
        item["id"] for item in get(client, "/tenant/branches").json()["items"]
    ]
    resource = save(
        client,
        "resources",
        {"name": "Silla", "code": "OTRA-S", "resource_type": "Silla", "branch_id": branch_two},
    )
    row = sample_service(client)
    service_endpoint = "/tenant/services/" + row["id"]
    assert (
        patch(
            client,
            service_endpoint,
            {"offers": [{"branch_id": branch_one, "resource_ids": [resource["id"]]}]},
        ).status_code
        == 422
    )
    assert patch(client, service_endpoint, {"duration": 0}).status_code == 422
    assert (
        patch(client, service_endpoint, {"deposit_type": "PERCENT", "deposit": 11000}).status_code
        == 422
    )
    assert (
        post(
            client,
            service_endpoint + "/variants",
            {"name": "Sin duración", "code": "ZERO", "duration": 0},
        ).status_code
        == 422
    )
    assert (
        post(
            client,
            "/tenant/service-packages",
            {"name": "Incorrecto", "items": [{"service_id": row["id"], "variant_codes": ["OTRA"]}]},
        ).status_code
        == 422
    )
    assert (
        patch(
            client, "/tenant/booking-settings", {"minimum_hours": 48, "maximum_days": 1}
        ).status_code
        == 422
    )
    assert (
        patch(
            client,
            "/tenant/booking-settings",
            {"default_branch": branch_one, "portal_text": "Saludos"},
        ).status_code
        == 200
    )
    assert get(client, "/tenant/booking-settings").json()["portal_text"] == "Saludos"
    assert (
        post(
            client, "/tenant/customers", {"name": "Prueba", "code": "TEL", "phone": "5555-abc"}
        ).status_code
        == 422
    )
    assert (
        post(
            client,
            "/tenant/employees",
            {
                "name": "No especialista",
                "code": "NONSPE",
                "branches": [branch_one],
                "assignments": [{"service_id": row["id"]}],
            },
        ).status_code
        == 422
    )
    assert (
        post(
            client,
            "/tenant/specialists",
            {
                "name": "Otra ubicación",
                "code": "ALT",
                "branches": [branch_one],
                "primary_branch": branch_two,
            },
        ).status_code
        == 422
    )
    assert (
        post(
            client,
            "/tenant/commission-rules",
            {"name": "Regla inválida", "kind": "GROSS", "amount": 10001},
        ).status_code
        == 422
    )
    assert (
        get(client, service_endpoint + "/material-estimate?variant_code=NINGUNA").status_code == 404
    )
    assert (
        post(
            client,
            "/tenant/services/estimate",
            {"service_id": row["id"], "branch_id": branch_one, "variant_code": "INVALIDA"},
        ).status_code
        == 404
    )
    assert get(client, service_endpoint + "/variants").json() == []
    assert get(client, service_endpoint + "/addons").json() == []


def test_schedule_overlap_uses_utc_across_branch_timezones(client):
    assert login(client).status_code == 200
    first, second = [item["id"] for item in get(client, "/tenant/branches").json()["items"]]
    assert (
        patch(client, f"/tenant/branches/{second}", {"timezone": "America/New_York"}).status_code
        == 200
    )
    staff = save(
        client,
        "specialists",
        {"name": "Turnos en dos zonas", "code": "TZ2", "branches": [first, second]},
    )
    endpoint = API + f"/tenant/employees/{staff['id']}/schedules"
    fixed = {"weekday": 0, "valid_from": "2030-07-01", "valid_until": "2030-07-08"}
    one = {**fixed, "branch_id": first, "start": "08:00", "end": "09:00"}
    equivalent = {**fixed, "branch_id": second, "start": "10:00", "end": "11:00"}
    assert client.put(endpoint, json=[one, equivalent]).status_code == 409
    assert (
        client.put(
            endpoint, json=[one, {**equivalent, "start": "12:00", "end": "13:00"}]
        ).status_code
        == 200
    )
    assert client.put(endpoint, json=[{**one, "valid_until": "2030-06-30"}]).status_code == 422
