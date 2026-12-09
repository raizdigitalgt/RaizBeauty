from sqlalchemy import select

from app.modules.commercial.models import Feature, Plan, PlanVersion

# The catalog describes commercial availability independently of the router.
IMPLEMENTED = {
    "inventory",
    "purchases",
    "suppliers",
    "pos",
    "receipts",
    "cash_register",
    "advanced_finance",
    "appointments",
    "basic_reports",
    "advanced_reports",
    "consolidated_reports",
    "customers",
    "services",
    "specialists",
    "public_booking",
    "gallery",
    "consumables",
    "commissions",
    "dashboard",
    "multi_branch",
    "user_management",
    "business_settings",
    "priority_support",
    "advanced_branding",
}
BASIC = {
    "dashboard": "Dashboard",
    "appointments": "Agenda y citas",
    "customers": "Clientes y CRM",
    "services": "Catálogo de servicios",
    "specialists": "Especialistas",
    "public_booking": "Reservas públicas",
    "pos": "Punto de venta",
    "receipts": "Comprobantes internos",
    "cash_register": "Caja básica",
    "basic_reports": "Reportes básicos",
    "user_management": "Usuarios",
    "business_settings": "Configuración del negocio",
}
PRO = {
    "inventory": "Inventario",
    "purchases": "Compras",
    "suppliers": "Proveedores",
    "commissions": "Comisiones",
    "fel_invoicing": "Facturación FEL",
    "advanced_finance": "Finanzas avanzadas",
    "loyalty": "Fidelización",
    "promotions": "Promociones",
    "gallery": "Galería",
    "advanced_reports": "Reportes avanzados",
    "consumables": "Consumo de insumos",
}
ENTERPRISE = {
    "multi_branch": "Gestión multisucursal",
    "marketing": "Marketing avanzado",
    "consolidated_reports": "Reportes consolidados",
    "advanced_branding": "Personalización avanzada",
    "priority_support": "Soporte prioritario",
}


def seed_commercial(db):
    for item in db.scalars(select(Feature).where(Feature.code.in_(IMPLEMENTED))):
        item.implemented = True
    feature_keys = set(db.scalars(select(Feature.code)))
    for category, items in (
        ("Operación", BASIC),
        ("Administración", PRO),
        ("Crecimiento", ENTERPRISE),
    ):
        for code, name in items.items():
            if code not in feature_keys:
                db.add(
                    Feature(
                        code=code,
                        name=name,
                        description=name,
                        category=category,
                        implemented=code in IMPLEMENTED,
                        marketable=True,
                    )
                )
    plans = [
        ("BASICO", "Básico", 19900, 3, 1, BASIC, "#A99ABF"),
        ("PROFESIONAL", "Profesional", 34900, 10, 1, BASIC | PRO, "#B784F5"),
        ("EMPRESARIAL", "Empresarial", 59900, 25, 3, BASIC | PRO | ENTERPRISE, "#D4B5FF"),
    ]
    for index, (code, name, price, users, branches, features, color) in enumerate(plans):
        if db.scalar(select(Plan.id).where(Plan.code == code)):
            continue
        plan = Plan(
            code=code,
            name=name,
            description="",
            display_order=index,
            featured=index == 1,
            color=color,
            state="ACTIVE",
        )
        db.add(plan)
        db.flush()
        db.add(
            PlanVersion(
                plan_id=plan.id,
                number=1,
                currency="GTQ",
                prices_minor={"MONTHLY": price},
                limits={
                    "users": users,
                    "branches": branches,
                    "storage_mb": (500, 2048, 10240)[index],
                },
                features=sorted(features),
                trial_days=14,
                grace_days=5,
                support="PRIORITY" if index == 2 else "STANDARD",
            )
        )
