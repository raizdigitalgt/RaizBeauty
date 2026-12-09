import argparse
import warnings
from getpass import GetPassWarning, getpass
from secrets import token_urlsafe

from email_validator import validate_email
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import passwords
from app.database import models  # noqa: F401
from app.database.base import utcnow
from app.database.connection import engine
from app.modules.audit.service import audit
from app.modules.commercial.catalog import seed_commercial
from app.modules.commercial.demo import seed_demo_commercial
from app.modules.communications.service import seed_templates
from app.modules.operations.demo import seed_demo_operations
from app.modules.roles.models import MembershipRole, PlatformUserRole, Role
from app.modules.roles.policy import seed_catalog
from app.modules.settings.models import PlatformSettings
from app.modules.tenants.models import Branch, BranchMembership, Tenant, TenantMembership
from app.modules.tenants.service import CONTACT, create_tenant, fields, get_role
from app.modules.users.models import User


def catalog(db):
    seed_catalog(db)
    for tenant_id in db.scalars(select(Tenant.id)):
        seed_catalog(db, tenant_id)
    seed_commercial(db)
    seed_templates(db)
    if not db.scalar(select(PlatformSettings.id).where(PlatformSettings.key == "defaults")):
        db.add(
            PlatformSettings(
                key="defaults",
                value={"currency": "GTQ", "timezone": "America/Guatemala", "language": "es"},
            )
        )


def create_superadmin(db, email, username, name, password):
    user = User(
        email=email,
        username=username,
        name=name,
        password_hash=passwords.hash(password),
        verified_at=utcnow(),
    )
    db.add(user)
    db.flush()
    db.add(PlatformUserRole(user_id=user.id, role_id=get_role(db, "platform", "SUPER_ADMIN").id))
    audit(db, None, "platform.superadmin_created", "user", record=user.id)
    return user


def demo(db, password):
    definitions = [
        (
            "Bella Studio",
            "bella-studio",
            "BEAUTY_SALON",
            ["Centro", "Norte"],
            [
                ("propietario", "OWNER"),
                ("admin", "ADMIN"),
                ("recepcion", "RECEPTIONIST"),
                ("especialista", "SPECIALIST"),
            ],
        ),
        (
            "Glamour Nails",
            "glamour-nails",
            "NAIL_STUDIO",
            ["Principal"],
            [("propietario", "OWNER"), ("especialista", "SPECIALIST")],
        ),
    ]
    for name, slug, kind, sites, accounts in definitions:
        if db.scalar(select(Tenant.id).where(Tenant.slug == slug)):
            continue
        tenant, branch = create_tenant(
            db,
            {
                "name": name,
                "legal_name": name,
                "slug": slug,
                "business_type": kind,
                "email": f"contacto@{slug}.example.com",
                "phone": "0000-0000",
                "address": "Dirección de demostración",
                "department": "Guatemala",
                "municipality": "Guatemala",
                "status": "ACTIVE",
                "is_demo": True,
            },
            f"{name} {sites[0]}",
        )
        for site in sites[1:]:
            contact = fields(tenant, CONTACT)
            contact["name"] = f"{name} {site}"
            db.add(Branch(**contact, tenant_id=tenant.id, code=site.upper()))
        for alias, code in accounts:
            username = f"{alias}.{slug}"
            user = User(
                email=f"{username}@example.com",
                username=username,
                name=f"{alias.capitalize()} {name}",
                password_hash=passwords.hash(password),
                verified_at=utcnow(),
            )
            db.add(user)
            db.flush()
            all_branches = code in {"OWNER", "ADMIN"}
            member = TenantMembership(
                tenant_id=tenant.id,
                user_id=user.id,
                all_branches=all_branches,
                accepted_at=utcnow(),
            )
            db.add(member)
            db.flush()
            db.add(
                MembershipRole(
                    tenant_id=tenant.id,
                    membership_id=member.id,
                    role_id=get_role(db, tenant.id, code).id,
                )
            )
            if not all_branches:
                db.add(
                    BranchMembership(
                        tenant_id=tenant.id, membership_id=member.id, branch_id=branch.id
                    )
                )


def demo_accounts(db):
    statement = (
        select(Tenant.name, User.name, User.email, Role.code)
        .join(TenantMembership, TenantMembership.tenant_id == Tenant.id)
        .join(User, User.id == TenantMembership.user_id)
        .join(MembershipRole, MembershipRole.membership_id == TenantMembership.id)
        .join(Role, Role.id == MembershipRole.role_id)
        .where(Tenant.is_demo.is_(True))
        .order_by(Tenant.name, Role.code, User.email)
    )
    return [(*row, "/acceso") for row in db.execute(statement)]


