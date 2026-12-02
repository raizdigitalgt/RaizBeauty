from uuid import uuid4

import pytest
from conftest import API, HEADERS, PASSWORD, login
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.connection import engine
from app.modules.tenants.models import Branch, BranchMembership, Tenant, TenantMembership


def post(client, path, body=None):
    return client.post(API + path, json=body)


def patch(client, path, body):
    return client.patch(API + path, json=body)


def get(client, path):
    return client.get(API + path)


def business_data():
    return {
        "name": "Lila Studio",
        "legal_name": "Lila Studio, S.A.",
        "slug": "lila-studio",
        "branch_name": "Lila Centro",
        "owner_name": "Dueña Lila",
        "owner_email": "duena@example.com",
        "email": "lila@example.com",
        "business_type": "BEAUTY_SALON",
        "phone": "1111-2222",
        "address": "Avenida de prueba",
        "department": "Guatemala",
        "municipality": "Guatemala",
    }


def branch_data():
    return {
        "name": "Sucursal Oriente",
        "code": "ORIENTE",
        "email": "oriente@example.com",
        "phone": "1111-2222",
        "address": "Avenida de prueba",
        "department": "Guatemala",
        "municipality": "Guatemala",
    }


def test_onboard_business_owner_and_public_resolution(client, monkeypatch):
    from app.modules.tenants import platform

    sent = []
    monkeypatch.setattr(platform, "deliver", lambda *args: sent.append(args))
    assert login(client, "plataforma").json()["area"] == "platform"
    assert get(client, "/tenant/dashboard").status_code == 403
    assert get(client, "/platform/dashboard").json()["active_tenants"] == 2
    created = post(client, "/platform/tenants", business_data())
    assert created.status_code == 201, created.text
    row = created.json()
    assert row["main_branch"]["is_primary"] is True
    assert get(client, "/platform/tenants/" + row["id"]).json()["slug"] == "lila-studio"
    assert get(client, "/public/businesses/lila-studio").json()["name"] == "Lila Studio"
    assert get(client, "/public/businesses/bella-studio").status_code == 404
    assert post(client, "/platform/tenants", business_data()).status_code == 409
    assert (
        patch(client, "/platform/tenants/" + row["id"], {"name": "Lila Nuevo"}).status_code == 200
    )
    assert get(client, "/platform/branches?q=Lila").json()["total"] == 1
    assert get(client, "/platform/users?q=duena").json()["total"] == 1
    with TestClient(client.app, base_url="http://localhost:3000", headers=HEADERS) as owner:
        assert login(owner, "duena@example.com").status_code == 401
        body = {"token": sent[0][-1], "password": PASSWORD}
        assert post(owner, "/auth/accept-invitation", body).status_code == 200
        assert post(owner, "/auth/accept-invitation", body).status_code == 400
        assert login(owner, "duena@example.com").json()["tenant"]["id"] == row["id"]
        assert get(owner, "/tenant/dashboard").json()["active_branches"] == 1
        assert get(owner, "/tenant/branches").json()["items"][0]["id"] == row["main_branch"]["id"]
        assert get(owner, "/platform/dashboard").status_code == 403
        assert post(client, "/platform/tenants/" + row["id"] + "/suspend").status_code == 200
        assert get(owner, "/tenant/dashboard").status_code == 403
        assert post(client, "/platform/tenants/" + row["id"] + "/activate").status_code == 200
        assert get(owner, "/tenant/dashboard").status_code == 200
    actions = {event["action"] for event in get(client, "/platform/audit").json()["items"]}
    assert {
        "platform.tenant_created",
        "platform.tenant_suspended",
        "platform.owner_invited",
    } <= actions


def test_onboard_is_atomic_if_delivery_fails(client, monkeypatch):
    from fastapi import HTTPException

    from app.modules.tenants import platform

    def unavailable(*_args):
        raise HTTPException(503, "Correo no disponible.")

    monkeypatch.setattr(platform, "deliver", unavailable)
    assert login(client, "plataforma").status_code == 200
    assert post(client, "/platform/tenants", business_data()).status_code == 503
    assert get(client, "/platform/tenants?q=lila").json()["total"] == 0
    assert get(client, "/platform/users?q=duena").json()["total"] == 0


