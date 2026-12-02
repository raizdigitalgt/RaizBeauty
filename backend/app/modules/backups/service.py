import hashlib
import json
import sqlite3
from base64 import urlsafe_b64encode
from contextlib import closing
from datetime import timedelta
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID, uuid4
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile

from alembic.config import Config
from alembic.script import ScriptDirectory
from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException
from sqlalchemy import select

from app.core.config import ROOT, settings
from app.core.security import key
from app.database.base import utcnow
from app.modules.backups.models import BackupRecord
from app.modules.settings.models import PlatformSettings

MAX_SIZE = 128 * 1024 * 1024
FORMAT = "raiz-sqlite-v1"


def root():
    path = settings().backup_dir.expanduser().resolve()
    if path.is_relative_to(ROOT.parent.resolve()) and settings().environment != "testing":
        raise HTTPException(409, "Configura BACKUP_DIR fuera del repositorio.")
    return path


def path_for(identifier):
    return root() / (str(UUID(identifier)) + ".rbk")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def cipher():
    return Fernet(urlsafe_b64encode(key("backup-v1")))


def sqlite_source():
    url = settings().db_url()
    if url.get_backend_name() != "sqlite" or not url.database or url.database == ":memory:":
        raise HTTPException(409, "Los respaldos requieren una base SQLite persistente.")
    return Path(url.database).resolve()


def inspect_database(path):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        revision = db.execute("SELECT version_num FROM alembic_version").fetchall()
        if (
            len(revision) != 1
            or db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]
            or db.execute("PRAGMA foreign_key_check").fetchone()
        ):
            raise ValueError("Base no verificable")
        return revision[0][0]


def make_backup(db, actor=None):
    try:
        target = root()
        target.mkdir(mode=0o700, parents=True, exist_ok=True)
        with TemporaryDirectory(dir=target) as temp:
            snapshot = Path(temp) / "snapshot.sqlite3"
            with (
                closing(sqlite3.connect(sqlite_source().as_uri() + "?mode=ro", uri=True)) as source,
                closing(sqlite3.connect(snapshot)) as copy,
            ):
                source.backup(copy)
            if snapshot.stat().st_size > MAX_SIZE:
                raise HTTPException(409, "El respaldo supera el tamaño máximo configurado.")
            data = snapshot.read_bytes()
            revision = inspect_database(snapshot)
            manifest = {
                "format": FORMAT,
                "application": "Raíz Beauty",
                "revision": revision,
                "created_at": utcnow().isoformat(),
                "bytes": len(data),
                "sha256": sha(data),
            }
            archive = BytesIO()
            with ZipFile(archive, "w", ZIP_DEFLATED) as z:
                z.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False))
                z.writestr("database.sqlite3", data)
            payload = cipher().encrypt(archive.getvalue())
            identifier = str(uuid4())
            staged = Path(temp) / "sealed.rbk"
            staged.write_bytes(payload)
            staged.replace(path_for(identifier))
    except (OSError, sqlite3.Error, ValueError):
        raise HTTPException(503, "No se pudo crear un respaldo consistente.") from None
    row = BackupRecord(
        id=identifier, actor_id=actor, size=len(payload), sha256=sha(payload), revision=revision
    )
    db.add(row)
    db.flush()
    return row


def encrypted_payload(row):
    if row.deleted_at is not None:
        raise ValueError("Respaldo vencido")
    path = path_for(row.id)
    if path.is_symlink() or path.stat().st_size != row.size or row.size > 2 * MAX_SIZE:
        raise ValueError("Tamaño inválido")
    payload = path.read_bytes()
    if sha(payload) != row.sha256:
        raise ValueError("Hash inválido")
    return payload


def retention_boundary(db, now):
    config = db.scalar(select(PlatformSettings).where(PlatformSettings.key == "maintenance"))
    return now - timedelta(days=config.value.get("retention_days", 30) if config else 30)


def delete_expired(db, row, now):
    if row.deleted_at is not None or row.created_at > retention_boundary(db, now):
        raise HTTPException(409, "El respaldo todavía está dentro de su plazo de retención.")
    try:
        path_for(row.id).unlink(missing_ok=True)
    except OSError:
        raise HTTPException(503, "No se pudo eliminar el archivo de respaldo.") from None
    row.deleted_at = now


def restore_isolated(row, output=None):
    if output is not None:
        output = Path(output)
        if output.exists() or output.is_symlink():
            raise HTTPException(409, "Usa una carpeta nueva para la restauración aislada.")
    try:
        with ZipFile(BytesIO(cipher().decrypt(encrypted_payload(row)))) as z:
            if sorted(z.namelist()) != ["database.sqlite3", "manifest.json"]:
                raise ValueError("Archivos inválidos")
            if (
                z.getinfo("database.sqlite3").file_size > MAX_SIZE
                or z.getinfo("manifest.json").file_size > 4096
            ):
                raise ValueError("Tamaño inválido")
            manifest = json.loads(z.read("manifest.json"))
            data = z.read("database.sqlite3")
        current = ScriptDirectory.from_config(Config(str(ROOT / "alembic.ini"))).get_current_head()
        if (manifest["format"], manifest["bytes"], manifest["sha256"], manifest["revision"]) != (
            FORMAT,
            len(data),
            sha(data),
            row.revision,
        ) or row.revision != current:
            raise ValueError("Manifiesto incompatible")
        with TemporaryDirectory(dir=root()) as tmp:
            snapshot = Path(tmp) / "inspection.sqlite3"
            snapshot.write_bytes(data)
            if inspect_database(snapshot) != row.revision:
                raise ValueError("Migración incompatible")
        if output is not None:
            output.mkdir(mode=0o700)
            with (output / "restored.sqlite3").open("xb") as stream:
                stream.write(data)
        return manifest
    except (BadZipFile, InvalidToken, OSError, ValueError, KeyError, TypeError, sqlite3.Error):
        raise HTTPException(
            409, "El respaldo no pasó la verificación de integridad o compatibilidad."
        ) from None