def print_demo_accounts(accounts):
    headings = ("Negocio", "Usuario", "Correo electrónico", "Rol", "Ruta de acceso")
    rows = [headings, *accounts]
    widths = [max(map(len, column)) for column in zip(*rows, strict=True)]
    for index, row in enumerate(rows):
        print(" | ".join(value.ljust(width) for value, width in zip(row, widths, strict=True)))
        if index == 0:
            print("-+-".join("-" * width for width in widths))


def main():
    parser = argparse.ArgumentParser(description="Administración local de Raíz Beauty")
    parser.add_argument(
        "command",
        choices=[
            "seed",
            "demo",
            "create-superadmin",
            "init-env",
            "restore-backup",
            "reconcile-finance",
            "reconcile-inventory",
        ],
    )
    parser.add_argument("--id")
    parser.add_argument("--output")
    args = parser.parse_args()
    if args.command in {"reconcile-finance", "reconcile-inventory"}:
        import json
        from uuid import UUID

        from app.modules.inventory.diagnostics import reconcile_inventory
        from app.modules.pos.reconciliation import reconcile_finance

        try:
            identifier = str(UUID(args.id)) if args.id else None
        except ValueError:
            parser.error("Indica un identificador de negocio válido.")
        with Session(engine()) as db:
            if identifier and db.get(Tenant, identifier) is None:
                parser.error("Negocio no encontrado.")
            check = (
                reconcile_inventory if args.command == "reconcile-inventory" else reconcile_finance
            )
            result = check(db, identifier)
            print(json.dumps(result, ensure_ascii=False, indent=2))
        if result["issues"]:
            raise SystemExit(1)
        return
    if args.command == "restore-backup":
        from uuid import UUID

        from app.modules.backups.models import BackupRecord, RestoreLog
        from app.modules.backups.service import restore_isolated

        try:
            identifier = str(UUID(args.id or ""))
        except ValueError:
            parser.error("Indica un identificador de respaldo válido.")
        if not args.output:
            parser.error("Indica una carpeta de salida aislada con --output.")
        with Session(engine().execution_options(write=True)) as db, db.begin():
            row = db.get(BackupRecord, identifier)
            if row is None:
                parser.error("Respaldo no encontrado.")
            restore_isolated(row, args.output)
            db.add(RestoreLog(backup_id=identifier, disposition="ISOLATED"))
            audit(db, None, "platform.backup_restored_isolated", "backup", record=identifier)
        print("Restauración aislada verificada.")
        return
    if args.command == "init-env":
        from app.core.config import ROOT

        target = ROOT / ".env"
        if not target.exists():
            content = (ROOT / ".env.example").read_text(encoding="utf-8")
            with target.open("x", encoding="utf-8") as stream:
                stream.write(content.replace("SECRET_KEY=\n", f"SECRET_KEY={token_urlsafe(48)}\n"))
        print("Configuración local disponible.")
        return

    if args.command == "demo" and settings().secure:
        parser.error("Los datos ficticios están restringidos a desarrollo y pruebas.")
    if args.command == "create-superadmin":
        email = validate_email(
            input("Correo: ").strip(), check_deliverability=False
        ).normalized.lower()
        username = input("Usuario: ").strip().lower()
        name = input("Nombre: ").strip()
        if not 2 <= len(username) <= 64 or "@" in username or not 2 <= len(name) <= 120:
            parser.error("Usuario o nombre inválido.")
    if args.command in {"demo", "create-superadmin"}:
        with warnings.catch_warnings():
            warnings.simplefilter("error", GetPassWarning)
            try:
                password = getpass("Contraseña (12–128 caracteres): ")
                if not 12 <= len(password) <= 128 or password != getpass(
                    "Confirma la contraseña: "
                ):
                    parser.error("La contraseña es inválida o no coincide.")
            except GetPassWarning:
                parser.error(
                    "Usa una terminal interactiva para ingresar la contraseña de forma segura."
                )
    with Session(engine().execution_options(write=True)) as db, db.begin():
        catalog(db)
        if args.command == "demo":
            from app.modules.appointments.demo import seed_demo_appointments
            from app.modules.inventory.demo import seed_demo_inventory
            from app.modules.pos.demo import seed_demo_finance

            demo(db, password)
            seed_demo_commercial(db)
            seed_demo_operations(db)
            seed_demo_appointments(db)
            seed_demo_finance(db)
            seed_demo_inventory(db)
            accounts = demo_accounts(db)
        if args.command == "create-superadmin":
            create_superadmin(db, email, username, name, password)
    print("Operación completada.")
    if args.command == "demo":
        print_demo_accounts(accounts)


if __name__ == "__main__":
    main()
