import warnings
from base64 import b64decode, b64encode
from binascii import Error
from hashlib import sha256
from io import BytesIO
from uuid import UUID

from fastapi import HTTPException, Request
from fastapi.responses import Response
from PIL import Image, ImageOps, UnidentifiedImageError

from app.dependencies.access import DB
from app.modules.audit.service import audit
from app.modules.operations import models as m
from app.modules.operations import schemas as s
from app.modules.operations.router import CRUD, Pagination, router, update_fields
from app.modules.operations.service import (
    all_branches,
    authorize,
    consent_active,
    distinct,
    page_rows,
    persist,
    record,
    require,
    validate_media,
    view,
)
from app.shared.files import Attachment, PrivateFile, delete_file, download_file, store_file

CRUD(
    "media/folders", m.MediaFolder, s.CategoryInput, "media.view", "media.manage", tenant_wide=True
)


def optimized(attachment):
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(b64decode(attachment.content, validate=True))) as source:
                expected = {
                    "png": "PNG",
                    "jpg": "JPEG",
                    "jpeg": "JPEG",
                    "webp": "WEBP",
                    "avif": "AVIF",
                }
                extension = attachment.name.rpartition(".")[2].lower()
                if (
                    expected.get(extension) != source.format
                    or max(source.size) > 6000
                    or source.width * source.height > 16_000_000
                    or getattr(source, "is_animated", False)
                ):
                    raise ValueError("Formato o dimensiones")
                output = BytesIO()
                image = ImageOps.exif_transpose(source).convert(
                    "RGBA" if source.mode in {"RGBA", "LA", "P"} else "RGB"
                )
                image.thumbnail((1600, 1600))
                # A new image preserves pixels and strips EXIF, XMP and ICC metadata.
                clean = Image.new(image.mode, image.size)
                clean.paste(image)
                clean.save(
                    output,
                    format="PNG" if clean.mode == "RGBA" else "JPEG",
                    optimize=True,
                    quality=88,
                )
                return Attachment(
                    name="imagen." + ("png" if clean.mode == "RGBA" else "jpg"),
                    content=b64encode(output.getvalue()).decode(),
                )
    except (
        Error,
        UnidentifiedImageError,
        OSError,
        ValueError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
    ):
        raise HTTPException(
            422, "Usa una imagen estática válida JPG, PNG, WebP o AVIF de dimensiones permitidas."
        ) from None


def usage_by_media(db, ctx, identifier):
    refs = []
    for model, field, many in [
        (m.Category, "image_id", False),
        (m.Service, "image_ids", True),
        (m.Package, "image_id", False),
        (m.Employee, "image_ids", True),
        (m.Resource, "image_id", False),
    ]:
        for entry in db.scalars(ctx.query(model)):
            value = entry.data.get(field)
            if (identifier in (value or [])) if many else (value == identifier):
                refs.append({"type": model.__tablename__, "id": entry.id, "name": entry.name})
    for gallery in db.scalars(ctx.query(m.Gallery)):
        if any(item["media_id"] == identifier for item in gallery.data["items"]):
            refs.append({"type": "galleries", "id": gallery.id, "name": gallery.name})
    return refs


def guard_asset(db, ctx, asset):
    owner = asset.data.get("customer_id")
    if owner:
        require(db, ctx, "customers.view")
        record(db, ctx.id, m.Customer, owner, ctx)
    return asset


