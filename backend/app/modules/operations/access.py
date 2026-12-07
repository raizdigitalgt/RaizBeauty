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
PERMISSIONS["tenant.appointment_reports.export_advanced"] = "advanced_reports"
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
