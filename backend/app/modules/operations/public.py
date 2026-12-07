from datetime import datetime
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter
from fastapi.responses import Response
from sqlalchemy import select

from app.database.base import utcnow
from app.dependencies.access import DB
from app.modules.commercial.service import feature_view, subscription
from app.modules.operations import models as m
from app.modules.operations.router import branch_hours, policy, router
from app.modules.operations.service import (
    authorize,
    consent_active,
    offer_for,
    query_rows,
    record,
    weekly,
)
from app.modules.tenants.models import Branch, Tenant
from app.shared.api import required
from app.shared.files import PrivateFile, tenant_storage

public = APIRouter(prefix="/public/businesses", tags=["Catálogo público"])


def public_context(db, slug, key="public_booking"):
    tenant = required(
        db.scalar(
            select(Tenant).where(
                Tenant.slug == slug, Tenant.status == "ACTIVE", Tenant.is_demo.is_(False)
            )
        )
    )
    settings = policy(db, tenant.id, "booking")
    required(settings if settings and settings.data["public"] else None)
    contract = subscription(db, tenant.id)
    if contract:
        available = {item["code"] for item in feature_view(db, contract) if item["available"]}
        required(True if {"public_booking", key}.issubset(available) else None)
    return tenant, settings.data


def active_rows(db, tenant, model):
    return list(
        db.scalars(
            select(model)
            .where(model.tenant_id == tenant.id, model.state == "ACTIVE")
            .order_by(model.name)
        )
    )


def active_branches(db, tenant):
    return list(
        db.scalars(
            select(Branch)
            .where(Branch.tenant_id == tenant.id, Branch.active.is_(True))
            .order_by(Branch.name)
        )
    )


def asset_url(tenant, identifier):
    return f"/api/v1/public/businesses/{tenant.slug}/media/{identifier}"


def public_service_rows(db, tenant):
    categories = {row.id: row.name for row in active_rows(db, tenant, m.Category)}
    branches = active_branches(db, tenant)
    return [
        (row, categories[row.data["category_id"]], branches)
        for row in active_rows(db, tenant, m.Service)
        if row.data["public"]
        and row.data["category_id"] in categories
        and any(offer_for(row, b.id) is not None for b in branches)
    ]


@public.get("/{slug}/services")
def services(slug: str, db: DB):
    tenant, settings = public_context(db, slug)
    rows = []
    for row, category, branches in public_service_rows(db, tenant):
        data = row.data
        fixed = data["price_type"] in {"FIXED", "FROM"}
        offers = [
            {
                "branch_id": b.id,
                "name": b.name,
                "price_minor": (
                    offer.get("price_minor")
                    if offer.get("price_minor") is not None
                    else data["price_minor"]
                )
                if fixed
                else None,
                "duration": offer.get("duration") or data["duration"],
            }
            for b in branches
            if (offer := offer_for(row, b.id)) is not None
        ]
        rows.append(
            {
                "id": row.id,
                "name": row.name,
                "category": category,
                "summary": data["summary"],
                "price_type": data["price_type"],
                "price_minor": data["price_minor"] if fixed else None,
                "duration": data["duration"],
                "offers": offers,
                "images": [asset_url(tenant, key) for key in data["image_ids"]],
                "variants": [
                    {
                        "name": v["name"],
                        "description": v["description"],
                        "duration": v["duration"],
                        "price_minor": v["price_minor"] if fixed else None,
                    }
                    for v in data["variants"]
                    if v["state"] == "ACTIVE"
                ],
            }
        )
    return {
        "items": rows,
        "currency": tenant.currency,
        "description": settings["description"],
        "portal_text": settings["portal_text"],
    }


def public_staff(db, tenant):
    allowed = {b.id for b in active_branches(db, tenant)}
    return [
        row
        for row in active_rows(db, tenant, m.Employee)
        if row.data["specialist"]
        and row.data["public"]
        and allowed.intersection(row.data["branches"])
    ]


@public.get("/{slug}/specialists")
def specialists(slug: str, db: DB):
    tenant, _ = public_context(db, slug)
    return [
        {
            "id": row.id,
            "name": row.data["professional_name"] or row.name,
            "biography": row.data["biography"],
            "specialties": row.data["specialties"],
            "images": [asset_url(tenant, key) for key in row.data["image_ids"]],
        }
        for row in public_staff(db, tenant)
    ]


@public.get("/{slug}/branches")
def branches(slug: str, db: DB):
    tenant, _ = public_context(db, slug)
    rows = []
    for branch in active_branches(db, tenant):
        hours = branch_hours(db, tenant.id, branch.id)
        rows.append(
            {
                "id": branch.id,
                "name": branch.name,
                "address": branch.address,
                "phone": branch.phone,
                "email": branch.email,
                "timezone": branch.timezone,
                "directions": hours["directions"],
                "hours": [
                    {
                        key: shift[key]
                        for key in ("weekday", "start", "end", "valid_from", "valid_until")
                    }
                    for shift in hours["shifts"]
                ],
            }
        )
    return rows


