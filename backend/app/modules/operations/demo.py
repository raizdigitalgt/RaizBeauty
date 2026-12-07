from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.modules.commercial.models import PlanVersion
from app.modules.commercial.service import subscription
from app.modules.operations import models as m
from app.modules.operations import schemas as s
from app.modules.operations.router import set_fields
from app.modules.tenants.models import Branch, Tenant


def seed_demo_operations(db):
    for slug, count, names in (
        (
            "bella-studio",
            25,
            [
                "Manicura clásica",
                "Manicura semipermanente",
                "Uñas acrílicas",
                "Retiro de gel",
                "Pedicura spa",
                "Corte de dama",
                "Corte para caballero",
                "Peinado",
                "Coloración",
                "Hidratación capilar",
                "Lavado y secado",
                "Maquillaje social",
                "Maquillaje de noche",
                "Diseño de cejas",
                "Laminado de cejas",
            ],
        ),
        (
            "glamour-nails",
            15,
            ["Manicura express", "Manicura en gel", "Pedicura clásica", "Pedicura spa"],
        ),
    ):
        tenant = db.scalar(select(Tenant).where(Tenant.slug == slug, Tenant.is_demo.is_(True)))
        if not tenant:
            continue
        tenant_id = tenant.id
        contract = subscription(db, tenant_id)
        version = db.get(PlanVersion, contract.version_id) if contract else None
        features = (
            set(version.features)
            if version
            else {"services", "specialists", "customers", "business_settings"}
        )
        branches = list(
            db.scalars(
                select(Branch.id)
                .where(Branch.tenant_id == tenant_id, Branch.active.is_(True))
                .order_by(Branch.is_primary.desc().nulls_last(), Branch.name)
            )
        )
        if not branches:
            continue

        references = {}
        for kind, name, code in (
            ("jobs", "Especialista", "JOB"),
            ("employee-types", "Operativo", "TYPE"),
            ("specialties", "Manicura", "SPEC"),
            ("customer-origins", "Demostración", "ORIGIN"),
            ("customer-tags", "Demo", "TAG"),
            ("resource-types", "Manicura", "RESOURCE"),
            ("absence-types", "Capacitación", "ABSENCE"),
        ):
            reference = db.scalar(
                select(m.Reference).where(
                    m.Reference.tenant_id == tenant_id,
                    m.Reference.kind == kind,
                    m.Reference.name_key == name.casefold(),
                )
            )
            if reference is None:
                reference = m.Reference(
                    tenant_id=tenant_id,
                    kind=kind,
                    code="DEMO-" + code,
                    name=name,
                    name_key=name.casefold(),
                    data={"description": "", "color": "#B784F5", "order": 0},
                )
                db.add(reference)
                db.flush()
            references[kind] = reference.id

        def add(model, schema, **values):
            query = select(model).where(model.tenant_id == tenant_id)
            if "code" in values:
                query = query.where(model.code == values["code"])
                if model is m.Resource:
                    query = query.where(model.branch_id == str(values["branch_id"]))
            else:
                query = query.where(model.name == values["name"])
            row = db.scalar(query)
            if row is None:
                row = set_fields(model(tenant_id=tenant_id), schema(**values))
                db.add(row)
                db.flush()
            return row

        if "customers" in features:
            for index in range(1, count + 1):
                customer = add(
                    m.Customer,
                    s.CustomerInput,
                    code=f"DEMO-C{index:02}",
                    name=f"Cliente de muestra {index:02}",
                    family_name="Cuenta ficticia",
                    branch_id=branches[(index - 1) % len(branches)],
                    email=f"demo-{slug}-{index}@example.com",
                    origin="Demostración",
                    tags=["Demo"],
                )
                if customer.data.get("origin") == "Demostración" and not customer.data.get(
                    "origin_id"
                ):
                    customer.data = {
                        **customer.data,
                        "origin_id": references["customer-origins"],
                        "tag_ids": [references["customer-tags"]],
                    }
        if "business_settings" in features:
            for index, branch in enumerate(branches):
                for resource in ("Manicura", "Pedicura"):
                    add(
                        m.Resource,
                        s.ResourceInput,
                        name=f"Estación de {resource}",
                        code=f"DEMO-{resource[:3].upper()}{index}",
                        branch_id=branch,
                        resource_type=resource,
                        resource_type_id=references["resource-types"]
                        if resource == "Manicura"
                        else None,
                        operational_status="MAINTENANCE"
                        if resource == "Pedicura" and index == 0
                        else "AVAILABLE",
                    )
                add(m.Policy, s.CategoryInput, name=f"branch:{branch}")
                policy = db.scalar(
                    select(m.Policy).where(
                        m.Policy.tenant_id == tenant_id, m.Policy.name == f"branch:{branch}"
                    )
                )
                if "shifts" not in policy.data:
                    policy.data = s.BranchHours(
                        shifts=[
                            {"weekday": day, "start": "09:00", "end": "18:00"} for day in range(6)
                        ]
                    ).model_dump(mode="json")
        services = []
        if "services" in features:
            categories = [
                add(m.Category, s.CategoryInput, name=name)
                for name in (
                    ["Uñas", "Cabello", "Maquillaje"]
                    if slug == "bella-studio"
                    else ["Manicura", "Pedicura"]
                )
            ]
            addon = add(
                m.Addon, s.AddonInput, name="Hidratación adicional", price_minor=1500, duration=10
            )
            materials = []
            if "consumables" in features:
                material = add(
                    m.Material,
                    s.MaterialInput,
                    name="Producto de aplicación",
                    code="DEMO-M01",
                    unit="ml",
                    cost_minor=75,
                )
                materials = [{"material_id": material.id, "quantity_milli": 3000}]
            for index, name in enumerate(names):
                group = (
                    (0 if index < 5 else 1 if index < 11 else 2)
                    if slug == "bella-studio"
                    else int(index >= 2)
                )
                services.append(
                    add(
                        m.Service,
                        s.ServiceInput,
                        code=f"DEMO-S{index + 1:02}",
                        name=name,
                        category_id=categories[group].id,
                        price_minor=6000 + index * 1000,
                        duration=30 + index % 4 * 15,
                        addon_ids=[addon.id],
                        variants=[
                            {
                                "code": "PLUS",
                                "name": "Extendido",
                                "duration": 75,
                                "price_minor": 12500,
                            }
                        ]
                        if index % 3 == 0
                        else [],
                        materials=materials,
                    )
                )
            add(
                m.Package,
                s.PackageInput,
                name="Cuidado en pareja",
                price_minor=16000,
                duration=85,
                items=[{"service_id": row.id} for row in services[:2]],
                branches=branches,
            )
        if "specialists" in features:
            for name, start, end, days in (
                ("Jornada completa", "09:00", "17:00", range(5)),
                ("Fin de semana", "10:00", "15:00", (5, 6)),
            ):
                add(
                    m.Policy,
                    s.ScheduleTemplate,
                    name=name,
                    shifts=[
                        {
                            "weekday": day,
                            "start": start,
                            "end": end,
                            "breaks": [{"start": "12:00", "end": "13:00"}],
                        }
                        for day in days
                    ],
                )
            for index in range(5 if slug == "bella-studio" else 2):
                branch = branches[index % len(branches)]
                now = datetime.now(UTC).replace(hour=15, minute=0, second=0, microsecond=0)
                add(
                    m.Employee,
                    s.EmployeeInput,
                    code=f"DEMO-E{index + 1}",
                    name=f"Especialista de muestra {index + 1}",
                    specialist=True,
                    branches=[branch],
                    primary_branch=branch,
                    position="Especialista",
                    job_id=references["jobs"],
                    employee_type_id=references["employee-types"],
                    specialty_ids=[references["specialties"]],
                    assignments=[
                        {"service_id": row.id, "branches": [branch]} for row in services[index::2]
                    ],
                    shifts=[
                        {
                            "weekday": day,
                            "start": "09:00",
                            "end": "17:00",
                            "branch_id": branch,
                            "breaks": [{"start": "13:00", "end": "14:00"}],
                        }
                        for day in range(5)
                    ],
                    absences=[
                        {
                            "start": now + timedelta(days=5),
                            "end": now + timedelta(days=5, hours=2),
                            "kind": "TRAINING",
                        }
                    ]
                    if index == 0
                    else [],
                )
        if "commissions" in features:
            add(m.Commission, s.CommissionInput, name="Regla de muestra", kind="GROSS", amount=1000)
