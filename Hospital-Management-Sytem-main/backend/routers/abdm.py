"""ABDM — Ayushman Bharat Digital Mission integration.

Per-hospital opt-in. Enables:
  - ABHA (Ayushman Bharat Health Account) number generation + linking for patients
  - HFR / HPR (Health Facility / Professional Registry) identifiers on hospitals
  - Consent-based digital health record exchange (CM gateway)

When `abdm_environment=production` AND `abdm_client_id`/`abdm_client_secret` are set,
the router uses the live ABDM gateway. Otherwise the router runs in
**sandbox simulation mode** — deterministic ABHA-format outputs for development /
demo without hitting the real ABDM gateway.

Real ABDM gateway: https://sandbox.abdm.gov.in (sandbox) and
https://dev.abdm.gov.in/gateway (production-equivalent). Onboarding at
https://sandbox.abdm.gov.in/console/. Replace `_call_abdm_gateway` stub with
official `abdm-gateway` calls once your facility is registered with NHA.
"""
import hashlib
import hmac
import json
import os
import random
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from core import db, get_current_user, require_roles, write_audit, get_client_ip, logger
from crypto_util import encrypt as _enc, decrypt as _dec

router = APIRouter()

ABHA_RE = re.compile(r"^\d{2}-\d{4}-\d{4}-\d{4}$")  # 14-digit dashed
HFR_RE = re.compile(r"^IN\d{10}$")                  # 10 digits prefixed IN

# ABDM Sandbox gateway base. Switch to https://dev.abdm.gov.in/gateway for production.
ABDM_BASE_SANDBOX = "https://dev.abdm.gov.in/gateway"
ABDM_BASE_PRODUCTION = "https://dev.abdm.gov.in/gateway"  # gateway URL is shared; auth scope differs
ABDM_AUTH_PATH = "/v0.5/sessions"
ABDM_AADHAAR_GEN_OTP = "/v1/registration/aadhaar/generateOtp"
ABDM_AADHAAR_VERIFY_OTP = "/v1/registration/aadhaar/verifyOTP"
ABDM_AADHAAR_CREATE = "/v1/registration/aadhaar/createHealthIdWithUid"


# ──────── models ────────
class HospitalABDMIn(BaseModel):
    abdm_enabled: bool
    hfr_id: Optional[str] = None
    hpr_id: Optional[str] = None
    abdm_client_id: Optional[str] = None
    abdm_client_secret: Optional[str] = None
    abdm_environment: str = Field(default="sandbox", pattern="^(sandbox|production)$")


class ABHAGenerateIn(BaseModel):
    patient_uhid: str
    name: str
    dob: str                  # YYYY-MM-DD
    gender: str               # M | F | O
    mobile: str
    aadhaar_last4: Optional[str] = None   # for sandbox simulation only


class AadhaarOtpSendIn(BaseModel):
    patient_uhid: str
    aadhaar: str = Field(min_length=12, max_length=12, pattern=r"^\d{12}$")


class AadhaarOtpVerifyIn(BaseModel):
    patient_uhid: str
    txn_id: str
    otp: str = Field(min_length=4, max_length=8, pattern=r"^\d+$")
    mobile: Optional[str] = None


class AadhaarCreateIn(BaseModel):
    patient_uhid: str
    txn_id: str
    health_id: Optional[str] = None     # desired ABHA address (alice@abdm), optional


class ABHALinkIn(BaseModel):
    patient_uhid: str
    abha_number: str          # 14-digit formatted (xx-xxxx-xxxx-xxxx)
    abha_address: Optional[str] = None    # e.g. alice@abdm


class RecordShareIn(BaseModel):
    patient_uhid: str
    purpose: str = Field(default="CAREMGT", pattern="^(CAREMGT|BTG|PUBHLTH|HPAYMT|DSRCH|PATRQT)$")
    record_types: list[str] = Field(default_factory=lambda: ["Prescription", "DiagnosticReport"])
    expires_in_days: int = 30


# ──────── helpers ────────
def _format_abha(digits: str) -> str:
    """Format a 14-digit string as 'xx-xxxx-xxxx-xxxx'."""
    d = re.sub(r"\D", "", digits)
    if len(d) != 14:
        raise ValueError(f"ABHA must be 14 digits, got {len(d)}")
    return f"{d[:2]}-{d[2:6]}-{d[6:10]}-{d[10:14]}"


def _generate_sandbox_abha(seed: str) -> str:
    """Deterministic ABHA generator for sandbox/demo mode.
    Same seed → same ABHA, so demos are reproducible."""
    h = hashlib.sha256(seed.encode()).hexdigest()
    digits = re.sub(r"\D", "", h)
    # Make sure we have 14 digits; if hex was all letters (unlikely), pad
    while len(digits) < 14:
        digits += str(random.randint(0, 9))
    digits = digits[:14]
    # ABHA starts with 91 (country code marker for ABDM sandbox)
    digits = "91" + digits[2:]
    return _format_abha(digits)


