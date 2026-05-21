"""Multi-tenant OIDC SSO — per-hospital IdP config, JIT user provisioning, JWT bridge.

Each hospital tenant configures its own OpenID Provider (Okta, Azure AD/Entra, Google
Workspace, Auth0, generic OIDC, Keycloak). When a hospital staff member signs in with
their work email, we look up the hospital by email domain, redirect them through the
configured OP, mint our normal JWT on success, and JIT-provision the user mapped to a
hospital role from IdP claims.

State storage: MongoDB `sso_state` collection with TTL index (10 min). No Redis required.
"""
import base64
import hashlib
import os
import secrets
from datetime import datetime, timezone, timedelta
from typing import List, Optional, Dict

import httpx
from authlib.jose import jwt as authlib_jwt
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

from core import (
    db, get_current_user, require_roles, write_audit, get_client_ip,
    create_access_token, logger,
)

router = APIRouter()

FRONTEND_BASE = os.environ.get("FRONTEND_BASE_URL", "")
SSO_STATE_TTL_SECONDS = 600   # 10 min for state token
SSO_CODE_TTL_SECONDS = 120    # 2 min for one-time exchange code

DEFAULT_ROLE = "doctor"        # fallback when no claim matches
ALLOWED_ROLES = {
    "super_admin", "hospital_admin", "doctor", "nurse", "patient",
    "receptionist", "pharmacist", "insurance", "labtech", "compliance_officer",
}


# ───────── Models ─────────
class OIDCConfigIn(BaseModel):
    hospital_id: str
    issuer: str                              # e.g. https://login.microsoftonline.com/{tenant}/v2.0
    discovery_url: str                       # issuer/.well-known/openid-configuration
    client_id: str
    client_secret: str
    scopes: List[str] = Field(default_factory=lambda: ["openid", "email", "profile"])
    allowed_email_domains: List[str]         # e.g. ["aurora-hospital.com"]
    role_claim_path: Optional[str] = "groups"
    role_mapping: Dict[str, str] = Field(default_factory=dict)  # claim value → HMS role


class SSOAvailabilityIn(BaseModel):
    email: str


# ───────── helpers ─────────
def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _make_pkce_pair():
    verifier = _b64url(secrets.token_bytes(32))
    challenge = _b64url(hashlib.sha256(verifier.encode()).digest())
    return verifier, challenge


def _email_domain(email: str) -> Optional[str]:
    if not email or "@" not in email:
        return None
    return email.split("@", 1)[1].lower().strip()


def _navigate_claim(claims: dict, path: str):
    """Resolve dotted-path access into nested dicts (e.g. 'realm_access.roles')."""
    cur = claims
    for part in (path or "").split("."):
        if not part:
            continue
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return None
    return cur


def _resolve_role(claims: dict, cfg: dict) -> str:
    """Extract HMS role from IdP claims using the per-hospital mapping."""
    val = _navigate_claim(claims, cfg.get("role_claim_path") or "")
    mapping = cfg.get("role_mapping") or {}
    if isinstance(val, list):
        for v in val:
            mapped = mapping.get(str(v))
            if mapped in ALLOWED_ROLES:
                return mapped
    elif val:
        mapped = mapping.get(str(val))
        if mapped in ALLOWED_ROLES:
            return mapped
    return DEFAULT_ROLE


async def _ensure_indexes():
    """Lazy index creation. Idempotent."""
    try:
        await db.sso_configs.create_index("hospital_id", unique=True)
        await db.sso_configs.create_index("allowed_email_domains")
        # TTL index — auto-evict expired state tokens
        await db.sso_state.create_index("expires_at", expireAfterSeconds=0)
        await db.sso_state.create_index("state", unique=True)
        await db.sso_codes.create_index("expires_at", expireAfterSeconds=0)
        await db.sso_codes.create_index("code", unique=True)
    except Exception as e:
        logger.warning(f"sso indexes (already exist?): {e}")


async def _fetch_discovery(url: str) -> dict:
    async with httpx.AsyncClient(timeout=10.0) as cli:
        r = await cli.get(url)
        r.raise_for_status()
        return r.json()


async def _fetch_jwks(url: str) -> dict:
    async with httpx.AsyncClient(timeout=10.0) as cli:
        r = await cli.get(url)
        r.raise_for_status()
        return r.json()


