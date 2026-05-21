"""ABDM (Ayushman Bharat Digital Mission) integration tests.

Covers:
- Super admin can create a hospital with ABDM enabled (POST /api/hospitals)
- Hospital admin/Super admin can read/update their hospital's ABDM config
- Hospital admin cannot read another hospital's ABDM config (403)
- Production env validation (missing client creds)
- ABHA generate flow (sandbox) + idempotency
- Consent share + list
"""
import os
import uuid
import pytest
import requests

BASE_URL = (os.environ.get("REACT_APP_BACKEND_URL") or open("/app/frontend/.env").read().split("REACT_APP_BACKEND_URL=")[1].split()[0]).rstrip("/")
API = f"{BASE_URL}/api"


def _login(username: str, password: str) -> str:
    r = requests.post(f"{API}/auth/login", json={"username": username, "password": password}, timeout=15)
    assert r.status_code == 200, f"login failed {username}: {r.status_code} {r.text}"
    return r.json()["access_token"]


@pytest.fixture(scope="module")
def super_token():
    return _login("superadmin", "SuperAdmin@123")


@pytest.fixture(scope="module")
def admin_token():
    return _login("admin", "Admin@123")


def _h(tok, extra=None):
    h = {"Authorization": f"Bearer {tok}", "Content-Type": "application/json"}
    if extra:
        h.update(extra)
    return h


# ─────── Super Admin: create hospital with ABDM enabled ───────
class TestProvisionHospitalABDM:
    def test_create_hospital_with_abdm_sandbox(self, super_token):
        code = f"ABDM-T-{uuid.uuid4().hex[:5].upper()}"
        payload = {
            "name": f"TEST ABDM Hospital {code}",
            "city": "Bengaluru",
            "beds": 50,
            "doctors": 5,
            "code": code,
            "plan": "Professional",
            "abdm_enabled": True,
            "hfr_id": "IN1234567890",
            "hpr_id": "dr.test@hpr",
            "abdm_environment": "sandbox",
        }
        r = requests.post(f"{API}/hospitals", json=payload, headers=_h(super_token), timeout=15)
        assert r.status_code in (200, 201), r.text
        data = r.json()
        assert data["abdm_enabled"] is True
        assert data["hfr_id"] == "IN1234567890"
        assert data["abdm_environment"] == "sandbox"
        assert data["id"].startswith("h-")
        TestProvisionHospitalABDM.created_id = data["id"]

        # Verify it shows up on list
        r2 = requests.get(f"{API}/hospitals", headers=_h(super_token), timeout=15)
        assert r2.status_code == 200
        ids = [h["id"] for h in r2.json()]
        assert data["id"] in ids

    def test_cleanup(self, super_token):
        hid = getattr(TestProvisionHospitalABDM, "created_id", None)
        if hid:
            requests.delete(f"{API}/hospitals/{hid}", headers=_h(super_token), timeout=15)


# ─────── Hospital Admin: GET/PUT own hospital ABDM ───────
class TestHospitalAdminABDMConfig:
    def test_admin_get_own_abdm(self, admin_token):
        # admin's hospital_id should be h-meridian-bgl per test creds
        r = requests.get(f"{API}/auth/me", headers=_h(admin_token), timeout=10)
        assert r.status_code == 200, r.text
        me = r.json()
        hid = me.get("hospital_id") or "h-meridian-bgl"
        TestHospitalAdminABDMConfig.hid = hid

        r = requests.get(f"{API}/hospitals/{hid}/abdm", headers=_h(admin_token), timeout=10)
        assert r.status_code == 200, r.text
        body = r.json()
        assert "abdm_enabled" in body
        assert "abdm_environment" in body
        assert "client_id_set" in body

    def test_admin_put_own_abdm_sandbox(self, admin_token):
        hid = TestHospitalAdminABDMConfig.hid
        payload = {
            "abdm_enabled": True,
            "hfr_id": "IN9876543210",
            "hpr_id": "admin.test@hpr",
            "abdm_environment": "sandbox",
        }
        r = requests.put(f"{API}/hospitals/{hid}/abdm", json=payload, headers=_h(admin_token), timeout=15)
        assert r.status_code == 200, r.text
        # verify GET reflects
        r2 = requests.get(f"{API}/hospitals/{hid}/abdm", headers=_h(admin_token), timeout=10)
        assert r2.status_code == 200
        d = r2.json()
        assert d["abdm_enabled"] is True
        assert d["hfr_id"] == "IN9876543210"
        assert d["abdm_environment"] == "sandbox"

    def test_admin_put_invalid_hfr_returns_400(self, admin_token):
        hid = TestHospitalAdminABDMConfig.hid
        r = requests.put(
            f"{API}/hospitals/{hid}/abdm",
            json={"abdm_enabled": True, "hfr_id": "BAD-ID", "abdm_environment": "sandbox"},
            headers=_h(admin_token), timeout=10,
        )
        assert r.status_code == 400, r.text

    def test_admin_put_production_without_creds_returns_400(self, admin_token):
        hid = TestHospitalAdminABDMConfig.hid
        r = requests.put(
            f"{API}/hospitals/{hid}/abdm",
            json={"abdm_enabled": True, "abdm_environment": "production"},
            headers=_h(admin_token), timeout=10,
        )
        assert r.status_code == 400, r.text

    def test_admin_cannot_access_other_hospital_abdm(self, admin_token, super_token):
        # Create another hospital as super_admin
        code = f"OTHER-{uuid.uuid4().hex[:4].upper()}"
        r = requests.post(
            f"{API}/hospitals",
            json={"name": f"TEST Other {code}", "city": "X", "beds": 10, "doctors": 1, "code": code},
            headers=_h(super_token), timeout=15,
        )
        assert r.status_code in (200, 201), r.text
        other_id = r.json()["id"]
        try:
            r2 = requests.get(f"{API}/hospitals/{other_id}/abdm", headers=_h(admin_token), timeout=10)
            assert r2.status_code == 403, r2.text
            r3 = requests.put(
                f"{API}/hospitals/{other_id}/abdm",
                json={"abdm_enabled": True, "abdm_environment": "sandbox"},
                headers=_h(admin_token), timeout=10,
            )
            assert r3.status_code == 403, r3.text
        finally:
            requests.delete(f"{API}/hospitals/{other_id}", headers=_h(super_token), timeout=10)