async def _hospital_config(hospital_id: str) -> dict:
    h = await db.hospitals.find_one({"id": hospital_id}, {"_id": 0})
    if not h:
        raise HTTPException(404, "Hospital not found")
    if not h.get("abdm_enabled"):
        raise HTTPException(412, "ABDM is not enabled for this hospital")
    return h


async def _is_production_mode(h: dict) -> bool:
    return (
        h.get("abdm_environment") == "production"
        and h.get("abdm_client_id")
        and h.get("abdm_client_secret")
    )


class AbdmGatewayClient:
    """Minimal async client for the NHA ABDM gateway.

    Real ABDM gateway docs: https://sandbox.abdm.gov.in/docs/. The endpoints we
    use here mirror the public reference; once your facility is onboarded with
    NHA you can pass the actual base URL via env (`ABDM_GATEWAY_BASE`). If
    network calls fail or credentials are missing, methods raise HTTPException
    rather than silently falling back — the caller decides whether to retry in
    sandbox mode.
    """

    def __init__(self, client_id: str, client_secret: str, base: Optional[str] = None):
        self.base = (base or os.environ.get("ABDM_GATEWAY_BASE") or ABDM_BASE_PRODUCTION).rstrip("/")
        self.client_id = client_id
        self.client_secret = client_secret
        self._token: Optional[str] = None

    async def _auth(self, cli: httpx.AsyncClient) -> str:
        if self._token:
            return self._token
        r = await cli.post(
            self.base + ABDM_AUTH_PATH,
            json={"clientId": self.client_id, "clientSecret": self.client_secret},
            headers={"Content-Type": "application/json"},
        )
        if r.status_code != 200:
            raise HTTPException(502, f"ABDM auth failed: HTTP {r.status_code}")
        self._token = r.json().get("accessToken")
        if not self._token:
            raise HTTPException(502, "ABDM auth returned no access token")
        return self._token

    async def _headers(self, cli: httpx.AsyncClient) -> dict:
        tok = await self._auth(cli)
        return {"Authorization": f"Bearer {tok}", "Content-Type": "application/json"}

    async def send_aadhaar_otp(self, aadhaar: str) -> str:
        async with httpx.AsyncClient(timeout=12.0) as cli:
            r = await cli.post(
                self.base + ABDM_AADHAAR_GEN_OTP,
                headers=await self._headers(cli),
                json={"aadhaar": aadhaar},
            )
            if r.status_code != 200:
                raise HTTPException(502, f"ABDM generateOtp failed: HTTP {r.status_code}")
            txn = r.json().get("txnId")
            if not txn:
                raise HTTPException(502, "ABDM generateOtp returned no txnId")
            return txn

    async def verify_aadhaar_otp(self, txn_id: str, otp: str) -> str:
        async with httpx.AsyncClient(timeout=12.0) as cli:
            r = await cli.post(
                self.base + ABDM_AADHAAR_VERIFY_OTP,
                headers=await self._headers(cli),
                json={"txnId": txn_id, "otp": otp},
            )
            if r.status_code != 200:
                raise HTTPException(502, f"ABDM verifyOTP failed: HTTP {r.status_code}")
            return r.json().get("txnId", txn_id)

    async def create_abha_with_uid(self, txn_id: str, health_id: Optional[str]) -> dict:
        async with httpx.AsyncClient(timeout=15.0) as cli:
            payload: dict = {"txnId": txn_id}
            if health_id:
                payload["healthId"] = health_id
            r = await cli.post(
                self.base + ABDM_AADHAAR_CREATE,
                headers=await self._headers(cli),
                json=payload,
            )
            if r.status_code != 200:
                raise HTTPException(502, f"ABDM createHealthId failed: HTTP {r.status_code}")
            data = r.json()
            # Real response includes healthIdNumber, healthId (address), token, etc.
            return {
                "abha_number": data.get("healthIdNumber") or data.get("healthIdNumber"),
                "abha_address": data.get("healthId") or data.get("healthIdNumber"),
                "raw": {k: v for k, v in data.items() if k not in ("token", "refreshToken")},
            }


async def _gateway_for(h: dict) -> Optional[AbdmGatewayClient]:
    """Return a configured gateway client if hospital has production creds, else None."""
    if not await _is_production_mode(h):
        return None
    secret = _dec(h.get("abdm_client_secret"))
    if not secret:
        return None
    return AbdmGatewayClient(client_id=h["abdm_client_id"], client_secret=secret)


def _hospital_id_of(request: Request, user: dict) -> str:
    hid = request.headers.get("X-Hospital-Id") or user.get("hospital_id") or ""
    if not hid:
        raise HTTPException(400, "X-Hospital-Id header or user hospital_id required")
    return hid