@router.get("/media")
def media_index(
    db: DB,
    page: Pagination,
    q: str = "",
    folder_id: UUID | None = None,
    customer_id: UUID | None = None,
    ctx=authorize("media.view"),
):
    if customer_id:
        require(db, ctx, "customers.view")
        record(db, ctx.id, m.Customer, customer_id, ctx)
    else:
        all_branches(ctx)
    private_photo = bool(customer_id and consent_active(db, ctx.id, customer_id, "PRIVATE_PHOTO"))
    private_document = bool(
        customer_id
        and "tenant.customers.sensitive.view" in ctx.permissions
        and consent_active(db, ctx.id, customer_id, "OPTIONAL_DATA")
    )
    purposes = {"COMMERCIAL"} if not customer_id else set()
    if private_photo:
        purposes.add("CUSTOMER_PHOTO")
    if private_document:
        purposes.add("CUSTOMER_DOCUMENT")
    query = ctx.query(m.MediaAsset).order_by(m.MediaAsset.created_at.desc())
    rows = [
        item
        for item in db.scalars(query)
        if item.data["purpose"] in purposes
        and item.data["customer_id"] == (str(customer_id) if customer_id else None)
        and (not folder_id or item.data.get("folder_id") == str(folder_id))
        and (not q or q.casefold() in item.name.casefold())
    ]
    return page_rows(rows, page, lambda row: view(row, omit=("hash", "file_id")))


@router.post("/media/upload", status_code=201)
def upload(body: s.Upload, db: DB, request: Request, ctx=authorize("media.upload")):
    private = body.purpose != "COMMERCIAL"
    if private != bool(body.customer_id):
        raise HTTPException(422, "Selecciona el expediente para un archivo privado.")
    if private:
        require(db, ctx, "customers.update")
        if body.purpose == "CUSTOMER_DOCUMENT":
            require(db, ctx, "customers.sensitive.manage")
        record(db, ctx.id, m.Customer, body.customer_id, ctx, active=True)
        permission = "PRIVATE_PHOTO" if body.purpose == "CUSTOMER_PHOTO" else "OPTIONAL_DATA"
        if not consent_active(db, ctx.id, body.customer_id, permission):
            raise HTTPException(409, "El expediente requiere consentimiento vigente.")
    else:
        all_branches(ctx)
    if body.folder_id:
        record(db, ctx.id, m.MediaFolder, body.folder_id, active=True)
    attachment = body.file if body.purpose == "CUSTOMER_DOCUMENT" else optimized(body.file)
    fingerprint = sha256(attachment.content.encode()).hexdigest()
    data = body.model_dump(mode="json", exclude={"file", "state", "name"})
    existing = next(
        (
            row
            for row in db.scalars(ctx.query(m.MediaAsset))
            if row.data["hash"] == fingerprint
            and row.data["customer_id"] == data["customer_id"]
            and row.data["purpose"] == body.purpose
        ),
        None,
    )
    if existing:
        return view(existing, omit=("hash", "file_id"))
    file_id = store_file(
        db, ctx.id, attachment, "documents" if body.purpose == "CUSTOMER_DOCUMENT" else "images"
    )
    size = len(db.get(PrivateFile, file_id).content)
    asset = m.MediaAsset(
        tenant_id=ctx.id,
        name=body.name,
        state="ACTIVE",
        file_id=file_id,
        data={**data, "hash": fingerprint, "size": size},
    )
    return view(
        persist(db, ctx, request, asset, "operations.media_uploaded"), omit=("hash", "file_id")
    )


@router.patch("/media/{identifier:uuid}")
def edit_media(
    identifier: UUID, body: s.MediaInfo, db: DB, request: Request, ctx=authorize("media.manage")
):
    all_branches(ctx)
    asset = guard_asset(db, ctx, record(db, ctx.id, m.MediaAsset, identifier))
    if body.folder_id:
        record(db, ctx.id, m.MediaFolder, body.folder_id, active=True)
    asset.name, asset.state = body.name, body.state
    asset.data = {**asset.data, **body.model_dump(mode="json", exclude={"name", "state"})}
    return view(
        persist(db, ctx, request, asset, "operations.media_updated"), omit=("hash", "file_id")
    )


@router.get("/media/{identifier:uuid}/usages")
def media_usage(identifier: UUID, db: DB, ctx=authorize("media.view")):
    all_branches(ctx)
    guard_asset(db, ctx, record(db, ctx.id, m.MediaAsset, identifier))
    return usage_by_media(db, ctx, str(identifier))