def test_tenant_and_branch_scope(client):
    assert login(client).status_code == 200
    with Session(engine()) as db:
        other = db.scalar(select(Tenant).where(Tenant.slug == "glamour-nails"))
        foreign_branch = db.scalar(select(Branch).where(Branch.tenant_id == other.id))
        other_id, branch_id = other.id, foreign_branch.id
    assert post(client, "/auth/select-tenant", {"tenant_id": other_id}).status_code == 403
    assert post(client, "/auth/select-branch", {"branch_id": branch_id}).status_code == 403
    assert patch(client, "/tenant/branches/" + branch_id, {"name": "Cambio"}).status_code == 404
    assert (
        patch(client, "/tenant/profile", {"tenant_id": other_id, "name": "Cambio"}).status_code
        == 422
    )
    assert get(client, "/tenant/branches?q=Glamour").json()["total"] == 0
    assert get(client, "/tenant/users?q=glamour").json()["total"] == 0
    assert (
        get(client, "/tenant/dashboard?tenant_id=" + other_id).json()["business"] == "Bella Studio"
    )
    assert get(client, "/tenant/dashboard").json()["active_branches"] == 2
    stale = client.get(
        API + "/tenant/dashboard", headers={"X-Raiz-Workspace": other_id + ":" + branch_id}
    )
    assert stale.status_code == 409
    assert get(client, "/tenant/profile").json()["name"] == "Bella Studio"
    with Session(engine()) as db:
        member = db.scalar(select(TenantMembership).where(TenantMembership.tenant_id != other_id))
        db.add(
            BranchMembership(
                tenant_id=member.tenant_id, membership_id=member.id, branch_id=branch_id
            )
        )
        with pytest.raises(IntegrityError):
            db.commit()


def test_branch_create_update_select_and_last_operational(client):
    assert login(client, "propietario.glamour-nails").status_code == 200
    row = get(client, "/tenant/branches").json()["items"][0]
    assert patch(client, "/tenant/branches/" + row["id"], {"active": False}).status_code == 409
    extra = post(client, "/tenant/branches", branch_data())
    assert extra.status_code == 201
    first = extra.json()["id"]
    assert post(client, "/auth/select-branch", {"branch_id": first}).json()["branch_id"] == first
    assert patch(client, "/tenant/branches/" + first, {"name": "Glamour Este"}).status_code == 200
    assert patch(client, "/tenant/branches/" + first, {"active": False}).status_code == 200
    assert get(client, "/auth/me").json()["branch_id"] == row["id"]
    assert (
        patch(
            client, "/tenant/profile", {"currency": "USD", "timezone": "America/New_York"}
        ).status_code
        == 200
    )
    assert (
        patch(client, "/tenant/settings", {"primary_color": "#aabbcc"}).json()["primary_color"]
        == "#aabbcc"
    )
    assert get(client, "/tenant/theme").json()["primary_color"] == "#aabbcc"
    assert get(client, "/tenant/settings").status_code == 200
    assert get(client, "/tenant/notifications").json()["total"] == 0
    events = {row["action"] for row in get(client, "/tenant/audit").json()["items"]}
    assert {"auth.login", "tenant.branch_created", "tenant.settings_updated"} <= events


def test_permissions_roles_and_multi_membership(client, monkeypatch):
    from app.modules.users import router

    assert login(client, "especialista.bella-studio").status_code == 200
    assert get(client, "/tenant/branches").json()["total"] == 1
    assert get(client, "/tenant/users").status_code == 403
    assert post(client, "/tenant/branches", branch_data()).status_code == 403
    assert post(client, "/auth/select-platform").status_code == 403
    assert login(client).status_code == 200
    bella = get(client, "/auth/me").json()["tenant"]["id"]
    branches = get(client, "/tenant/branches").json()["items"]
    assert get(client, "/tenant/permissions").status_code == 200
    custom = post(
        client,
        "/tenant/roles",
        {
            "name": "Coordinación",
            "code": "COORDINACION",
            "permissions": ["tenant.dashboard.view"],
        },
    )
    assert custom.status_code == 201
    role = custom.json()["id"]
    assert (
        patch(
            client, "/tenant/roles/" + role, {"permissions": ["platform.dashboard.view"]}
        ).status_code
        == 403
    )
    assert patch(client, "/tenant/roles/" + role, {"name": "Coordinación local"}).status_code == 200

    sent = []
    monkeypatch.setattr(router, "deliver", lambda *args: sent.append(args))
    body = {
        "name": "Especialista Glamour",
        "email": "especialista.glamour-nails@example.com",
        "role_ids": [role],
        "branch_ids": [str(uuid4())],
    }
    assert post(client, "/tenant/users/invite", body).status_code == 400
    body["branch_ids"] = [branches[1]["id"]]
    invited = post(client, "/tenant/users/invite", body)
    assert invited.status_code == 201
    member = invited.json()["id"]
    assert patch(client, "/tenant/users/" + member, {"active": True}).status_code == 409
    assert post(client, "/tenant/users/" + member + "/reinvite").status_code == 200
    assert (
        post(
            client, "/auth/accept-invitation", {"token": sent[0][-1], "password": PASSWORD}
        ).status_code
        == 400
    )
    assert (
        post(
            client, "/auth/accept-invitation", {"token": sent[1][-1], "password": PASSWORD}
        ).status_code
        == 200
    )
    assert login(client, "especialista.glamour-nails").json()["area"] == "account"
    assert len(get(client, "/auth/me").json()["tenants"]) == 2
    assert (
        post(client, "/auth/select-tenant", {"tenant_id": bella}).json()["branch_id"]
        == branches[1]["id"]
    )
    assert post(client, "/auth/select-branch", {"branch_id": branches[0]["id"]}).status_code == 403
    assert login(client).status_code == 200
    assert patch(client, "/tenant/users/" + member, {"active": False}).status_code == 200