# ──────── Per-hospital ABDM config ────────
@router.put("/hospitals/{hid}/abdm")
async def update_hospital_abdm(
    hid: str, body: HospitalABDMIn, request: Request,
    user=Depends(require_roles("super_admin", "hospital_admin")),
):
    if user["role"] == "hospital_admin" and user.get("hospital_id") != hid:
        raise HTTPException(403, "Hospital admins can only configure their own hospital")
    if body.abdm_enabled:
        if body.hfr_id and not HFR_RE.match(body.hfr_id):
            raise HTTPException(400, "HFR ID must match IN + 10 digits (e.g. IN0123456789)")
        if body.abdm_environment == "production":
            if not (body.abdm_client_id and body.abdm_client_secret):
                raise HTTPException(400, "Production mode requires client_id and client_secret")

    update = body.model_dump(exclude_none=True)
    if update.get("abdm_client_secret"):
        update["abdm_client_secret"] = _enc(update["abdm_client_secret"])
    res = await db.hospitals.update_one({"id": hid}, {"$set": update})
    if res.matched_count == 0:
        raise HTTPException(404, "Hospital not found")
    await write_audit(
        user["username"], "ABDM_HOSPITAL_CONFIG", target=hid, ip=get_client_ip(request),
        meta={"enabled": body.abdm_enabled, "env": body.abdm_environment},
    )
    return await db.hospitals.find_one({"id": hid}, {"_id": 0, "abdm_client_secret": 0})


@router.get("/hospitals/{hid}/abdm")
async def get_hospital_abdm(hid: str, user=Depends(get_current_user)):
    if user["role"] != "super_admin" and user.get("hospital_id") and user["hospital_id"] != hid:
        raise HTTPException(403, "Forbidden")
    h = await db.hospitals.find_one({"id": hid}, {"_id": 0, "abdm_client_secret": 0})
    if not h:
        raise HTTPException(404, "Hospital not found")
    return {
        "abdm_enabled": bool(h.get("abdm_enabled")),
        "hfr_id": h.get("hfr_id"),
        "hpr_id": h.get("hpr_id"),
        "abdm_environment": h.get("abdm_environment", "sandbox"),
        "client_id_set": bool(h.get("abdm_client_id")),
    }


# ──────── ABHA generation + linking ────────
@router.post("/abdm/abha/generate")
async def generate_abha(
    body: ABHAGenerateIn, request: Request,
    user=Depends(require_roles("super_admin", "hospital_admin", "doctor", "receptionist")),
):
    hid = _hospital_id_of(request, user)
    h = await _hospital_config(hid)

    patient = await db.patients.find_one({"uhid": body.patient_uhid, "hospital_id": hid}, {"_id": 0})
    if not patient:
        raise HTTPException(404, "Patient not found in this hospital")
    if patient.get("abha_number"):
        return {"abha_number": patient["abha_number"], "abha_address": patient.get("abha_address"), "existing": True}

    mode = "production" if await _is_production_mode(h) else "sandbox"
    if mode == "production":
        # For Aadhaar-based ABHA creation in production, use the
        # `/abdm/abha/aadhaar/*` multi-step flow (send-otp → verify-otp → create).
        # The single-call endpoint below stays sandbox-only.
        raise HTTPException(
            501,
            "Production ABHA creation requires the Aadhaar OTP flow — POST /api/abdm/abha/aadhaar/send-otp",
        )

    # Sandbox mode (default): deterministic
    seed = f"{hid}:{body.patient_uhid}:{body.mobile}"
    abha_number = _generate_sandbox_abha(seed)
    abha_address = (re.sub(r"\W+", "", body.name).lower()[:12] or "patient") + "@abdm-sandbox"

    await db.patients.update_one(
        {"uhid": body.patient_uhid, "hospital_id": hid},
        {"$set": {
            "abha_number": abha_number,
            "abha_address": abha_address,
            "abha_provisioned_at": datetime.now(timezone.utc).isoformat(),
            "abha_mode": mode,
        }},
    )
    await write_audit(
        user["username"], "ABHA_GENERATED", target=body.patient_uhid,
        ip=get_client_ip(request), hospital_id=hid,
        meta={"mode": mode, "abha_number_last4": abha_number[-4:]},
    )
    return {
        "abha_number": abha_number, "abha_address": abha_address,
        "mode": mode, "existing": False,
    }


