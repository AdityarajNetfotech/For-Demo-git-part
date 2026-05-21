"""Object storage + HMAC-signed download URL utilities."""
import os
import time
import hmac
import hashlib
import base64
import logging
import requests
from fastapi import HTTPException

from core import URL_SIGNING_KEY

logger = logging.getLogger("hms")

STORAGE_URL = "https://integrations.emergentagent.com/objstore/api/v1/storage"
APP_NAME = "hms-meridian"
_storage_key = None

def init_storage():
    global _storage_key
    if _storage_key:
        return _storage_key
    try:
        resp = requests.post(f"{STORAGE_URL}/init", json={"emergent_key": os.environ.get("EMERGENT_LLM_KEY")}, timeout=20)
        resp.raise_for_status()
        _storage_key = resp.json()["storage_key"]
        return _storage_key
    except Exception as e:
        logger.warning(f"Storage init failed: {e}")
        return None

def put_object(path: str, data: bytes, content_type: str) -> dict:
    global _storage_key
    key = init_storage()
    if not key:
        raise HTTPException(503, "Storage unavailable")
    r = requests.put(f"{STORAGE_URL}/objects/{path}", headers={"X-Storage-Key": key, "Content-Type": content_type}, data=data, timeout=120)
    if r.status_code == 403:
        _storage_key = None
        key = init_storage()
        r = requests.put(f"{STORAGE_URL}/objects/{path}", headers={"X-Storage-Key": key, "Content-Type": content_type}, data=data, timeout=120)
    r.raise_for_status()
    return r.json()

def get_object(path: str):
    global _storage_key
    key = init_storage()
    if not key:
        raise HTTPException(503, "Storage unavailable")
    r = requests.get(f"{STORAGE_URL}/objects/{path}", headers={"X-Storage-Key": key}, timeout=60)
    if r.status_code == 403:
        _storage_key = None
        key = init_storage()
        r = requests.get(f"{STORAGE_URL}/objects/{path}", headers={"X-Storage-Key": key}, timeout=60)
    r.raise_for_status()
    return r.content, r.headers.get("Content-Type", "application/octet-stream")

# ─── HMAC signed URLs (separate signing key, 5-minute TTL) ────────────────
SIGNED_URL_TTL_SECONDS = 300  # 5 min

def sign_attachment(att_id: str, user_id: str, ttl: int = SIGNED_URL_TTL_SECONDS) -> dict:
    """Generate {sig, exp, uid} for a short-lived signed download URL.
    Caller embeds these as query params on the public download endpoint."""
    exp = int(time.time()) + ttl
    payload = f"{att_id}|{user_id}|{exp}".encode()
    digest = hmac.new(URL_SIGNING_KEY.encode(), payload, hashlib.sha256).digest()
    sig = base64.urlsafe_b64encode(digest).decode().rstrip("=")
    return {"sig": sig, "exp": exp, "uid": user_id}

def verify_signature(att_id: str, user_id: str, exp: int, sig: str) -> bool:
    if exp < int(time.time()):
        return False
    payload = f"{att_id}|{user_id}|{exp}".encode()
    expected = hmac.new(URL_SIGNING_KEY.encode(), payload, hashlib.sha256).digest()
    expected_b64 = base64.urlsafe_b64encode(expected).decode().rstrip("=")
    return hmac.compare_digest(expected_b64, sig)