# ───────── Admin: per-hospital config CRUD ─────────
@router.post("/sso/configs")
async def create_or_update_sso_config(
    body: OIDCConfigIn, request: Request,
    user=Depends(require_roles("super_admin", "hospital_admin")),
):
    await _ensure_indexes()
    if user.get("role") == "hospital_admin" and user.get("hospital_id") != body.hospital_id:
        raise HTTPException(403, "Hospital admins can only configure their own hospital")
    rec = body.model_dump()
    rec["allowed_email_domains"] = [d.lower().strip() for d in rec["allowed_email_domains"] if d.strip()]
    rec["enabled"] = True
    rec["updated_at"] = datetime.now(timezone.utc).isoformat()
    rec["updated_by"] = user["username"]
    await db.sso_configs.update_one(
        {"hospital_id": body.hospital_id}, {"$set": rec, "$setOnInsert": {"created_at": rec["updated_at"]}}, upsert=True,
    )
    await write_audit(user["username"], "SSO_CONFIG_UPSERT", target=body.hospital_id, ip=get_client_ip(request))
    return {"ok": True, "hospital_id": body.hospital_id}


@router.get("/sso/configs")
async def list_sso_configs(user=Depends(require_roles("super_admin", "hospital_admin"))):
    cfgs = await db.sso_configs.find({}, {"_id": 0, "client_secret": 0}).to_list(50)
    if user.get("role") == "hospital_admin":
        cfgs = [c for c in cfgs if c.get("hospital_id") == user.get("hospital_id")]
    return cfgs


@router.delete("/sso/configs/{hospital_id}")
async def delete_sso_config(hospital_id: str, request: Request, user=Depends(require_roles("super_admin", "hospital_admin"))):
    if user.get("role") == "hospital_admin" and user.get("hospital_id") != hospital_id:
        raise HTTPException(403, "Hospital admins can only delete their own SSO config")
    res = await db.sso_configs.delete_one({"hospital_id": hospital_id})
    if res.deleted_count == 0:
        raise HTTPException(404, "Config not found")
    await write_audit(user["username"], "SSO_CONFIG_DELETE", target=hospital_id, ip=get_client_ip(request))
    return {"ok": True}


class SSOTestIn(BaseModel):
    discovery_url: str
    client_id: Optional[str] = None


@router.post("/sso/configs/test")
async def test_sso_config(body: SSOTestIn, request: Request, user=Depends(require_roles("super_admin", "hospital_admin"))):
    """Pre-flight test before saving an SSO config:
      1. Fetches the OIDC discovery document.
      2. Confirms it has authorization_endpoint, token_endpoint, jwks_uri.
      3. Tries to fetch JWKS to confirm the IdP is fully reachable.
      4. (best-effort) Hits the authorization_endpoint with response_type=code to detect
         whether the IdP recognises the client_id. We don't follow redirects — we look at
         the response code: 302 with `error=invalid_client` clearly means the client_id is wrong;
         302 to a login page (no error) means recognized.

    Returns a structured report the UI can render inline.
    """
    report = {
        "discovery": {"ok": False, "error": None},
        "endpoints": {"authorization": None, "token": None, "jwks": None},
        "jwks": {"ok": False, "key_count": 0, "error": None},
        "client": {"ok": None, "error": None},  # None = not tested
    }
    # 1. Discovery
    try:
        async with httpx.AsyncClient(timeout=8.0) as cli:
            r = await cli.get(body.discovery_url)
            r.raise_for_status()
            disc = r.json()
        report["discovery"]["ok"] = True
        report["endpoints"]["authorization"] = disc.get("authorization_endpoint")
        report["endpoints"]["token"] = disc.get("token_endpoint")
        report["endpoints"]["jwks"] = disc.get("jwks_uri")
        if not all([disc.get("authorization_endpoint"), disc.get("token_endpoint"), disc.get("jwks_uri")]):
            report["discovery"]["error"] = "Discovery doc missing required endpoints"
            return report
    except httpx.HTTPStatusError as e:
        report["discovery"]["error"] = f"HTTP {e.response.status_code}"
        return report
    except Exception as e:
        report["discovery"]["error"] = str(e)[:160]
        return report

    # 2. JWKS reachability
    try:
        async with httpx.AsyncClient(timeout=8.0) as cli:
            r = await cli.get(disc["jwks_uri"])
            r.raise_for_status()
            jwks = r.json()
        report["jwks"]["ok"] = True
        report["jwks"]["key_count"] = len(jwks.get("keys", []))
    except Exception as e:
        report["jwks"]["error"] = str(e)[:160]

    # 3. Client ID validation (best-effort)
    if body.client_id:
        try:
            params = {
                "client_id": body.client_id,
                "response_type": "code",
                "scope": "openid",
                "redirect_uri": f"{FRONTEND_BASE}/api/sso/oidc/preflight/callback",
                "state": "preflight",
            }
            async with httpx.AsyncClient(timeout=8.0, follow_redirects=False) as cli:
                r = await cli.get(disc["authorization_endpoint"], params=params)
            # 302/303 redirect to login = client recognised. 4xx with invalid_client = bad id.
            loc = (r.headers.get("location") or "").lower()
            body_text = (r.text or "")[:2000].lower()
            inv_markers = ("invalid_client", "unauthorized_client", "oauth client was not found", "oauth_client_was_not_found", "error 401: invalid_client")
            error_path_markers = ("/signin/oauth/error", "/oauth/error", "autherror=", "error=invalid_client", "error=unauthorized_client")
            has_invalid = any(m in loc or m in body_text for m in inv_markers) or any(m in loc for m in error_path_markers)
            if has_invalid:
                report["client"]["ok"] = False
                report["client"]["error"] = "IdP returned invalid_client — check client_id and registered redirect URI"
            elif r.status_code in (301, 302, 303, 307, 308):
                report["client"]["ok"] = True
            elif 200 <= r.status_code < 300:
                report["client"]["ok"] = True
            else:
                report["client"]["ok"] = None
                report["client"]["error"] = f"Inconclusive (HTTP {r.status_code})"
        except Exception as e:
            report["client"]["ok"] = None
            report["client"]["error"] = f"Inconclusive: {str(e)[:120]}"

    # Audit the pre-flight attempt for compliance traceability
    await write_audit(
        user["username"], "SSO_CONFIG_TEST",
        target=body.discovery_url[:120],
        ip=get_client_ip(request),
        meta={"discovery_ok": report["discovery"]["ok"], "client_ok": report["client"]["ok"]},
    )
    return report