@router.post("/abdm/abha/link")
async def link_existing_abha(
    body: ABHALinkIn, request: Request,
    user=Depends(require_roles("super_admin", "hospital_admin", "doctor", "receptionist", "patient")),
):
    if not ABHA_RE.match(body.abha_number):
        raise HTTPException(400, "ABHA must be in xx-xxxx-xxxx-xxxx format")
    hid = _hospital_id_of(request, user)
    await _hospital_config(hid)
    res = await db.patients.update_one(
        {"uhid": body.patient_uhid, "hospital_id": hid},
        {"$set": {
            "abha_number": body.abha_number, "abha_address": body.abha_address,
            "abha_linked_at": datetime.now(timezone.utc).isoformat(),
            "abha_mode": "linked",
        }},
    )
    if res.matched_count == 0:
        raise HTTPException(404, "Patient not found")
    await write_audit(
        user["username"], "ABHA_LINKED", target=body.patient_uhid,
        ip=get_client_ip(request), hospital_id=hid,
        meta={"abha_number_last4": body.abha_number[-4:]},
    )
    return {"ok": True, "abha_number": body.abha_number}


# ──────── Aadhaar OTP → ABHA creation (production multi-step) ────────
@router.post("/abdm/abha/aadhaar/send-otp")
async def aadhaar_send_otp(
    body: AadhaarOtpSendIn, request: Request,
    user=Depends(require_roles("super_admin", "hospital_admin", "doctor", "receptionist")),
):
    hid = _hospital_id_of(request, user)
    h = await _hospital_config(hid)
    gw = await _gateway_for(h)
    if gw:
        txn_id = await gw.send_aadhaar_otp(body.aadhaar)
        mode = "production"
    else:
        # Sandbox: emit a deterministic txnId; the canonical OTP is "123456".
        txn_id = "SBX-" + hashlib.sha256(f"{hid}:{body.aadhaar}".encode()).hexdigest()[:16]
        mode = "sandbox"
    await db.abdm_otp_sessions.update_one(
        {"txn_id": txn_id},
        {"$set": {
            "txn_id": txn_id, "hospital_id": hid, "patient_uhid": body.patient_uhid,
            "aadhaar_last4": body.aadhaar[-4:], "mode": mode, "status": "OTP_SENT",
            "created_at": datetime.now(timezone.utc),  # BSON Date for TTL
        }},
        upsert=True,
    )
    await write_audit(
        user["username"], "ABDM_AADHAAR_OTP_SENT", target=body.patient_uhid,
        ip=get_client_ip(request), hospital_id=hid,
        meta={"mode": mode, "aadhaar_last4": body.aadhaar[-4:]},
    )
    return {"txn_id": txn_id, "mode": mode, "sandbox_otp": "123456" if mode == "sandbox" else None}


@router.post("/abdm/abha/aadhaar/verify-otp")
async def aadhaar_verify_otp(
    body: AadhaarOtpVerifyIn, request: Request,
    user=Depends(require_roles("super_admin", "hospital_admin", "doctor", "receptionist")),
):
    sess = await db.abdm_otp_sessions.find_one({"txn_id": body.txn_id}, {"_id": 0})
    if not sess:
        raise HTTPException(404, "Unknown txn_id — call /aadhaar/send-otp first")
    hid = sess["hospital_id"]
    h = await _hospital_config(hid)
    gw = await _gateway_for(h)
    if gw:
        new_txn = await gw.verify_aadhaar_otp(body.txn_id, body.otp)
    else:
        # Sandbox: accept "123456" only
        if body.otp != "123456":
            raise HTTPException(400, "Invalid OTP — sandbox accepts only 123456")
        new_txn = body.txn_id
    await db.abdm_otp_sessions.update_one(
        {"txn_id": body.txn_id},
        {"$set": {"status": "VERIFIED", "verified_txn": new_txn, "verified_at": datetime.now(timezone.utc).isoformat()}},
    )
    await write_audit(
        user["username"], "ABDM_AADHAAR_OTP_VERIFIED", target=sess["patient_uhid"],
        ip=get_client_ip(request), hospital_id=hid, meta={"mode": sess.get("mode")},
    )
    return {"txn_id": new_txn, "verified": True}


