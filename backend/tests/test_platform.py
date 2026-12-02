import pyotp
from conftest import HEADERS, PASSWORD, login
from fastapi.testclient import TestClient
from test_tenants import business_data, get, patch, post

from app.core.config import settings


def test_platform_owner_reinvitation_and_archive(client, monkeypatch):
    from app.modules.tenants import platform

    sent = []
    monkeypatch.setattr(platform, "deliver", lambda *args: sent.append(args))
    assert login(client, "plataforma").status_code == 200
    created = post(client, "/platform/tenants", {**business_data(), "activate": False})
    route = "/platform/tenants/" + created.json()["id"]
    results = get(client, "/platform/tenants?q=lila&status=PENDING").json()["items"]
    assert results[0]["pending_owner"] is True
    assert post(client, route + "/reinvite-owner").status_code == 200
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
    assert post(client, route + "/reinvite-owner").status_code == 404
    assert post(client, route + "/activate").status_code == 200
    assert post(client, route + "/archive").status_code == 409
    assert post(client, route + "/suspend").status_code == 200
    assert post(client, route + "/archive").json()["status"] == "ARCHIVED"
    assert post(client, route + "/activate").status_code == 409


def test_platform_roles_and_global_account_deactivation(client):
    assert login(client, "plataforma").status_code == 200
    roles = get(client, "/platform/roles").json()["items"]
    assert {row["code"] for row in roles} == {"SUPER_ADMIN", "PLATFORM_ADMIN", "PLATFORM_SUPPORT"}
    assert all(key.startswith("platform.") for row in roles for key in row["permissions"])
    staff = get(client, "/platform/users?q=especialista.bella").json()["items"][0]
    superadmin = get(client, "/platform/users?q=plataforma@").json()["items"][0]
    assert superadmin["protected"] is True
    assert (
        patch(client, "/platform/users/" + superadmin["id"], {"active": False}).status_code == 403
    )
    with TestClient(client.app, base_url="http://localhost:3000", headers=HEADERS) as other:
        assert login(other, "especialista.bella-studio").status_code == 200
        assert patch(client, "/platform/users/" + staff["id"], {"active": False}).status_code == 200
        assert get(other, "/auth/me").status_code == 401
        assert post(other, "/auth/refresh").status_code == 401
        assert patch(client, "/platform/users/" + staff["id"], {"active": True}).status_code == 200
        assert login(other, "especialista.bella-studio").status_code == 200


def test_production_platform_requires_mfa_and_secure_cookies(app, monkeypatch):
    from app.main import create_app

    origin = "https://raiz.example.com"
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("APP_ORIGIN", origin)
    monkeypatch.setenv("SMTP_HOST", "mail.example.com")
    monkeypatch.setenv("SMTP_FROM", "no-reply@example.com")
    settings.cache_clear()
    with TestClient(create_app(), base_url=origin, headers={**HEADERS, "Origin": origin}) as client:
        result = login(client, "plataforma")
        assert result.json()["mfa_enrollment_required"] is True
        assert all("Secure" in cookie for cookie in result.headers.get_list("set-cookie"))
        assert get(client, "/platform/dashboard").status_code == 403
        assert post(client, "/auth/select-platform").status_code == 403
        secret = post(client, "/auth/mfa/setup", {"password": PASSWORD}).json()["secret"]
        codes = post(
            client, "/auth/mfa/verify", {"password": PASSWORD, "code": pyotp.TOTP(secret).now()}
        )
        assert codes.status_code == 200
        assert post(client, "/auth/select-platform").status_code == 200
        assert get(client, "/platform/dashboard").status_code == 200
        assert (
            post(
                client,
                "/auth/mfa/disable",
                {
                    "password": PASSWORD,
                    "code": codes.json()["recovery_codes"][0],
                },
            ).status_code
            == 403
        )
        assert get(client, "/docs").status_code == 404
    settings.cache_clear()