# ─────── ABHA generation flow ───────
class TestABHAFlow:
    def test_abha_generate_sandbox_and_idempotent(self, admin_token):
        # Ensure ABDM enabled on admin's hospital (sandbox)
        me = requests.get(f"{API}/auth/me", headers=_h(admin_token)).json()
        hid = me.get("hospital_id") or "h-meridian-bgl"
        requests.put(
            f"{API}/hospitals/{hid}/abdm",
            json={"abdm_enabled": True, "abdm_environment": "sandbox", "hfr_id": "IN1111111111"},
            headers=_h(admin_token), timeout=10,
        )

        # Create a patient
        r = requests.post(
            f"{API}/patients",
            json={"name": "TEST ABHA Patient", "age": 30, "gender": "M", "phone": "9999999999", "department": "General"},
            headers=_h(admin_token, {"X-Hospital-Id": hid}), timeout=15,
        )
        assert r.status_code in (200, 201), r.text
        patient = r.json()
        uhid = patient.get("uhid") or patient.get("id")
        assert uhid

        # First ABHA generate
        body = {"patient_uhid": uhid, "name": "TEST ABHA Patient", "dob": "1995-01-01",
                "gender": "M", "mobile": "9999999999"}
        r1 = requests.post(f"{API}/abdm/abha/generate", json=body,
                           headers=_h(admin_token, {"X-Hospital-Id": hid}), timeout=15)
        assert r1.status_code == 200, r1.text
        d1 = r1.json()
        import re
        assert re.match(r"^\d{2}-\d{4}-\d{4}-\d{4}$", d1["abha_number"]), d1
        assert d1["mode"] == "sandbox"
        assert d1["existing"] is False

        # Second call → existing
        r2 = requests.post(f"{API}/abdm/abha/generate", json=body,
                           headers=_h(admin_token, {"X-Hospital-Id": hid}), timeout=15)
        assert r2.status_code == 200, r2.text
        d2 = r2.json()
        assert d2["existing"] is True
        assert d2["abha_number"] == d1["abha_number"]

        TestABHAFlow.uhid = uhid
        TestABHAFlow.hid = hid

    def test_consent_share_and_list(self, admin_token):
        uhid = getattr(TestABHAFlow, "uhid", None)
        hid = getattr(TestABHAFlow, "hid", None)
        if not uhid:
            pytest.skip("prior test did not create a patient")
        r = requests.post(
            f"{API}/abdm/records/share",
            json={"patient_uhid": uhid, "purpose": "CAREMGT", "record_types": ["Prescription"]},
            headers=_h(admin_token, {"X-Hospital-Id": hid}), timeout=15,
        )
        assert r.status_code == 200, r.text
        c = r.json()
        assert c["id"].startswith("CR-")
        assert c["patient_uhid"] == uhid

        r2 = requests.get(f"{API}/abdm/records/consents",
                          headers=_h(admin_token, {"X-Hospital-Id": hid}), timeout=15)
        assert r2.status_code == 200
        rows = r2.json()
        assert any(x["id"] == c["id"] for x in rows)


# ─────── Super admin sees all hospitals ABDM ───────
class TestSuperAdminMultiHospital:
    def test_super_admin_get_any_abdm(self, super_token):
        r = requests.get(f"{API}/hospitals", headers=_h(super_token), timeout=10)
        assert r.status_code == 200
        hospitals = r.json()
        assert len(hospitals) >= 1
        any_hid = hospitals[0]["id"]
        r2 = requests.get(f"{API}/hospitals/{any_hid}/abdm", headers=_h(super_token), timeout=10)
        assert r2.status_code == 200
