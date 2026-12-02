from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

from conftest import API, HEADERS, PASSWORD, login
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_tenants import business_data, get, patch, post

from app.database.base import utcnow
from app.database.connection import engine
from app.modules.automation.worker import process_jobs
from app.modules.commercial.models import Subscription
from app.modules.commercial.service import add_months
from app.modules.notifications.models import Notification


def selected_plan(client, code="BASICO"):
    return next(
        row
        for row in get(client, "/platform/plans?size=100").json()["items"]
        if row["code"] == code
    )


def contract(client, business="glamour-nails", code="BASICO", **extra):
    tenant = get(client, "/platform/tenants?q=" + business).json()["items"][0]
    version = selected_plan(client, code)["current_version"]
    result = post(
        client,
        "/platform/subscriptions",
        {"tenant_id": tenant["id"], "version_id": version["id"], **extra},
    )
    assert result.status_code == 201, result.text
    return result.json()


def terms(**extra):
    return {
        "prices_minor": {"MONTHLY": 21010, "ANNUAL": 228000},
        "currency": "GTQ",
        "users": 4,
        "branches": 2,
        "storage_mb": None,
        "features": ["dashboard", "user_management", "business_settings", "multi_branch"],
        "trial_days": 14,
        "grace_days": 5,
        **extra,
    }


def test_plan_versions_and_existing_contract(client):
    assert login(client, "plataforma").status_code == 200
    assert {row["code"] for row in get(client, "/platform/plans").json()["items"]} == {
        "BASICO",
        "PROFESIONAL",
        "EMPRESARIAL",
    }
    assert get(client, "/platform/features").status_code == 200
    assert (
        post(
            client,
            "/platform/plans",
            {"code": "UNKNOWN", "name": "Desconocido", "terms": terms(features=["no_existe"])},
        ).status_code
        == 422
    )
    plan = post(
        client, "/platform/plans", {"code": "A_MEDIDA", "name": "A medida", "terms": terms()}
    ).json()
    assert get(client, "/platform/plans/" + plan["id"]).json()["current_version"]["number"] == 1
    assert (
        patch(client, "/platform/plans/" + plan["id"], {"name": "Contrato especial"}).status_code
        == 200
    )
    created = contract(client, code="A_MEDIDA")
    assert created["price_minor"] == 21010
    duplicate = post(
        client,
        "/platform/subscriptions",
        {"tenant_id": created["tenant_id"], "version_id": created["version_id"]},
    )
    assert duplicate.status_code == 409
    published = post(
        client,
        "/platform/plans/" + plan["id"] + "/versions",
        terms(prices_minor={"MONTHLY": 25000}),
    ).json()
    assert published["number"] == 2
    assert get(client, "/platform/subscriptions/" + created["id"]).json()["price_minor"] == 21010
    record = get(client, "/platform/plans/" + plan["id"] + "/versions").json()["items"]
    assert [row["prices_minor"]["MONTHLY"] for row in record] == [25000, 21010]
    assert post(client, "/platform/plans/" + plan["id"] + "/archive").json()["state"] == "ARCHIVED"
    assert post(client, "/platform/plans/" + plan["id"] + "/versions", terms()).status_code == 409


def test_transactional_signup_and_commercial_access(client):
    assert login(client, "plataforma").status_code == 200
    plan = selected_plan(client)
    body = {
        **business_data(),
        "subscription": {"version_id": plan["current_version"]["id"], "trial": True},
    }
    result = post(client, "/platform/tenants", body)
    assert result.status_code == 201
    tenant = result.json()
    raw = tenant["invitation"]["activation_link"].partition("#token=")[2]
    assert (
        post(client, "/auth/accept-invitation", {"token": raw, "password": PASSWORD}).status_code
        == 200
    )
    assert login(client, body["owner_email"]).json()["tenant"]["id"] == tenant["id"]
    assert get(client, "/tenant/subscription").json()["state"] == "TRIALING"
    assert get(client, "/tenant/subscription/usage").json()["used"] == {"users": 1, "branches": 1}
    keys = {
        feature["code"]: feature for feature in get(client, "/tenant/subscription/features").json()
    }
    assert keys["appointments"]["contracted"] and not keys["appointments"]["available"]
    assert keys["dashboard"]["available"]
    assert get(client, "/platform/plans").status_code == 403
    assert get(client, "/tenant/subscription/plans").status_code == 200
    assert login(client, "especialista.glamour-nails").status_code == 200
    assert get(client, "/tenant/subscription").status_code == 403


