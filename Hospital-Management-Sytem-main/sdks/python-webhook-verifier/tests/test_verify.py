"""Tests for meridian_webhook_verifier."""
import asyncio
import hashlib
import hmac

import pytest

from meridian_webhook_verifier import (
    verify_signature, verify_signature_async, compute_signature, MeridianSignatureError
)


SECRET = "whsec_test_partner_secret_12345"
BODY = b'{"event":"patient.created","resource":{"resourceType":"Patient","id":"P1"}}'


def _expected(body: bytes) -> str:
    key = hashlib.sha256(SECRET.encode()).hexdigest().encode()
    return hmac.new(key, body, hashlib.sha256).hexdigest()


def test_compute_signature_matches_meridian_format():
    assert compute_signature(SECRET, BODY) == _expected(BODY)


def test_verify_accepts_valid_signature():
    sig = compute_signature(SECRET, BODY)
    assert verify_signature(SECRET, BODY, sig) is True


def test_verify_rejects_tampered_body():
    sig = compute_signature(SECRET, BODY)
    assert verify_signature(SECRET, BODY + b"x", sig) is False


def test_verify_rejects_wrong_secret():
    sig = compute_signature(SECRET, BODY)
    assert verify_signature("whsec_other", BODY, sig) is False


def test_verify_rejects_empty_signature():
    assert verify_signature(SECRET, BODY, "") is False
    assert verify_signature(SECRET, BODY, None) is False


def test_verify_rejects_malformed_signature():
    assert verify_signature(SECRET, BODY, "not-a-hex-digest") is False


def test_compute_with_string_body():
    assert compute_signature(SECRET, BODY.decode()) == compute_signature(SECRET, BODY)


def test_invalid_secret_raises():
    with pytest.raises(MeridianSignatureError):
        compute_signature("", BODY)


def test_async_wrapper():
    sig = compute_signature(SECRET, BODY)
    ok = asyncio.run(verify_signature_async(SECRET, BODY, sig))
    assert ok is True
