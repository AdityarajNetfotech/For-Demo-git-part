"""meridian-webhook-verifier — HMAC verification SDK for Meridian HMS webhooks."""
import hashlib
import hmac
import asyncio

__version__ = "1.0.0"
__all__ = [
    "verify_signature",
    "verify_signature_async",
    "compute_signature",
    "MeridianSignatureError",
]


class MeridianSignatureError(Exception):
    """Raised when a webhook signature cannot be verified."""


def _key_from_secret(secret: str) -> bytes:
    """Derive the HMAC key from the partner secret.

    Meridian signs the body with SHA-256(secret) as the HMAC key, so partners must
    pre-hash their secret the same way for the signature to match.
    """
    if not isinstance(secret, str) or not secret:
        raise MeridianSignatureError("secret must be a non-empty string")
    return hashlib.sha256(secret.encode("utf-8")).hexdigest().encode("utf-8")


def compute_signature(secret: str, body: bytes) -> str:
    """Compute the hex SHA-256 HMAC of `body` using `secret`."""
    if isinstance(body, str):
        body = body.encode("utf-8")
    return hmac.new(_key_from_secret(secret), body, hashlib.sha256).hexdigest()


def verify_signature(secret: str, body: bytes, received_sig: str) -> bool:
    """Verify a received `X-FHIR-Signature` header against the request body.

    Uses `hmac.compare_digest` for constant-time comparison so this method is
    safe against timing attacks.

    Returns True iff the signature is valid; never raises on bad input — returns
    False instead so callers can map to a single 401 response.
    """
    if not received_sig or not isinstance(received_sig, str):
        return False
    try:
        expected = compute_signature(secret, body)
    except MeridianSignatureError:
        return False
    return hmac.compare_digest(expected, received_sig)


async def verify_signature_async(secret: str, body: bytes, received_sig: str) -> bool:
    """Awaitable wrapper around `verify_signature` for ASGI frameworks."""
    return await asyncio.get_event_loop().run_in_executor(
        None, verify_signature, secret, body, received_sig
    )
