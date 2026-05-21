"""Iteration 19 — ABDM sprint: encryption at rest, HFR Pydantic validator,
Aadhaar OTP multi-step ABHA flow, RBAC, and regression on prior endpoints."""
import os
import uuid
import re
import pytest
import requests
from motor.motor_asyncio import AsyncIOMotorClient
import asyncio

BASE_URL = (os.environ.get("REACT_APP_BACKEND_URL") or
            open("/app/frontend/.env").read().split("REACT_APP_BACKEND_URL=")[1].split()[0]).rstrip("/")
API = f"{BASE_URL}/api"

# Mongo direct verification — read MONGO_URL/DB_NAME exactly as backend does
def _read_env(path, key):
    for line in open(path).read().splitlines():
        if line.startswith(key + "="):
            return line.split("=", 1)[1].strip().strip('"')
    return None

MONGO_URL = _read_env("/app/backend/.env", "MONGO_URL")
DB_NAME = _read_env("/app/backend/.env", "DB_NAME")


def _login(u, p):
    r = requests.post(f"{API}/auth/login", json={"username": u, "password": p}, timeout=15)
    assert r.status_code == 200, f"login {u}: {r.status_code} {r.text}"
    return r.json()["access_token"]


def _h(tok, extra=None):
    h = {"Authorization": f"Bearer {tok}", "Content-Type": "application/json"}
    if extra: h.update(extra)
    return h


@pytest.fixture(scope="module")
def super_token(): return _login("superadmin", "SuperAdmin@123")

@pytest.fixture(scope="module")
def admin_token(): return _login("admin", "Admin@123")

@pytest.fixture(scope="module")
def doctor_token(): return _login("doctor", "Doctor@123")


# ─────── HFR Pydantic validator (P1 of sprint) ───────
class TestHFRValidator:
    def test_create_hospital_invalid_hfr_returns_422(self, super_token):
        code = f"BAD-{uuid.uuid4().hex[:5].upper()}"
        r = requests.post(f"{API}/hospitals", json={
            "name": f"TEST Bad HFR {code}", "city": "X", "beds": 10, "doctors": 1, "code": code,
            "abdm_enabled": True, "hfr_id": "BADID123", "abdm_environment": "sandbox",
        }, headers=_h(super_token), timeout=15)
        assert r.status_code == 422, r.text
        body = r.json()
        # Pydantic value_error mentioning HFR rule
        detail_str = str(body).lower()
        assert "hfr" in detail_str or "in" in detail_str, body

    def test_create_hospital_valid_hfr_succeeds(self, super_token):
        code = f"OK-{uuid.uuid4().hex[:5].upper()}"
        r = requests.post(f"{API}/hospitals", json={
            "name": f"TEST Valid HFR {code}", "city": "BLR", "beds": 20, "doctors": 2, "code": code,
            "abdm_enabled": True, "hfr_id": "IN0123456789", "abdm_environment": "sandbox",
            "abdm_client_id": "cid-x", "abdm_client_secret": "secret-plaintext-xyz",
        }, headers=_h(super_token), timeout=15)
        assert r.status_code in (200, 201), r.text
        data = r.json()
        assert data["hfr_id"] == "IN0123456789"
        # Secret must NOT be echoed
        assert "abdm_client_secret" not in data, "secret leaked in POST /hospitals response"
        TestHFRValidator.hid = data["id"]

    def test_cleanup(self, super_token):
        hid = getattr(TestHFRValidator, "hid", None)
        if hid:
            requests.delete(f"{API}/hospitals/{hid}", headers=_h(super_token), timeout=10)