def test_pending_invitations_are_quota_reservations_under_concurrency(client):
    assert login(client, "plataforma").status_code == 200
    current = contract(client)
    assert login(client, "propietario.glamour-nails").status_code == 200
    role = next(
        row for row in get(client, "/tenant/roles").json()["items"] if row["code"] == "SPECIALIST"
    )

    def attempt(index):
        with TestClient(client.app, base_url="http://localhost:3000", headers=HEADERS) as other:
            assert login(other, "propietario.glamour-nails").status_code == 200
            return post(
                other,
                "/tenant/users/invite",
                {
                    "name": f"Empleado {index}",
                    "email": f"empleado{index}@example.com",
                    "role_ids": [role["id"]],
                    "all_branches": True,
                },
            ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(attempt, [1, 2])) == [201, 409]
    assert get(client, "/tenant/subscription/usage").json()["used"]["users"] == 3
    assert (
        post(
            client,
            "/tenant/branches",
            {
                "name": "Sucursal adicional",
                "code": "EXTRA",
                "email": "branch@example.com",
                "phone": "12345678",
                "address": "Dirección 2",
                "department": "Guatemala",
                "municipality": "Guatemala",
            },
        ).status_code
        == 409
    )
    assert login(client, "plataforma").status_code == 200
    path = f"/platform/tenants/{current['tenant_id']}/invitations"
    invited = get(client, path).json()["items"][0]
    assert client.delete(API + path + "/" + invited["id"]).status_code == 200
    assert attempt(3) == 201


def test_scheduled_change_downgrade_checks_and_state_protection(client):
    assert login(client, "plataforma").status_code == 200
    row = contract(client, business="bella-studio", code="EMPRESARIAL")
    basic = selected_plan(client)["current_version"]["id"]
    base = "/platform/subscriptions/" + row["id"]
    change = {"version_id": basic, "cycle": "MONTHLY", "reason": "Reducir los límites"}
    assert post(client, base + "/change-plan", change).status_code == 409
    pro = selected_plan(client, "EMPRESARIAL")
    version = post(
        client, "/platform/plans/" + pro["id"] + "/versions", terms(users=30, branches=4)
    ).json()
    due = (utcnow() + timedelta(minutes=10)).isoformat()
    scheduled = post(
        client, base + "/change-plan", {**change, "version_id": version["id"], "effective_at": due}
    ).json()
    assert scheduled["state"] == "SCHEDULED"
    from app.modules.commercial.models import ChangeRequest

    with Session(engine()) as db, db.begin():
        db.get(ChangeRequest, scheduled["id"]).effective_at = utcnow() - timedelta(seconds=1)
    process_jobs(force=True)
    assert get(client, base).json()["version_id"] == version["id"]
    assert (
        post(client, base + "/cancel", {"reason": "Cancelación de prueba"}).json()["state"]
        == "CANCELLED"
    )
    assert (
        post(client, base + "/reactivate", {"reason": "Reanudar operación"}).json()["state"]
        == "ACTIVE"
    )
    assert (
        post(
            client,
            base + "/extend",
            {"reason": "Ajuste acordado", "ends_at": (utcnow() + timedelta(days=120)).isoformat()},
        ).status_code
        == 200
    )
    assert len(get(client, base + "/history").json()["items"]) >= 5


def test_trial_grace_worker_is_durable_and_keeps_only_account_functions(client):
    assert login(client, "plataforma").status_code == 200
    row = contract(client, trial=True, automatic=True)
    assert add_months(datetime(2028, 1, 31, tzinfo=UTC), 1).day == 29
    assert add_months(datetime(2028, 2, 29, tzinfo=UTC), 1, 31).day == 31
    with Session(engine()) as db, db.begin():
        record = db.get(Subscription, row["id"])
        record.period_start = utcnow() - timedelta(days=16)
        record.period_end = record.trial_end = utcnow() - timedelta(days=1)
        record.grace_end = utcnow() + timedelta(days=4)
    process_jobs(force=True)
    process_jobs(force=True)
    assert login(client, "propietario.glamour-nails").status_code == 200
    assert get(client, "/tenant/subscription").json()["state"] == "GRACE_PERIOD"
    assert get(client, "/tenant/dashboard").status_code == 200
    notices = get(client, "/tenant/notifications").json()["items"]
    assert len(notices) == 1
    assert post(client, "/tenant/notifications/" + notices[0]["id"] + "/read").status_code == 200
    assert post(client, "/tenant/notifications/read-all").status_code == 200
    with Session(engine()) as db, db.begin():
        db.get(Subscription, row["id"]).grace_end = utcnow() - timedelta(seconds=1)
    process_jobs(force=True)
    process_jobs(force=True)
    assert get(client, "/tenant/subscription").json()["state"] == "EXPIRED"
    assert get(client, "/tenant/dashboard").status_code == 403
    assert get(client, "/tenant/branches").status_code == 403
    assert get(client, "/tenant/support/tickets").status_code == 200
    assert post(client, "/tenant/subscription/change-request", {"kind": "RENEW"}).status_code == 201
    assert post(client, "/tenant/subscription/change-request", {"kind": "RENEW"}).status_code == 409
    with Session(engine()) as db:
        assert (
            len(
                db.scalars(
                    select(Notification).where(Notification.tenant_id == row["tenant_id"])
                ).all()
            )
            == 2
        )