def published_gallery(db, tenant):
    return [
        {
            "name": gallery.name,
            "items": [
                {
                    "title": item["title"],
                    "description": item["description"],
                    "featured": item["featured"],
                    "image": asset_url(tenant, item["media_id"]),
                }
                for item in gallery.data["items"]
                if publication_allowed(db, tenant, item["media_id"])
            ],
        }
        for gallery in active_rows(db, tenant, m.Gallery)
        if gallery.data["published"]
    ]


def publication_allowed(db, tenant, identifier):
    asset = db.scalar(
        select(m.MediaAsset).where(
            m.MediaAsset.tenant_id == tenant.id,
            m.MediaAsset.id == identifier,
            m.MediaAsset.state == "ACTIVE",
        )
    )
    if not asset:
        return False
    customer = asset.data["customer_id"]
    if not customer:
        return True
    owner = db.scalar(
        select(m.Customer).where(
            m.Customer.tenant_id == tenant.id,
            m.Customer.id == customer,
            m.Customer.state == "ACTIVE",
        )
    )
    return bool(
        owner
        and asset.data["purpose"] == "CUSTOMER_PHOTO"
        and consent_active(db, tenant.id, customer, "PRIVATE_PHOTO")
        and consent_active(db, tenant.id, customer, "PUBLIC_PHOTO")
    )


@public.get("/{slug}/gallery")
def gallery(slug: str, db: DB):
    tenant, _ = public_context(db, slug, "gallery")
    return published_gallery(db, tenant)


@public.get("/{slug}/media/{identifier}")
def public_media(slug: str, identifier: UUID, db: DB):
    tenant, _ = public_context(db, slug)
    key = str(identifier)
    public_service = any(
        key in row.data["image_ids"] for row, _, _ in public_service_rows(db, tenant)
    )
    public_employee = any(key in row.data["image_ids"] for row in public_staff(db, tenant))
    contract = subscription(db, tenant.id)
    gallery_available = not contract or any(
        item["code"] == "gallery" and item["available"] for item in feature_view(db, contract)
    )
    listed = gallery_available and any(
        item["media_id"] == key
        for row in active_rows(db, tenant, m.Gallery)
        if row.data["published"]
        for item in row.data["items"]
    )
    required(True if public_service or public_employee or listed else None)
    required(True if publication_allowed(db, tenant, key) else None)
    asset = record(db, tenant.id, m.MediaAsset, identifier, active=True)
    stored = db.get(PrivateFile, asset.file_id)
    return Response(
        stored.content,
        media_type=stored.media_type,
        headers={"Content-Security-Policy": "sandbox", "Cache-Control": "no-store"},
    )


@router.get("/operations/dashboard")
def dashboard(db: DB, ctx=authorize("dashboard.view")):
    contract = subscription(db, ctx.id)
    features = {item["code"] for item in feature_view(db, contract) if item["available"]}

    def rows(model, permission, feature):
        if "tenant." + permission not in ctx.permissions or (contract and feature not in features):
            return []
        return [item for item in query_rows(db, ctx, model) if item.state != "ARCHIVED"]

    clients = rows(m.Customer, "customers.view", "customers")
    services = rows(m.Service, "services.view", "services")
    categories = rows(m.Category, "services.view", "services")
    staff = [
        row for row in rows(m.Employee, "specialists.view", "specialists") if row.data["specialist"]
    ]
    resources = rows(m.Resource, "resources.view", "business_settings")
    now = utcnow()
    scheduled = []
    for worker in staff:
        if worker.state != "ACTIVE":
            continue
        for branch in ctx.branches:
            day = datetime.now(ZoneInfo(branch.timezone)).date()
            hours = weekly(
                [item for item in worker.data["shifts"] if item["branch_id"] == branch.id],
                day,
                branch.timezone,
            )
            if hours:
                scheduled.append(
                    {
                        "id": worker.id,
                        "name": worker.name,
                        "branch": branch.name,
                        "shifts": [{"start": start, "end": end} for start, end in hours],
                    }
                )
    return {
        "customers": len(clients),
        "new_customers": sum(
            (row.created_at.year, row.created_at.month) == (now.year, now.month) for row in clients
        ),
        "specialists": len(staff),
        "active_specialists": sum(row.state == "ACTIVE" for row in staff),
        "scheduled": scheduled,
        "services": sum(row.state == "ACTIVE" for row in services),
        "categories": sum(row.state == "ACTIVE" for row in categories),
        "resources": sum(row.state == "ACTIVE" for row in resources),
        "branches": len(ctx.branches),
        "storage": tenant_storage(db, ctx.id)["used_bytes"]
        if ctx.membership.all_branches
        else None,
        "recent_customers": [
            {"id": row.id, "name": row.name}
            for row in sorted(clients, key=lambda item: item.created_at, reverse=True)[:5]
        ],
    }
