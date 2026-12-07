import json
import sqlite3
from base64 import urlsafe_b64encode
from contextlib import closing
from datetime import timedelta
from io import BytesIO
from pathlib import Path
from shutil import copyfileobj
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
from app.modules.backups.streaming import BLOCK, MAGIC, digest_path, ensure_space, open_sealed, seal
from app.modules.settings.models import PlatformSettings

LEGACY_SIZE = 128 * BLOCK
LEGACY_FORMAT = "raiz-sqlite-v1"
FORMAT = "raiz-sqlite-v2"


def limit():
    return settings().backup_limit_mib * BLOCK


def root():
    path = settings().backup_dir.expanduser().resolve()
    if path.is_relative_to(ROOT.parent.resolve()) and settings().environment != "testing":
        raise HTTPException(409, "Configura BACKUP_DIR fuera del repositorio.")
    return path


def path_for(identifier):
    return root() / (str(UUID(identifier)) + ".rbk")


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
    identifier = str(uuid4())
    target = root()
    try:
        target.mkdir(mode=0o700, parents=True, exist_ok=True)
        with TemporaryDirectory(dir=target) as temp:
            scratch = Path(temp)
            snapshot = scratch / "snapshot.sqlite3"
            with closing(
                sqlite3.connect(sqlite_source().as_uri() + "?mode=ro", uri=True)
            ) as source:
                expected = (
                    source.execute("PRAGMA page_count").fetchone()[0]
                    * source.execute("PRAGMA page_size").fetchone()[0]
                )
                if expected > limit():
                    raise ValueError("La base supera el límite")
                ensure_space(target, 3 * expected)
                with closing(sqlite3.connect(snapshot)) as copy:
                    source.backup(copy, pages=256)
            size = snapshot.stat().st_size
            if size > limit():
                raise ValueError("La base supera el límite")
            ensure_space(target, 2 * size)
            revision = inspect_database(snapshot)
            manifest = {
                "format": FORMAT,
                "application": "Raíz Beauty",
                "revision": revision,
                "created_at": utcnow().isoformat(),
                "bytes": size,
                "sha256": digest_path(snapshot),
            }
            archive = scratch / "snapshot.zip"
            with ZipFile(archive, "w", ZIP_DEFLATED, allowZip64=True) as package:
                package.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False))
                package.write(snapshot, "database.sqlite3")
            staged = scratch / "sealed.rbk"
            seal(archive, staged)
            final = path_for(identifier)
            staged.replace(final)
            row = BackupRecord(
                id=identifier,
                actor_id=actor,
                size=final.stat().st_size,
                sha256=digest_path(final),
                revision=revision,
            )
    except (OSError, sqlite3.Error, ValueError):
        path_for(identifier).unlink(missing_ok=True)
        raise HTTPException(
            503, "No se pudo crear el respaldo. Revisa el tamaño y el espacio disponible."
        ) from None
    db.add(row)
    db.flush()
    return row


def encrypted_path(row):
    if row.deleted_at is not None:
        raise ValueError("Respaldo vencido")
    path = path_for(row.id)
    if path.is_symlink() or path.stat().st_size != row.size or row.size > 2 * limit():
        raise ValueError("Tamaño inválido")
    if digest_path(path) != row.sha256:
        raise ValueError("Hash inválido")
    return path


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


def read_archive(source, scratch):
    with source.open("rb") as stream:
        version = stream.read(len(MAGIC))
    if version == MAGIC:
        archive = scratch / "opened.zip"
        ensure_space(scratch, source.stat().st_size)
        open_sealed(source, archive)
        return archive, FORMAT, limit()
    if source.stat().st_size > 2 * LEGACY_SIZE:
        raise ValueError("Formato anterior demasiado grande")
    return (
        BytesIO(Fernet(urlsafe_b64encode(key("backup-v1"))).decrypt(source.read_bytes())),
        LEGACY_FORMAT,
        LEGACY_SIZE,
    )


def restore_isolated(row, output=None):
    if output is not None:
        output = Path(output)
        if output.exists() or output.is_symlink():
            raise HTTPException(409, "Usa una carpeta nueva para la restauración aislada.")
    try:
        with TemporaryDirectory(dir=root()) as tmp:
            scratch = Path(tmp)
            archive, version, bound = read_archive(encrypted_path(row), scratch)
            snapshot = scratch / "inspection.sqlite3"
            with ZipFile(archive) as package:
                if sorted(package.namelist()) != ["database.sqlite3", "manifest.json"]:
                    raise ValueError("Archivos inválidos")
                size = package.getinfo("database.sqlite3").file_size
                if size > bound or package.getinfo("manifest.json").file_size > 4096:
                    raise ValueError("Tamaño inválido")
                ensure_space(scratch, size)
                manifest = json.loads(package.read("manifest.json"))
                with package.open("database.sqlite3") as source, snapshot.open("xb") as destination:
                    copyfileobj(source, destination, BLOCK)
            history = ScriptDirectory.from_config(Config(str(ROOT / "alembic.ini")))
            known = {revision.revision for revision in history.walk_revisions()}
            if (
                (manifest["format"], manifest["bytes"], manifest["sha256"], manifest["revision"])
                != (version, size, digest_path(snapshot), row.revision)
                or row.revision not in known
                or inspect_database(snapshot) != row.revision
            ):
                raise ValueError("Manifiesto incompatible")
            if output is not None:
                ensure_space(output.parent, size)
                output.mkdir(mode=0o700)
                restored = output / "restored.sqlite3"
                try:
                    with snapshot.open("rb") as source, restored.open("xb") as destination:
                        copyfileobj(source, destination, BLOCK)
                except OSError:
                    restored.unlink(missing_ok=True)
                    output.rmdir()
                    raise
        return manifest
    except (BadZipFile, InvalidToken, OSError, ValueError, KeyError, TypeError, sqlite3.Error):
        raise HTTPException(
            409, "El respaldo no pasó la verificación de integridad o compatibilidad."
        ) from None
