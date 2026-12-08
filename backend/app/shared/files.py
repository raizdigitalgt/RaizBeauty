from base64 import b64decode
from binascii import Error as EncodingError
from uuid import UUID

from fastapi import HTTPException
from fastapi.responses import Response
from pydantic import Field
from sqlalchemy import ForeignKey, LargeBinary, String, func, select
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, Entity
from app.shared.api import Input, required

MAX_BYTES = 2 * 1024 * 1024
FORMATS = {
    "pdf": ("application/pdf", b"%PDF-"),
    "png": ("image/png", b"\x89PNG\r\n\x1a\n"),
    "jpg": ("image/jpeg", b"\xff\xd8\xff"),
    "webp": ("image/webp", b"RIFF"),
}


class Attachment(Input):
    name: str = Field(min_length=1, max_length=160)
    content: str = Field(max_length=(MAX_BYTES + 2) // 3 * 4)


class PrivateFile(Base, Entity):
    __tablename__ = "private_files"

    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), index=True)
    media_type: Mapped[str] = mapped_column(String(40))
    extension: Mapped[str] = mapped_column(String(5))
    content: Mapped[bytes] = mapped_column(LargeBinary)
    category: Mapped[str] = mapped_column(
        String(20), default="documents", server_default="documents"
    )


def storage_usage(db, tenant_id, limit_mb):
    statement = (
        select(PrivateFile.category, func.sum(func.length(PrivateFile.content)))
        .where(PrivateFile.tenant_id == tenant_id)
        .group_by(PrivateFile.category)
    )
    categories = dict(db.execute(statement).all())
    used = sum(categories.values())
    limit = None if limit_mb is None else limit_mb * 1024**2
    return {
        "used_bytes": used,
        "limit_bytes": limit,
        "available_bytes": None if limit is None else max(0, limit - used),
        "percent": None if limit is None else round(100 * used / limit, 2),
        "categories": categories,
    }


def tenant_storage(db, tenant_id):
    from app.modules.commercial.models import PlanVersion
    from app.modules.commercial.service import subscription

    contract = subscription(db, tenant_id)
    version = db.get(PlanVersion, contract.version_id) if contract else None
    return storage_usage(db, tenant_id, version.limits.get("storage_mb") if version else None)


def store_file(db, tenant_id, attachment, category="documents"):
    from app.modules.commercial.service import locked_tenant

    extension = attachment.name.rpartition(".")[2].lower()
    extension = "jpg" if extension == "jpeg" else extension
    try:
        content = b64decode(attachment.content, validate=True)
    except (EncodingError, ValueError):
        raise HTTPException(422, "El archivo no tiene una codificación válida.") from None
    if extension not in FORMATS or len(content) > MAX_BYTES:
        raise HTTPException(422, "Usa un PDF, PNG, JPEG o WebP de hasta 2 MB.")
    media, prefix = FORMATS[extension]
    suffix = {"pdf": b"%%EOF", "png": b"IEND\xaeB\x60\x82", "jpg": b"\xff\xd9"}.get(extension)
    valid = content.startswith(prefix) and (
        content.rstrip().endswith(suffix) if suffix else valid_webp(content)
    )
    if not valid:
        raise HTTPException(422, "El contenido del archivo no coincide con su tipo.")
    if category in {"logos", "images"} and extension == "pdf":
        raise HTTPException(422, "Usa una imagen PNG o JPEG.")
    locked_tenant(db, tenant_id)
    available = tenant_storage(db, tenant_id)["available_bytes"]
    if available is not None and len(content) > available:
        raise HTTPException(409, "El negocio alcanzó el límite de almacenamiento de su plan.")
    record = PrivateFile(
        tenant_id=tenant_id,
        media_type=media,
        extension=extension,
        content=content,
        category=category,
    )
    db.add(record)
    db.flush()
    return record.id


def valid_webp(content):
    if (
        len(content) < 20
        or content[8:12] != b"WEBP"
        or int.from_bytes(content[4:8], "little") != len(content) - 8
        or content[12:16] not in {b"VP8 ", b"VP8L", b"VP8X"}
    ):
        return False
    offset = 12
    chunks = set()
    while offset + 8 <= len(content):
        kind = content[offset : offset + 4]
        size = int.from_bytes(content[offset + 4 : offset + 8], "little")
        if size == 0 or (kind == b"VP8X" and size != 10):
            return False
        chunks.add(kind)
        offset += 8 + size + size % 2
    return offset == len(content) and bool(chunks & {b"VP8 ", b"VP8L", b"ANMF"})


def delete_file(db, tenant_id, identifier):
    row = required(
        db.scalar(
            select(PrivateFile).where(
                PrivateFile.tenant_id == tenant_id, PrivateFile.id == identifier
            )
        )
    )
    db.delete(row)
    db.flush()


def download_file(db, tenant_id, identifier):
    row = required(
        db.scalar(
            select(PrivateFile).where(
                PrivateFile.tenant_id == tenant_id, PrivateFile.id == identifier
            )
        )
    )
    return Response(
        row.content,
        media_type=row.media_type,
        headers={
            "Content-Disposition": f'attachment; filename="adjunto-{UUID(row.id)}.{row.extension}"',
            "Content-Security-Policy": "sandbox",
        },
    )