# ───────── Public: availability check ─────────
@router.post("/sso/check-availability")
async def check_availability(body: SSOAvailabilityIn):
    """Frontend calls this when the user types an email — if the domain matches a
    configured tenant we return enough info to start the OIDC flow."""
    await _ensure_indexes()
    domain = _email_domain(body.email)
    if not domain:
        return {"available": False}
    cfg = await db.sso_configs.find_one(
        {"allowed_email_domains": domain, "enabled": True},
        {"_id": 0, "hospital_id": 1, "issuer": 1},
    )
    if not cfg:
        return {"available": False}
    return {
        "available": True,
        "hospital_id": cfg["hospital_id"],
        "sso_type": "oidc",
        "issuer_label": cfg["issuer"].replace("https://", "").rstrip("/"),
    }


# ───────── OIDC login flow ─────────
@router.get("/sso/oidc/{hospital_id}/login")
async def oidc_login(hospital_id: str, request: Request):
    await _ensure_indexes()
    cfg = await db.sso_configs.find_one({"hospital_id": hospital_id, "enabled": True})
    if not cfg:
        raise HTTPException(404, "SSO not configured for this hospital")
    try:
        disc = await _fetch_discovery(cfg["discovery_url"])
    except Exception as e:
        logger.warning(f"OIDC discovery failed for {hospital_id}: {e}")
        raise HTTPException(502, "OIDC discovery failed")
    code_verifier, code_challenge = _make_pkce_pair()
    state = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(32)
    await db.sso_state.insert_one({
        "state": state,
        "hospital_id": hospital_id,
        "nonce": nonce,
        "code_verifier": code_verifier,
        "ip": get_client_ip(request),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "expires_at": datetime.now(timezone.utc) + timedelta(seconds=SSO_STATE_TTL_SECONDS),
    })
    redirect_uri = f"{FRONTEND_BASE}/api/sso/oidc/{hospital_id}/callback"
    params = {
        "client_id": cfg["client_id"],
        "response_type": "code",
        "scope": " ".join(cfg.get("scopes") or ["openid", "email", "profile"]),
        "redirect_uri": redirect_uri,
        "state": state, "nonce": nonce,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
    }
    auth_url = disc["authorization_endpoint"]
    sep = "&" if "?" in auth_url else "?"
    auth_full = auth_url + sep + "&".join(f"{k}={httpx.QueryParams({k: v})[k]}" for k, v in params.items())
    return RedirectResponse(url=auth_full, status_code=302)


