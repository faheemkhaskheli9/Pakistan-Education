"""Encryption at rest for CNIC numbers and identity documents.

ENCRYPTION_KEYS holds one or more Fernet keys (comma separated). The first encrypts new data; the others
can still decrypt, so keys can be rotated with `manage.py encrypt_private_data`. ENCRYPTION_INDEX_KEY
makes a keyed hash of the CNIC so it can be searched and kept unique without storing it in plain text.
"""
import base64
import hashlib
import hmac
import re
from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from django.conf import settings
from django.db import models

TEXT_PREFIX = "enc1:"
FILE_MAGIC = b"TFAENC1\n"


def _derived_key(purpose):
    digest = hashlib.sha256(f"{purpose}:{settings.SECRET_KEY}".encode()).digest()
    return base64.urlsafe_b64encode(digest).decode()


@lru_cache(maxsize=4)
def _fernet(keys):
    return MultiFernet([Fernet(key.encode()) for key in keys])


def fernet():
    # The key derived from SECRET_KEY stays usable for decryption, so data saved before ENCRYPTION_KEYS was set
    # can still be read and moved to the new key with `manage.py encrypt_private_data`.
    keys = tuple(k.strip() for k in settings.ENCRYPTION_KEYS if k.strip())
    derived = _derived_key("encryption")
    return _fernet(keys + (derived,) if derived not in keys else keys)


def encrypt(data: bytes) -> bytes:
    return fernet().encrypt(data)


def decrypt(token: bytes) -> bytes:
    return fernet().decrypt(token)


def rotate(token: bytes) -> bytes:
    """Re-encrypt with the newest key."""
    return fernet().rotate(token)


def blind_index(value):
    """Keyed hash of a CNIC (digits only), for unique checks and exact search."""
    digits = re.sub(r"\D", "", value or "")
    if not digits:
        return None
    key = (settings.ENCRYPTION_INDEX_KEY or _derived_key("index")).encode()
    return hmac.new(key, digits.encode(), hashlib.sha256).hexdigest()


def encrypt_file_bytes(data: bytes) -> bytes:
    return FILE_MAGIC + encrypt(data)


def is_encrypted_file(data: bytes) -> bool:
    return data.startswith(FILE_MAGIC)


def decrypt_file_bytes(data: bytes) -> bytes:
    """Encrypted files start with FILE_MAGIC; files saved before encryption are returned unchanged."""
    return decrypt(data[len(FILE_MAGIC):]) if is_encrypted_file(data) else data


class EncryptedTextField(models.TextField):
    """Stored encrypted; read back as plain text. Cannot be filtered on: use a blind index field for lookups."""

    def from_db_value(self, value, expression, connection):
        return self.to_python(value)

    def to_python(self, value):
        if isinstance(value, str) and value.startswith(TEXT_PREFIX):
            try:
                return decrypt(value[len(TEXT_PREFIX):].encode()).decode()
            except InvalidToken:
                raise ValueError("Cannot decrypt a value: check ENCRYPTION_KEYS.") from None
        return value  # empty, or saved before encryption

    def get_prep_value(self, value):
        value = super().get_prep_value(value)
        if value in (None, "") or value.startswith(TEXT_PREFIX):
            return value
        return TEXT_PREFIX + encrypt(value.encode()).decode()