@router.post("/abdm/abha/aadhaar/create")
async def aadhaar_create_abha(
    body: AadhaarCreateIn, request: Request,
    user=Depends(require_roles("super_admin", "hospital_admin", "doctor", "receptionist")),
):
    sess = await db.abdm_otp_sessions.find_one({"txn_id": body.txn_id}, {"_id": 0})
    if not sess or sess.get("status") != "VERIFIED":
        raise HTTPException(412, "Aadhaar OTP not verified for this txn — call /aadhaar/verify-otp first")
    hid = sess["hospital_id"]
    h = await _hospital_config(hid)
    patient = await db.patients.find_one({"uhid": body.patient_uhid, "hospital_id": hid}, {"_id": 0})
    if not patient:
        raise HTTPException(404, "Patient not found")

    gw = await _gateway_for(h)
    if gw:
        result = await gw.create_abha_with_uid(body.txn_id, body.health_id)
        abha_number = result["abha_number"]
        abha_address = result["abha_address"]
        mode = "production"
    else:
        seed = f"{hid}:{body.patient_uhid}:aadhaar:{body.txn_id}"
        abha_number = _generate_sandbox_abha(seed)
        abha_address = (body.health_id or
                        (re.sub(r"\W+", "", patient.get("name", "")).lower()[:12] or "patient")
                        ) + "@abdm-sandbox"
        mode = "sandbox"

    await db.patients.update_one(
        {"uhid": body.patient_uhid, "hospital_id": hid},
        {"$set": {
            "abha_number": abha_number,
            "abha_address": abha_address,
            "abha_provisioned_at": datetime.now(timezone.utc).isoformat(),
            "abha_mode": mode + "+aadhaar",
        }},
    )
    await db.abdm_otp_sessions.update_one({"txn_id": body.txn_id}, {"$set": {"status": "CONSUMED"}})
    await write_audit(
        user["username"], "ABHA_GENERATED", target=body.patient_uhid,
        ip=get_client_ip(request), hospital_id=hid,
        meta={"mode": mode + "+aadhaar", "abha_number_last4": abha_number[-4:]},
    )
    return {"abha_number": abha_number, "abha_address": abha_address, "mode": mode + "+aadhaar"}


# ──────── Consent-based record share ────────
@router.post("/abdm/records/share")
async def share_records(
    body: RecordShareIn, request: Request,
    user=Depends(require_roles("doctor", "hospital_admin", "super_admin")),
):
    hid = _hospital_id_of(request, user)
    await _hospital_config(hid)
    patient = await db.patients.find_one({"uhid": body.patient_uhid, "hospital_id": hid}, {"_id": 0})
    if not patient:
        raise HTTPException(404, "Patient not found")
    if not patient.get("abha_number"):
        raise HTTPException(412, "Patient does not have a linked ABHA — generate or link one first")

    # Create a consent request artifact (mirrors ABDM Consent Manager schema)
    now = datetime.now(timezone.utc).replace(microsecond=0)
    days = max(body.expires_in_days, 1)
    consent = {
        "id": f"CR-{secrets.token_hex(6)}",
        "hospital_id": hid,
        "direction": "outbound",   # this hospital is REQUESTING TO SHARE its records
        "patient_uhid": body.patient_uhid,
        "patient_abha": patient["abha_number"],
        "purpose_code": body.purpose,
        "requested_record_types": body.record_types,
        "status": "REQUESTED",
        "requester": user["username"],
        "expires_at": (now + timedelta(days=days)).isoformat(),
        "created_at": now.isoformat(),
    }
    await db.abdm_consents.insert_one(consent)
    consent.pop("_id", None)
    await write_audit(
        user["username"], "ABDM_CONSENT_REQUESTED", target=body.patient_uhid,
        ip=get_client_ip(request), hospital_id=hid, meta={"consent_id": consent["id"], "purpose": body.purpose},
    )
    return consent


class RecordPullIn(BaseModel):
    patient_uhid: str
    purpose: str = Field(default="CAREMGT", pattern="^(CAREMGT|BTG|PUBHLTH|HPAYMT|DSRCH|PATRQT)$")
    record_types: list[str] = Field(default_factory=lambda: ["Prescription", "DiagnosticReport"])
    from_hospitals: Optional[list[str]] = None   # optional HFR-id filter; None = all ABDM nodes


# Sandbox: mock external hospitals that might "have" the patient's prior records.
_SANDBOX_EXTERNAL_NODES = [
    {"hfr_id": "IN5500110011", "name": "AIIMS New Delhi", "city": "New Delhi"},
    {"hfr_id": "IN5500220022", "name": "Apollo Hospital", "city": "Chennai"},
    {"hfr_id": "IN5500330033", "name": "Tata Memorial", "city": "Mumbai"},
]