# ─────── Encryption at rest on PUT /hospitals/{hid}/abdm ───────
class TestEncryptionAtRest:
    @pytest.mark.asyncio
    async def test_secret_encrypted_in_mongo_and_hidden_in_get(self, super_token):
        # Create dedicated hospital
        code = f"ENC-{uuid.uuid4().hex[:4].upper()}"
        r = requests.post(f"{API}/hospitals", json={
            "name": f"TEST Enc {code}", "city": "BLR", "beds": 5, "doctors": 1, "code": code,
        }, headers=_h(super_token), timeout=15)
        assert r.status_code in (200, 201), r.text
        hid = r.json()["id"]
        try:
            # PUT abdm config with secret
            put = requests.put(f"{API}/hospitals/{hid}/abdm", json={
                "abdm_enabled": True, "hfr_id": "IN5555555555", "abdm_environment": "sandbox",
                "abdm_client_id": "cid-enc", "abdm_client_secret": "supersecret-plaintext",
            }, headers=_h(super_token), timeout=15)
            assert put.status_code == 200, put.text
            assert "abdm_client_secret" not in put.json(), "PUT response leaked secret"

            # Direct Mongo read
            cli = AsyncIOMotorClient(MONGO_URL)
            try:
                doc = await cli[DB_NAME].hospitals.find_one({"id": hid})
            finally:
                cli.close()
            assert doc is not None
            stored = doc.get("abdm_client_secret")
            assert isinstance(stored, str) and stored.startswith("enc::"), \
                f"secret not encrypted at rest, got: {stored!r}"
            assert "supersecret-plaintext" not in stored

            # GET must not leak secret
            g = requests.get(f"{API}/hospitals/{hid}/abdm", headers=_h(super_token), timeout=10)
            assert g.status_code == 200
            assert "abdm_client_secret" not in g.json()
            assert g.json().get("client_id_set") is True
        finally:
            requests.delete(f"{API}/hospitals/{hid}", headers=_h(super_token), timeout=10)


# ─────── Aadhaar OTP multi-step flow ───────
class TestAadhaarOtpFlow:
    @pytest.mark.asyncio
    async def test_full_send_verify_create(self, admin_token):
        me = requests.get(f"{API}/auth/me", headers=_h(admin_token)).json()
        hid = me.get("hospital_id") or "h-meridian-bgl"
        # Ensure ABDM enabled in sandbox
        requests.put(f"{API}/hospitals/{hid}/abdm", json={
            "abdm_enabled": True, "abdm_environment": "sandbox", "hfr_id": "IN2222222222",
        }, headers=_h(admin_token), timeout=10)

        # Create a fresh patient
        cp = requests.post(f"{API}/patients", json={
            "name": "TEST Aadhaar Pt", "age": 28, "gender": "F", "phone": "9000011111", "department": "General",
        }, headers=_h(admin_token, {"X-Hospital-Id": hid}), timeout=15)
        assert cp.status_code in (200, 201), cp.text
        uhid = cp.json().get("uhid") or cp.json().get("id")
        assert uhid

        # send-otp
        s = requests.post(f"{API}/abdm/abha/aadhaar/send-otp",
                         json={"patient_uhid": uhid, "aadhaar": "123456789012"},
                         headers=_h(admin_token, {"X-Hospital-Id": hid}), timeout=15)
        assert s.status_code == 200, s.text
        sd = s.json()
        assert sd["mode"] == "sandbox"
        assert sd["sandbox_otp"] == "123456"
        txn_id = sd["txn_id"]
        assert txn_id

        # Verify row in db.abdm_otp_sessions
        cli = AsyncIOMotorClient(MONGO_URL)
        try:
            sess = await cli[DB_NAME].abdm_otp_sessions.find_one({"txn_id": txn_id})
        finally:
            cli.close()
        assert sess is not None
        assert sess.get("status") == "OTP_SENT"

        # verify-otp wrong → 400
        bad = requests.post(f"{API}/abdm/abha/aadhaar/verify-otp",
                           json={"patient_uhid": uhid, "txn_id": txn_id, "otp": "000000"},
                           headers=_h(admin_token, {"X-Hospital-Id": hid}), timeout=15)
        assert bad.status_code == 400, bad.text

        # verify-otp correct → 200
        ok = requests.post(f"{API}/abdm/abha/aadhaar/verify-otp",
                          json={"patient_uhid": uhid, "txn_id": txn_id, "otp": "123456"},
                          headers=_h(admin_token, {"X-Hospital-Id": hid}), timeout=15)
        assert ok.status_code == 200, ok.text
        assert ok.json().get("verified") is True

        # create
        c = requests.post(f"{API}/abdm/abha/aadhaar/create",
                         json={"patient_uhid": uhid, "txn_id": txn_id, "health_id": "alice"},
                         headers=_h(admin_token, {"X-Hospital-Id": hid}), timeout=15)
        assert c.status_code == 200, c.text
        cd = c.json()
        assert re.match(r"^\d{2}-\d{4}-\d{4}-\d{4}$", cd["abha_number"]), cd
        assert cd["mode"] == "sandbox+aadhaar"

        # Patient should be updated
        pg = requests.get(f"{API}/patients/{uhid}",
                          headers=_h(admin_token, {"X-Hospital-Id": hid}), timeout=10)
        # Patients endpoint may use uhid or id; try both
        if pg.status_code != 200:
            # search via list
            lst = requests.get(f"{API}/patients", headers=_h(admin_token, {"X-Hospital-Id": hid}), timeout=10)
            assert lst.status_code == 200
            found = next((x for x in lst.json() if x.get("uhid") == uhid), None)
            assert found, "patient not found in list after ABHA create"
            assert found.get("abha_number") == cd["abha_number"]
        else:
            assert pg.json().get("abha_number") == cd["abha_number"]

        # txn cannot be reused
        again = requests.post(f"{API}/abdm/abha/aadhaar/create",
                             json={"patient_uhid": uhid, "txn_id": txn_id},
                             headers=_h(admin_token, {"X-Hospital-Id": hid}), timeout=15)
        assert again.status_code in (400, 412, 409), f"reused txn should fail: {again.status_code} {again.text}"

        # Verify CONSUMED in db
        cli = AsyncIOMotorClient(MONGO_URL)
        try:
            sess2 = await cli[DB_NAME].abdm_otp_sessions.find_one({"txn_id": txn_id})
        finally:
            cli.close()
        assert sess2.get("status") == "CONSUMED"