@router.get("/media/{identifier:uuid}/file")
def media_file(identifier: UUID, db: DB, ctx=authorize("media.view")):
    asset = guard_asset(db, ctx, record(db, ctx.id, m.MediaAsset, identifier, active=True))
    if not asset.data["customer_id"]:
        all_branches(ctx)
    if asset.data["purpose"] == "CUSTOMER_DOCUMENT":
        require(db, ctx, "customers.sensitive.view")
        if not consent_active(db, ctx.id, asset.data["customer_id"], "OPTIONAL_DATA"):
            raise HTTPException(404, "Archivo no disponible.")
        return download_file(db, ctx.id, asset.file_id)
    if asset.data["purpose"] == "CUSTOMER_PHOTO" and not consent_active(
        db, ctx.id, asset.data["customer_id"], "PRIVATE_PHOTO"
    ):
        raise HTTPException(404, "Archivo no disponible.")
    row = db.get(PrivateFile, asset.file_id)
    return Response(
        row.content, media_type=row.media_type, headers={"Content-Security-Policy": "sandbox"}
    )


@router.delete("/media/{identifier:uuid}")
def remove_media(identifier: UUID, db: DB, request: Request, ctx=authorize("media.delete")):
    all_branches(ctx)
    row = guard_asset(db, ctx, record(db, ctx.id, m.MediaAsset, identifier))
    if usage_by_media(db, ctx, row.id):
        raise HTTPException(409, "Retira las referencias antes de eliminar el archivo.")
    file_id = row.file_id
    audit(
        db, request, "operations.media_deleted", "media_assets", record=row.id, **ctx.audit_kwargs()
    )
    db.delete(row)
    db.flush()
    delete_file(db, ctx.id, file_id)
    db.commit()
    return {"removed": True}


def validate_gallery(db, ctx, body):
    distinct([item.media_id for item in body.items])
    if body.published:
        require(db, ctx, "gallery.publish")
    for item in body.items:
        asset = validate_media(db, ctx.id, item.media_id, commercial=False)
        if asset.data["customer_id"]:
            require(db, ctx, "customers.consents.manage")
            record(db, ctx.id, m.Customer, asset.data["customer_id"], ctx, active=True)
        if asset.data["purpose"] == "CUSTOMER_DOCUMENT" or (
            asset.data["customer_id"]
            and not consent_active(db, ctx.id, asset.data["customer_id"], "PUBLIC_PHOTO")
        ):
            raise HTTPException(
                409, "La fotografía requiere autorización vigente para publicación."
            )
        if item.service_id:
            record(db, ctx.id, m.Service, item.service_id, ctx)
        if item.employee_id:
            record(db, ctx.id, m.Employee, item.employee_id, ctx)


@router.get("/galleries")
def galleries(db: DB, page: Pagination, ctx=authorize("gallery.manage")):
    all_branches(ctx)
    return page_rows(list(db.scalars(ctx.query(m.Gallery).order_by(m.Gallery.name))), page)


@router.post("/galleries", status_code=201)
def create_gallery(body: s.GalleryInput, db: DB, request: Request, ctx=authorize("gallery.manage")):
    all_branches(ctx)
    validate_gallery(db, ctx, body)
    row = m.Gallery(
        tenant_id=ctx.id,
        name=body.name,
        state=body.state,
        data=body.model_dump(mode="json", exclude={"name", "state"}),
    )
    return view(persist(db, ctx, request, row, "operations.gallery_created"))


@router.patch("/galleries/{identifier}")
def edit_gallery(
    identifier: UUID,
    body: s.GalleryInput,
    db: DB,
    request: Request,
    ctx=authorize("gallery.manage"),
):
    all_branches(ctx)
    row = record(db, ctx.id, m.Gallery, identifier, ctx)
    validate_gallery(db, ctx, body)
    return update_fields(db, ctx, request, row, s.GalleryInput, body.model_dump(mode="json"))