@router.post("/abdm/records/pull")
async def pull_records(
    body: RecordPullIn, request: Request,
    user=Depends(require_roles("doctor", "hospital_admin", "super_admin")),
):
    """Consume side of the Consent Manager — request prior records of an
    ABHA-linked patient from other ABDM-participating hospitals. In sandbox
    mode this auto-grants and returns 1–3 mocked records per external node.
    In production the call is queued (status REQUESTED) and the actual fetch
    happens via the ABDM Consent Manager async callback flow."""
    hid = _hospital_id_of(request, user)
    h = await _hospital_config(hid)
    patient = await db.patients.find_one({"uhid": body.patient_uhid, "hospital_id": hid}, {"_id": 0})
    if not patient:
        raise HTTPException(404, "Patient not found")
    if not patient.get("abha_number"):
        raise HTTPException(412, "Patient does not have a linked ABHA — generate or link one first")

    now = datetime.now(timezone.utc).replace(microsecond=0)
    is_prod = await _is_production_mode(h)

    nodes = _SANDBOX_EXTERNAL_NODES
    if body.from_hospitals:
        nodes = [n for n in nodes if n["hfr_id"] in body.from_hospitals]

    fetched: list[dict] = []
    if not is_prod:
        # Deterministic mock records seeded from patient ABHA + node HFR
        for node in nodes:
            seed = hashlib.sha256(f"{patient['abha_number']}:{node['hfr_id']}".encode()).hexdigest()
            record_count = (int(seed[:2], 16) % 3) + 1   # 1..3 records per node
            for i in range(record_count):
                rtype = body.record_types[i % len(body.record_types)]
                fetched.append({
                    "record_id": f"REC-{seed[i*4:i*4+8]}",
                    "record_type": rtype,
                    "source_hospital": node["name"],
                    "source_hfr": node["hfr_id"],
                    "issued_at": (now - timedelta(days=30 * (i + 1))).isoformat(),
                    "summary": (
                        f"{rtype} — historical visit at {node['name']}, {node['city']}"
                    ),
                })

    consent = {
        "id": f"CR-{secrets.token_hex(6)}",
        "hospital_id": hid,
        "direction": "inbound",   # this hospital is CONSUMING external records
        "patient_uhid": body.patient_uhid,
        "patient_abha": patient["abha_number"],
        "purpose_code": body.purpose,
        "requested_record_types": body.record_types,
        "source_hospitals": [n["hfr_id"] for n in nodes],
        "status": "GRANTED" if not is_prod else "REQUESTED",
        "requester": user["username"],
        "fetched_count": len(fetched),
        "fetched_records": fetched,
        "created_at": now.isoformat(),
        "expires_at": (now + timedelta(days=30)).isoformat(),
    }
    await db.abdm_consents.insert_one(consent)
    consent.pop("_id", None)
    await write_audit(
        user["username"], "ABDM_RECORDS_PULLED", target=body.patient_uhid,
        ip=get_client_ip(request), hospital_id=hid,
        meta={
            "consent_id": consent["id"], "purpose": body.purpose,
            "records": len(fetched), "nodes": len(nodes), "mode": "sandbox" if not is_prod else "production",
        },
    )
    return consent


@router.post("/abdm/records/consents/{cr_id}/revoke")
async def revoke_consent(
    cr_id: str, request: Request,
    user=Depends(require_roles("hospital_admin", "super_admin", "compliance_officer")),
):
    hid = _hospital_id_of(request, user)
    cons = await db.abdm_consents.find_one({"id": cr_id, "hospital_id": hid}, {"_id": 0})
    if not cons:
        raise HTTPException(404, "Consent not found")
    if cons.get("status") == "REVOKED":
        return cons
    now = datetime.now(timezone.utc).isoformat()
    await db.abdm_consents.update_one(
        {"id": cr_id, "hospital_id": hid},
        {"$set": {"status": "REVOKED", "revoked_at": now, "revoked_by": user["username"]}},
    )
    await write_audit(
        user["username"], "ABDM_CONSENT_REVOKED", target=cr_id,
        ip=get_client_ip(request), hospital_id=hid,
        meta={"prior_status": cons.get("status"), "direction": cons.get("direction")},
    )
    cons.update({"status": "REVOKED", "revoked_at": now, "revoked_by": user["username"]})
    return cons


@router.get("/abdm/records/consents")
async def list_consents(
    request: Request,
    direction: Optional[str] = None,
    status: Optional[str] = None,
    user=Depends(require_roles("doctor", "hospital_admin", "super_admin", "compliance_officer")),
):
    hid = _hospital_id_of(request, user)
    q: dict = {"hospital_id": hid}
    if direction in ("inbound", "outbound"):
        q["direction"] = direction
    if status:
        q["status"] = status
    rows = await db.abdm_consents.find(q, {"_id": 0, "fetched_records": 0}).sort("created_at", -1).limit(200).to_list(200)
    return rows


@router.get("/abdm/records/consents/{cr_id}")
async def get_consent(
    cr_id: str, request: Request,
    user=Depends(require_roles("doctor", "hospital_admin", "super_admin", "compliance_officer")),
):
    hid = _hospital_id_of(request, user)
    cons = await db.abdm_consents.find_one({"id": cr_id, "hospital_id": hid}, {"_id": 0})
    if not cons:
        raise HTTPException(404, "Consent not found")
    return cons