# ─────── Production mode HTTP 501 on single-call /generate ───────
class TestProductionGenerate501:
    def test_production_mode_returns_501(self, super_token):
        # Create dedicated hospital with production creds
        code = f"PROD-{uuid.uuid4().hex[:4].upper()}"
        r = requests.post(f"{API}/hospitals", json={
            "name": f"TEST Prod {code}", "city": "DEL", "beds": 5, "doctors": 1, "code": code,
            "abdm_enabled": True, "abdm_environment": "production",
            "abdm_client_id": "live-cid", "abdm_client_secret": "live-secret-xyz",
            "hfr_id": "IN9999999999",
        }, headers=_h(super_token), timeout=15)
        assert r.status_code in (200, 201), r.text
        hid = r.json()["id"]
        try:
            # Create a patient via super admin
            cp = requests.post(f"{API}/patients", json={
                "name": "TEST Prod Pt", "age": 40, "gender": "M", "phone": "9000022222", "department": "General",
            }, headers=_h(super_token, {"X-Hospital-Id": hid}), timeout=15)
            assert cp.status_code in (200, 201), cp.text
            uhid = cp.json().get("uhid") or cp.json().get("id")

            g = requests.post(f"{API}/abdm/abha/generate", json={
                "patient_uhid": uhid, "name": "TEST Prod Pt", "dob": "1985-01-01",
                "gender": "M", "mobile": "9000022222",
            }, headers=_h(super_token, {"X-Hospital-Id": hid}), timeout=15)
            assert g.status_code == 501, f"expected 501, got {g.status_code}: {g.text}"
            assert "aadhaar" in g.text.lower()
        finally:
            requests.delete(f"{API}/hospitals/{hid}", headers=_h(super_token), timeout=10)


# ─────── RBAC on GET /api/hospitals/{hid}/abdm ───────
class TestRBACGetAbdm:
    def test_doctor_can_get_own_hospital_abdm(self, doctor_token):
        me = requests.get(f"{API}/auth/me", headers=_h(doctor_token)).json()
        hid = me.get("hospital_id") or "h-meridian-bgl"
        r = requests.get(f"{API}/hospitals/{hid}/abdm", headers=_h(doctor_token), timeout=10)
        assert r.status_code == 200, r.text

    def test_doctor_cannot_get_other_hospital_abdm(self, doctor_token, super_token):
        # Create another hospital
        code = f"OTH-{uuid.uuid4().hex[:4].upper()}"
        r = requests.post(f"{API}/hospitals", json={
            "name": f"TEST Other {code}", "city": "X", "beds": 5, "doctors": 1, "code": code,
        }, headers=_h(super_token), timeout=15)
        assert r.status_code in (200, 201), r.text
        other = r.json()["id"]
        try:
            g = requests.get(f"{API}/hospitals/{other}/abdm",
                             headers=_h(doctor_token), timeout=10)
            assert g.status_code == 403, f"expected 403, got {g.status_code}: {g.text}"
        finally:
            requests.delete(f"{API}/hospitals/{other}", headers=_h(super_token), timeout=10)
