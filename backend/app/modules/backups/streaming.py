from hashlib import file_digest
from os import urandom
from pathlib import Path
from shutil import disk_usage

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from app.core.security import key

MAGIC = b"RAIZ-RBK2\0"
BLOCK = 1024 * 1024
TAG_SIZE = 16


def digest_path(path: Path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def ensure_space(path, size):
    if disk_usage(path).free < size + 16 * BLOCK:
        raise ValueError("Espacio insuficiente")


def seal(source, target):
    nonce = urandom(12)
    header = MAGIC + nonce
    encryptor = Cipher(algorithms.AES(key("backup-v2")), modes.GCM(nonce)).encryptor()
    encryptor.authenticate_additional_data(header)
    with source.open("rb") as original, target.open("xb") as sealed:
        sealed.write(header)
        for chunk in iter(lambda: original.read(BLOCK), b""):
            sealed.write(encryptor.update(chunk))
        sealed.write(encryptor.finalize())
        sealed.write(encryptor.tag)


def open_sealed(source, target):
    with source.open("rb") as sealed:
        header = sealed.read(len(MAGIC) + 12)
        if not header.startswith(MAGIC) or len(header) != len(MAGIC) + 12:
            raise ValueError("Formato inválido")
        sealed.seek(-TAG_SIZE, 2)
        last = sealed.tell()
        tag = sealed.read(TAG_SIZE)
        if last <= len(header):
            raise ValueError("Archivo incompleto")
        sealed.seek(len(header))
        decryptor = Cipher(
            algorithms.AES(key("backup-v2")), modes.GCM(header[-12:], tag)
        ).decryptor()
        decryptor.authenticate_additional_data(header)
        with target.open("xb") as original:
            remaining = last - len(header)
            while remaining:
                chunk = sealed.read(min(remaining, BLOCK))
                if not chunk:
                    raise ValueError("Archivo incompleto")
                original.write(decryptor.update(chunk))
                remaining -= len(chunk)
            try:
                original.write(decryptor.finalize())
            except InvalidTag:
                raise ValueError("Etiqueta de autenticación inválida") from None
