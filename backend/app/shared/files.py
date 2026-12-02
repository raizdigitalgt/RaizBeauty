from base64 import b64decode
from binascii import Error as EncodingError
from uuid import UUID

from fastapi import HTTPException
from fastapi.responses import Response
from pydantic import Field
from sqlalchemy import ForeignKey, LargeBinary, String, select
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, Entity
from app.shared.api import Input, required

MAX_BYTES = 2 * 1024 * 1024
FORMATS = {
    "pdf": ("application/pdf", b"%PDF-"),
    "png": ("image/png", b"\x89PNG\r\n\x1a\n"),
    "jpg": ("image/jpeg", b"\xff\xd8\xff"),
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


def store_file(db, tenant_id, attachment):
    extension = attachment.name.rpartition(".")[2].lower()
    extension = "jpg" if extension == "jpeg" else extension
    try:
        content = b64decode(attachment.content, validate=True)
    except (EncodingError, ValueError):
        raise HTTPException(422, "El archivo no tiene una codificación válida.") from None
    if extension not in FORMATS or len(content) > MAX_BYTES:
        raise HTTPException(422, "Usa un PDF, PNG o JPEG de hasta 2 MB.")
    media, prefix = FORMATS[extension]
    suffix = {"pdf": b"%%EOF", "png": b"IEND\xaeB\x60\x82", "jpg": b"\xff\xd9"}[extension]
    if not content.startswith(prefix) or not content.rstrip().endswith(suffix):
        raise HTTPException(422, "El contenido del archivo no coincide con su tipo.")
    record = PrivateFile(
        tenant_id=tenant_id, media_type=media, extension=extension, content=content
    )
    db.add(record)
    db.flush()
    return record.id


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