@router.get("/sso/oidc/{hospital_id}/callback")
async def oidc_callback(
    hospital_id: str, request: Request,
    code: str = "", state: str = "",
    error: Optional[str] = None, error_description: Optional[str] = None,
):
    if error:
        return RedirectResponse(url=f"{FRONTEND_BASE}/login?sso_error={error}", status_code=302)
    if not code or not state:
        raise HTTPException(400, "Missing code or state")
    sess = await db.sso_state.find_one_and_delete({"state": state, "hospital_id": hospital_id})
    if not sess:
        raise HTTPException(400, "Invalid or expired state")
    cfg = await db.sso_configs.find_one({"hospital_id": hospital_id, "enabled": True})
    if not cfg:
        raise HTTPException(404, "SSO config no longer exists")
    try:
        disc = await _fetch_discovery(cfg["discovery_url"])
    except Exception:
        raise HTTPException(502, "OIDC discovery failed")
    redirect_uri = f"{FRONTEND_BASE}/api/sso/oidc/{hospital_id}/callback"
    async with httpx.AsyncClient(timeout=10.0) as cli:
        token_resp = await cli.post(disc["token_endpoint"], data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect_uri,
            "client_id": cfg["client_id"],
            "client_secret": cfg["client_secret"],
            "code_verifier": sess["code_verifier"],
        })
        if token_resp.status_code >= 400:
            logger.warning(f"OIDC token exchange failed: {token_resp.text[:200]}")
            raise HTTPException(502, "Token exchange failed")
        tokens = token_resp.json()
    id_token = tokens.get("id_token")
    if not id_token:
        raise HTTPException(502, "No ID token returned")
    try:
        jwks = await _fetch_jwks(disc["jwks_uri"])
    except Exception:
        raise HTTPException(502, "JWKS fetch failed")
    try:
        claims = authlib_jwt.decode(id_token, jwks)
        claims.validate(now=int(datetime.now(timezone.utc).timestamp()), leeway=30)
    except Exception as e:
        logger.warning(f"OIDC ID token validation failed: {e}")
        raise HTTPException(401, "ID token validation failed")
    if claims.get("nonce") != sess["nonce"]:
        raise HTTPException(401, "Nonce mismatch")
    if claims.get("aud") not in (cfg["client_id"], [cfg["client_id"]]) and cfg["client_id"] not in (claims.get("aud") or []):
        raise HTTPException(401, "Audience mismatch")
    email = (claims.get("email") or "").lower().strip()
    if not email:
        raise HTTPException(400, "No email in ID token — partner must request `email` scope")
    domain = _email_domain(email)
    if domain not in (cfg.get("allowed_email_domains") or []):
        raise HTTPException(403, f"Email domain {domain} not allowed for this hospital")

    # JIT provision
    role = _resolve_role(dict(claims), cfg)
    user = await db.users.find_one({"username": email})
    if not user:
        new_user = {
            "id": f"u-{secrets.token_hex(6)}",
            "username": email,
            "name": claims.get("name") or email.split("@")[0],
            "role": role,
            "hospital_id": hospital_id,
            "sso_provider": "oidc",
            "sso_subject": claims.get("sub"),
            "created_at": datetime.now(timezone.utc).isoformat(),
            "active": True,
            # No password — SSO-only
        }
        await db.users.insert_one(new_user)
        user = new_user
        await write_audit(email, "SSO_USER_PROVISIONED", target=hospital_id, ip=get_client_ip(request),
                          meta={"role": role})
    else:
        # Refresh role on every login
        await db.users.update_one({"username": email}, {"$set": {
            "role": role, "hospital_id": hospital_id, "last_sso_at": datetime.now(timezone.utc).isoformat(),
        }})
        user["role"] = role
        user["hospital_id"] = hospital_id

    # Mint JWT and one-time exchange code
    token = create_access_token(user["id"], user["username"], user["role"])
    one_time = secrets.token_urlsafe(32)
    await db.sso_codes.insert_one({
        "code": one_time,
        "token": token,
        "username": user["username"],
        "hospital_id": hospital_id,
        "expires_at": datetime.now(timezone.utc) + timedelta(seconds=SSO_CODE_TTL_SECONDS),
    })
    await write_audit(email, "SSO_LOGIN_OK", target=hospital_id, ip=get_client_ip(request))
    return RedirectResponse(url=f"{FRONTEND_BASE}/sso/callback?code={one_time}", status_code=302)


@router.post("/sso/exchange-code")
async def exchange_sso_code(body: dict):
    """Frontend calls this from /sso/callback with the one-time code from the URL.
    Returns the JWT token. The code is single-use."""
    code = (body or {}).get("code", "")
    if not code:
        raise HTTPException(400, "code required")
    rec = await db.sso_codes.find_one_and_delete({"code": code})
    if not rec:
        raise HTTPException(400, "Invalid or expired code")
    return {
        "access_token": rec["token"],
        "token_type": "bearer",
        "username": rec["username"],
        "hospital_id": rec["hospital_id"],
    }