@router.get("/patients/{pid}/external-abdm-records")
async def patient_external_abdm_records(pid: str, request: Request, user=Depends(get_current_user)):
    """Aggregate all records pulled into this hospital for the given patient
    across every non-revoked inbound consent. Powers the "External · ABDM" tab
    on the Patient Detail page — makes pulled records first-class alongside
    the hospital's own visits/Rx/labs."""
    p = await db.patients.find_one({"id": pid}, {"_id": 0})
    if not p:
        raise HTTPException(404, "Patient not found")
    hid = p["hospital_id"]
    if user["role"] not in ("super_admin",) and user.get("hospital_id") != hid:
        raise HTTPException(403, "Forbidden")
    # Only doctor/nurse/admin/receptionist/lab_tech/compliance roles get clinical data
    if user["role"] not in ("super_admin", "hospital_admin", "doctor", "nurse",
                            "receptionist", "lab_tech", "compliance_officer"):
        raise HTTPException(403, "Forbidden")

    cursor = db.abdm_consents.find(
        {
            "hospital_id": hid,
            "patient_uhid": p["uhid"],
            "direction": "inbound",
            "status": {"$ne": "REVOKED"},
        },
        {"_id": 0, "id": 1, "status": 1, "created_at": 1, "fetched_records": 1, "expires_at": 1},
    ).sort("created_at", -1)
    consents = await cursor.to_list(100)

    records: list[dict] = []
    sources_seen: set[str] = set()
    for c in consents:
        for r in (c.get("fetched_records") or []):
            records.append({
                **r,
                "consent_id": c["id"],
                "consent_status": c["status"],
                "pulled_at": c["created_at"],
            })
            sources_seen.add(r.get("source_hospital", ""))
    # Sort by issued_at desc
    records.sort(key=lambda r: r.get("issued_at", ""), reverse=True)
    return {
        "patient_uhid": p["uhid"],
        "abha_number": p.get("abha_number"),
        "total": len(records),
        "consent_count": len(consents),
        "sources": sorted(s for s in sources_seen if s),
        "records": records,
    }


# ──────── Patient self-service ────────
@router.get("/abdm/me/abha")
async def me_abha(request: Request, user=Depends(require_roles("patient"))):
    """Patient-scoped: return own ABHA + active consents touching their records."""
    pid = user.get("linked_patient_id")
    if not pid:
        return {"patient": None, "abha_number": None, "abha_address": None, "consents": []}
    p = await db.patients.find_one({"id": pid}, {"_id": 0})
    if not p:
        raise HTTPException(404, "Patient record not linked")
    rows = await db.abdm_consents.find(
        {"hospital_id": p["hospital_id"], "patient_uhid": p["uhid"]},
        {"_id": 0, "fetched_records": 0},
    ).sort("created_at", -1).limit(50).to_list(50)
    return {
        "uhid": p["uhid"],
        "name": p["name"],
        "hospital_id": p["hospital_id"],
        "abha_number": p.get("abha_number"),
        "abha_address": p.get("abha_address"),
        "consents": rows,
    }


class PatientAbhaLinkIn(BaseModel):
    abha_number: str
    abha_address: Optional[str] = None


@router.post("/abdm/me/abha/link")
async def me_link_abha(body: PatientAbhaLinkIn, request: Request, user=Depends(require_roles("patient"))):
    """Patient links their own pre-issued ABHA — resolves UHID from auth context."""
    if not ABHA_RE.match(body.abha_number):
        raise HTTPException(400, "ABHA must be in xx-xxxx-xxxx-xxxx format")
    pid = user.get("linked_patient_id")
    if not pid:
        raise HTTPException(412, "No patient record linked to your account")
    p = await db.patients.find_one({"id": pid}, {"_id": 0})
    if not p:
        raise HTTPException(404, "Patient not found")
    await db.patients.update_one(
        {"id": pid},
        {"$set": {
            "abha_number": body.abha_number, "abha_address": body.abha_address,
            "abha_linked_at": datetime.now(timezone.utc).isoformat(),
            "abha_mode": "self-linked",
        }},
    )
    await write_audit(
        user["username"], "ABHA_LINKED_BY_PATIENT", target=p["uhid"],
        ip=get_client_ip(request), hospital_id=p["hospital_id"],
        meta={"abha_number_last4": body.abha_number[-4:]},
    )
    return {"ok": True, "abha_number": body.abha_number, "abha_address": body.abha_address}


class MeShareIn(BaseModel):
    target_hfr: Optional[str] = None        # optional — destination hospital HFR
    purpose: str = Field(default="CAREMGT", pattern="^(CAREMGT|BTG|PUBHLTH|HPAYMT|DSRCH|PATRQT)$")
    record_types: list[str] = Field(default_factory=lambda: ["Prescription", "DiagnosticReport"])
    expires_in_days: int = 30


