MODULES = {
    "services": "services",
    "employees": "specialists",
    "specialists": "specialists",
    "schedules": "specialists",
    "absences": "specialists",
    "customers": "customers",
    "resources": "business_settings",
    "media": "services",
    "gallery": "gallery",
    "commissions": "commissions",
    "branch_hours": "business_settings",
    "booking_settings": "business_settings",
}
ACTIONS = {
    "services": "view create update archive prices.manage categories.manage variants.manage addons.manage packages.manage materials.manage",
    "employees": "view manage",
    "specialists": "view manage",
    "schedules": "view manage",
    "absences": "manage",
    "customers": "view create update archive merge export notes.manage sensitive.view sensitive.manage consents.manage",
    "resources": "view manage",
    "media": "view upload manage delete",
    "gallery": "manage publish",
    "commissions": "rules.manage",
    "branch_hours": "manage",
    "booking_settings": "manage",
}
PERMISSIONS = {
    f"tenant.{area}.{action}": ("consumables" if action == "materials.manage" else MODULES[area])
    for area, actions in ACTIONS.items()
    for action in actions.split()
}
PERMISSIONS.update(
    {
        "tenant.operational_catalogs.view": "business_settings",
        "tenant.operational_catalogs.manage": "business_settings",
    }
)
POS_PERMISSIONS = {
    "pos": ("pos", "view products.manage payment_methods.manage settings.manage"),
    "sales": (
        "pos",
        "view create checkout discount discount.approve void refund export deposits.reconcile payments.confirm",
    ),
    "cash_register": (
        "cash_register",
        "view manage open close count movements.create transfer audit",
    ),
    "finance": ("advanced_finance", "view reports"),
    "expenses": ("advanced_finance", "manage"),
    "receivables": ("advanced_finance", "view manage collect"),
    "commissions": ("commissions", "view_own view_all manage settle"),
    "tips": ("pos", "manage settle"),
    "receipts": ("receipts", "view print reprint"),
    "financial_reports": ("basic_reports", "view"),
}
PERMISSIONS.update(
    {
        f"tenant.{area}.{action}": feature
        for area, (feature, actions) in POS_PERMISSIONS.items()
        for action in actions.split()
    }
)
PERMISSIONS["tenant.financial_reports.consolidated"] = "consolidated_reports"
PERMISSIONS["tenant.sales.approvals.review"] = "pos"
PERMISSIONS["tenant.sales.price.request"] = "pos"
PERMISSIONS["tenant.sales.price.approve"] = "pos"
PERMISSIONS["tenant.cash_register.difference.approve"] = "cash_register"
PERMISSIONS["tenant.finance.compensation.approve"] = "advanced_finance"
PERMISSIONS["tenant.financial_reports.export_advanced"] = "advanced_reports"
PERMISSIONS["tenant.appointment_reports.export_advanced"] = "advanced_reports"
PERMISSIONS["tenant.appointment_reports.consolidated"] = "consolidated_reports"
PERMISSIONS.update(
    {
        f"tenant.inventory.{action}": "inventory"
        for action in ("view configure open transfer count adjust fulfill reports").split()
    }
)
PERMISSIONS.update(
    {
        "tenant.inventory.suppliers": "suppliers",
        **{
            f"tenant.inventory.{action}": "purchases"
            for action in ("purchases", "approve", "receive")
        },
        "tenant.inventory.pay": "advanced_finance",
    }
)
PERMISSIONS["tenant.appointments.communications.view"] = "appointments"
PERMISSIONS["tenant.appointments.communications.resend"] = "appointments"
BOOKING_PERMISSIONS = {
    "calendar": "view view_all view_own manage",
    "appointments": (
        "view create update confirm reschedule cancel check_in start complete no_show "
        "history.view export deposits.view deposits.create deposits.confirm deposits.reject"
    ),
    "waitlist": "view manage",
    "appointment_notifications": "manage",
    "appointment_reports": "view",
}
PERMISSIONS.update(
    {
        f"tenant.{area}.{action}": "basic_reports"
        if area == "appointment_reports"
        else "appointments"
        for area, actions in BOOKING_PERMISSIONS.items()
        for action in actions.split()
    }
)
