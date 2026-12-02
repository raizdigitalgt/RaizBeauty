import os
from pathlib import Path
from unittest.mock import patch

import uvicorn
from alembic.config import Config
from sqlalchemy import select
from sqlalchemy.orm import Session

from alembic import command
from app.cli import catalog, create_superadmin, demo
from app.core.config import settings
from app.database.base import utcnow
from app.database.connection import engine
from app.modules.roles.models import MembershipRole
from app.modules.tenants.models import Tenant, TenantMembership
from app.modules.tenants.service import get_role
from app.modules.users.models import User


def main():
    config = settings()
    if config.environment != "testing" or not os.environ.get("RAIZ_E2E_PASSWORD"):
        raise SystemExit("Configura un entorno aislado de pruebas.")
    command.upgrade(Config(str(Path(__file__).resolve().parents[1] / "alembic.ini")), "head")
    password = os.environ["RAIZ_E2E_PASSWORD"]
    with Session(engine()) as db, db.begin():
        catalog(db)
        demo(db, password)
        create_superadmin(db, "plataforma@example.com", "plataforma", "Equipo de pruebas", password)
        user = db.scalar(select(User).where(User.username == "propietario.bella-studio"))
        tenant = db.scalar(select(Tenant).where(Tenant.slug == "glamour-nails"))
        member = TenantMembership(
            user_id=user.id, tenant_id=tenant.id, all_branches=True, accepted_at=utcnow()
        )
        db.add(member)
        db.flush()
        db.add(
            MembershipRole(
                tenant_id=tenant.id,
                membership_id=member.id,
                role_id=get_role(db, tenant.id, "ADMIN").id,
            )
        )
    with (
        patch("app.modules.communications.router.resolve_host", return_value="203.0.113.10"),
        patch("app.modules.communications.router.send_configured"),
    ):
        uvicorn.run("app.main:app", host="127.0.0.1", port=8101, access_log=False)


if __name__ == "__main__":
    main()
