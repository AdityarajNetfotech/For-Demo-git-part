"""Symmetric encryption util for sensitive credentials at rest.

Uses Fernet (AES128-CBC + HMAC-SHA256). Key derived from `ABDM_ENCRYPTION_KEY`
env var; if absent, derives a stable key from `JWT_SECRET` (so existing
deployments don't need a new env var to start working). The derivation is
PBKDF2-HMAC-SHA256 over a fixed app salt so the same secret always produces
the same key.

Encrypted values are stored as `enc::<urlsafe_b64>` so we can detect-and-skip
already-encrypted values on subsequent writes.
"""
import base64
import logging
import os

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

logger = logging.getLogger(__name__)

_PREFIX = "enc::"
_APP_SALT = b"meridian-hms/abdm/v1"  # static — only affects derived key, not Fernet's own entropy


def _derive_key(material: str) -> bytes:
    kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=_APP_SALT, iterations=200_000)
    return base64.urlsafe_b64encode(kdf.derive(material.encode()))


def _get_fernet() -> Fernet:
    raw = os.environ.get("ABDM_ENCRYPTION_KEY") or os.environ.get("JWT_SECRET")
    if not raw:
        # Last-resort fixed key so dev/sandbox still works. Real deployments must set env.
        raw = "meridian-dev-fallback-key"
        logger.warning("ABDM_ENCRYPTION_KEY/JWT_SECRET not set — using dev fallback. DO NOT use in production.")
    return Fernet(_derive_key(raw))


def encrypt(value: str | None) -> str | None:
    """Encrypt plaintext. Idempotent — already-encrypted values are returned as-is."""
    if value is None or value == "":
        return value
    if value.startswith(_PREFIX):
        return value
    token = _get_fernet().encrypt(value.encode()).decode()
    return _PREFIX + token


def decrypt(value: str | None) -> str | None:
    """Decrypt prefixed ciphertext. Plaintext (no prefix) passes through unchanged
    so legacy unencrypted values keep working until next write rotates them."""
    if not value or not isinstance(value, str):
        return value
    if not value.startswith(_PREFIX):
        return value
    try:
        return _get_fernet().decrypt(value[len(_PREFIX):].encode()).decode()
    except InvalidToken:
        logger.error("ABDM decrypt failed — wrong ABDM_ENCRYPTION_KEY or corrupted ciphertext")
        return None


def is_encrypted(value: str | None) -> bool:
    return isinstance(value, str) and value.startswith(_PREFIX)