@router.post("/abdm/me/records/share")
async def me_share_records(body: MeShareIn, request: Request, user=Depends(require_roles("patient"))):
    """Patient-initiated outbound consent — share own records with another
    ABDM-participating hospital. Auth is resolved from `linked_patient_id`."""
    pid = user.get("linked_patient_id")
    if not pid:
        raise HTTPException(412, "No patient record linked to your account")
    p = await db.patients.find_one({"id": pid}, {"_id": 0})
    if not p:
        raise HTTPException(404, "Patient not found")
    if not p.get("abha_number"):
        raise HTTPException(412, "Link an ABHA first to share records")

    now = datetime.now(timezone.utc).replace(microsecond=0)
    consent = {
        "id": f"CR-{secrets.token_hex(6)}",
        "hospital_id": p["hospital_id"],
        "direction": "outbound",
        "patient_uhid": p["uhid"],
        "patient_abha": p["abha_number"],
        "purpose_code": body.purpose,
        "requested_record_types": body.record_types,
        "target_hfr": body.target_hfr,
        "status": "REQUESTED",
        "requester": user["username"],
        "self_initiated": True,
        "expires_at": (now + timedelta(days=max(body.expires_in_days, 1))).isoformat(),
        "created_at": now.isoformat(),
    }
    await db.abdm_consents.insert_one(consent)
    consent.pop("_id", None)
    await write_audit(
        user["username"], "ABDM_CONSENT_REQUESTED_BY_PATIENT", target=p["uhid"],
        ip=get_client_ip(request), hospital_id=p["hospital_id"],
        meta={"consent_id": consent["id"], "purpose": body.purpose, "target_hfr": body.target_hfr},
    )
    return consent


# ──────── Real ABDM Consent Manager callback (production ingestion) ────────
def _verify_cm_signature(raw_body: bytes, signature: str, secret: str) -> bool:
    """HMAC-SHA256 signature verification for NHA-pushed callbacks.
    Expected header: X-ABDM-CM-Signature: sha256=<hex>"""
    if not signature or not secret:
        return False
    expected = hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()
    sig = signature.removeprefix("sha256=").strip()
    return hmac.compare_digest(expected, sig)


@router.post("/abdm/cm/callback")
async def consent_manager_callback(request: Request):
    """NHA Consent Manager push endpoint. Receives async status updates and
    optional FHIR bundles for consent requests we issued. In sandbox mode
    (no `ABDM_CM_WEBHOOK_SECRET` env var) the signature check is skipped so
    integrators can replay payloads locally. In production the request body
    is HMAC-SHA256 verified against `X-ABDM-CM-Signature`."""
    raw = await request.body()
    secret = os.environ.get("ABDM_CM_WEBHOOK_SECRET", "")
    sig = request.headers.get("X-ABDM-CM-Signature", "")
    if secret and not _verify_cm_signature(raw, sig, secret):
        raise HTTPException(401, "Invalid CM signature")

    try:
        payload = json.loads(raw or b"{}")
    except Exception:
        raise HTTPException(400, "Invalid JSON")

    consent_id = payload.get("consent_id") or payload.get("consentId")
    if not consent_id:
        raise HTTPException(400, "Missing consent_id")
    cons = await db.abdm_consents.find_one({"id": consent_id}, {"_id": 0})
    if not cons:
        raise HTTPException(404, "Unknown consent_id")

    new_status = (payload.get("status") or "").upper()
    bundle = payload.get("bundle") or []   # list of FHIR-ish records
    update: dict = {}
    if new_status in ("GRANTED", "REVOKED", "EXPIRED", "REQUESTED"):
        update["status"] = new_status
    if bundle:
        # Merge into fetched_records, dedupe by record_id
        existing = {(r.get("record_id")) for r in cons.get("fetched_records", [])}
        new_records = [r for r in bundle if r.get("record_id") not in existing]
        if new_records:
            update["$push"] = {"fetched_records": {"$each": new_records}}
            update["fetched_count"] = len(cons.get("fetched_records", [])) + len(new_records)

    now = datetime.now(timezone.utc).isoformat()
    update["cm_callback_at"] = now
    push = update.pop("$push", None)
    ops: dict = {}
    if update:
        ops["$set"] = update
    if push:
        ops["$push"] = push
    if ops:
        await db.abdm_consents.update_one({"id": consent_id}, ops)

    await write_audit(
        "abdm-cm", "ABDM_CM_CALLBACK", target=consent_id,
        ip=get_client_ip(request), hospital_id=cons.get("hospital_id"),
        meta={"new_status": new_status, "bundle_size": len(bundle)},
    )
    return {"ok": True, "consent_id": consent_id, "applied_status": new_status, "records_added": len(bundle)}


# ──────── Background sweeper (expire stale consents) ────────
async def expire_consents_sweep() -> int:
    """Flip REQUESTED/GRANTED consents past their `expires_at` to EXPIRED.
    Returns the number of consents flipped this sweep."""
    now_iso = datetime.now(timezone.utc).isoformat()
    res = await db.abdm_consents.update_many(
        {
            "status": {"$in": ["REQUESTED", "GRANTED"]},
            "expires_at": {"$lt": now_iso, "$ne": None, "$exists": True},
        },
        {"$set": {"status": "EXPIRED", "expired_at": now_iso}},
    )
    return res.modified_count
