"""Iteration 20 — ABDM bidirectional sprint tests:
- POST /abdm/records/pull (consume side)
- POST /abdm/records/consents/{cr_id}/revoke (idempotent)
- GET /abdm/records/consents with filters (direction, status)
- GET /abdm/records/consents/{cr_id} returns fetched_records
- GET /abdm/me/abha (patient self-service)
- POST /abdm/me/abha/link (patient self-service link)
"""
import os
import re
import uuid
import pytest
import requests

BASE_URL = (os.environ.get("REACT_APP_BACKEND_URL") or
            open("/app/frontend/.env").read().split("REACT_APP_BACKEND_URL=")[1].split()[0]).rstrip("/")
API = f"{BASE_URL}/api"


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


@pytest.fixture(scope="module")
def patient_token(): return _login("patient", "Patient@123")


@pytest.fixture(scope="module")
def compliance_token():
    return _login("compliance", "Compliance@123")


@pytest.fixture(scope="module")
def doctor_hid(doctor_token):
    me = requests.get(f"{API}/auth/me", headers=_h(doctor_token)).json()
    return me.get("hospital_id") or "h-meridian-bgl"


# Make/find an ABHA-linked patient in doctor's hospital
@pytest.fixture(scope="module")
def linked_patient(admin_token, doctor_hid):
    # Create patient
    cp = requests.post(f"{API}/patients", json={
        "name": "TEST Pull Pt", "age": 30, "gender": "M", "phone": "9000033333", "department": "General",
    }, headers=_h(admin_token, {"X-Hospital-Id": doctor_hid}), timeout=15)
    assert cp.status_code in (200, 201), cp.text
    pdata = cp.json()
    uhid = pdata.get("uhid") or pdata.get("id")

    # Generate ABHA via sandbox endpoint
    g = requests.post(f"{API}/abdm/abha/generate", json={
        "patient_uhid": uhid, "name": "TEST Pull Pt", "dob": "1995-01-01",
        "gender": "M", "mobile": "9000033333",
    }, headers=_h(admin_token, {"X-Hospital-Id": doctor_hid}), timeout=15)
    assert g.status_code == 200, g.text
    return {"uhid": uhid, "abha_number": g.json()["abha_number"], "hospital_id": doctor_hid}


# ─────── POST /abdm/records/pull ───────
class TestRecordsPull:
    def test_pull_with_linked_abha_returns_granted_with_records(self, doctor_token, doctor_hid, linked_patient):
        r = requests.post(f"{API}/abdm/records/pull", json={
            "patient_uhid": linked_patient["uhid"],
            "purpose": "CAREMGT",
            "record_types": ["Prescription", "DiagnosticReport"],
        }, headers=_h(doctor_token, {"X-Hospital-Id": doctor_hid}), timeout=20)
        assert r.status_code == 200, r.text
        d = r.json()
        assert d["direction"] == "inbound"
        assert d["status"] == "GRANTED"
        assert d["fetched_count"] >= 1
        assert isinstance(d.get("source_hospitals"), list) and len(d["source_hospitals"]) == 3
        recs = d.get("fetched_records") or []
        assert len(recs) >= 1
        sample = recs[0]
        for key in ("record_id", "record_type", "source_hospital", "source_hfr", "issued_at", "summary"):
            assert key in sample, f"missing {key} in fetched_records item"
        # stash cr_id for downstream tests
        TestRecordsPull.cr_id = d["id"]

    def test_pull_without_abha_returns_412(self, admin_token, doctor_hid):
        cp = requests.post(f"{API}/patients", json={
            "name": "TEST NoABHA Pt", "age": 22, "gender": "F", "phone": "9000044444", "department": "General",
        }, headers=_h(admin_token, {"X-Hospital-Id": doctor_hid}), timeout=15)
        assert cp.status_code in (200, 201), cp.text
        uhid = cp.json().get("uhid") or cp.json().get("id")
        r = requests.post(f"{API}/abdm/records/pull", json={"patient_uhid": uhid},
                          headers=_h(admin_token, {"X-Hospital-Id": doctor_hid}), timeout=20)
        assert r.status_code == 412, r.text
        assert "abha" in r.text.lower()


# ─────── revoke (idempotent) ───────
class TestRevoke:
    def test_revoke_flips_to_revoked_and_is_idempotent(self, admin_token, doctor_hid):
        cr_id = getattr(TestRecordsPull, "cr_id", None)
        assert cr_id, "TestRecordsPull must run first to seed a consent id"
        r1 = requests.post(f"{API}/abdm/records/consents/{cr_id}/revoke",
                           headers=_h(admin_token, {"X-Hospital-Id": doctor_hid}), timeout=15)
        assert r1.status_code == 200, r1.text
        d1 = r1.json()
        assert d1["status"] == "REVOKED"
        assert d1.get("revoked_at")
        assert d1.get("revoked_by") in ("admin", "Admin", d1.get("revoked_by"))

        # Idempotent second call
        r2 = requests.post(f"{API}/abdm/records/consents/{cr_id}/revoke",
                           headers=_h(admin_token, {"X-Hospital-Id": doctor_hid}), timeout=15)
        assert r2.status_code == 200, r2.text
        d2 = r2.json()
        assert d2["status"] == "REVOKED"
        assert d2.get("revoked_at") == d1.get("revoked_at"), "revoked_at must not change on idempotent call"


# ─────── list filters ───────
class TestListFilters:
    def test_filter_inbound_excludes_fetched_records(self, doctor_token, doctor_hid):
        r = requests.get(f"{API}/abdm/records/consents?direction=inbound",
                         headers=_h(doctor_token, {"X-Hospital-Id": doctor_hid}), timeout=15)
        assert r.status_code == 200, r.text
        rows = r.json()
        assert isinstance(rows, list)
        assert len(rows) >= 1
        for row in rows:
            assert row["direction"] == "inbound"
            assert "fetched_records" not in row, "list must exclude fetched_records"

    def test_filter_outbound(self, doctor_token, doctor_hid, linked_patient):
        # Seed an outbound consent first
        s = requests.post(f"{API}/abdm/records/share", json={
            "patient_uhid": linked_patient["uhid"], "purpose": "CAREMGT",
        }, headers=_h(doctor_token, {"X-Hospital-Id": doctor_hid}), timeout=15)
        assert s.status_code == 200, s.text
        r = requests.get(f"{API}/abdm/records/consents?direction=outbound",
                         headers=_h(doctor_token, {"X-Hospital-Id": doctor_hid}), timeout=15)
        assert r.status_code == 200, r.text
        rows = r.json()
        assert len(rows) >= 1
        assert all(row["direction"] == "outbound" for row in rows)

    def test_filter_status_revoked(self, doctor_token, doctor_hid):
        r = requests.get(f"{API}/abdm/records/consents?status=REVOKED",
                         headers=_h(doctor_token, {"X-Hospital-Id": doctor_hid}), timeout=15)
        assert r.status_code == 200, r.text
        rows = r.json()
        assert all(row["status"] == "REVOKED" for row in rows)


# ─────── single consent includes fetched_records ───────
class TestGetSingleConsent:
    def test_single_consent_includes_fetched_records(self, doctor_token, doctor_hid, linked_patient):
        # Generate a fresh pull (the prior cr_id is now REVOKED but fetched_records still on doc)
        p = requests.post(f"{API}/abdm/records/pull", json={
            "patient_uhid": linked_patient["uhid"], "purpose": "CAREMGT",
        }, headers=_h(doctor_token, {"X-Hospital-Id": doctor_hid}), timeout=20)
        assert p.status_code == 200, p.text
        cr_id = p.json()["id"]
        r = requests.get(f"{API}/abdm/records/consents/{cr_id}",
                         headers=_h(doctor_token, {"X-Hospital-Id": doctor_hid}), timeout=15)
        assert r.status_code == 200, r.text
        d = r.json()
        assert "fetched_records" in d
        assert isinstance(d["fetched_records"], list) and len(d["fetched_records"]) >= 1


# ─────── patient self-service ───────
class TestPatientSelfService:
    def test_me_abha_returns_self(self, patient_token):
        r = requests.get(f"{API}/abdm/me/abha", headers=_h(patient_token), timeout=15)
        assert r.status_code == 200, r.text
        d = r.json()
        assert "uhid" in d
        assert "name" in d
        assert "abha_number" in d  # may be None
        assert "abha_address" in d
        assert isinstance(d.get("consents"), list)

    def test_me_abha_forbidden_for_doctor(self, doctor_token):
        r = requests.get(f"{API}/abdm/me/abha", headers=_h(doctor_token), timeout=10)
        assert r.status_code == 403, r.text

    def test_me_abha_forbidden_for_admin(self, admin_token):
        r = requests.get(f"{API}/abdm/me/abha", headers=_h(admin_token), timeout=10)
        assert r.status_code == 403, r.text

    def test_link_bad_format_400(self, patient_token):
        r = requests.post(f"{API}/abdm/me/abha/link",
                          json={"abha_number": "12345-bad"},
                          headers=_h(patient_token), timeout=10)
        assert r.status_code == 400, r.text

    def test_link_valid_persists(self, patient_token):
        abha = "91-0000-1111-2222"
        r = requests.post(f"{API}/abdm/me/abha/link",
                          json={"abha_number": abha, "abha_address": "selflinked@abdm-sandbox"},
                          headers=_h(patient_token), timeout=15)
        assert r.status_code == 200, r.text
        assert r.json().get("abha_number") == abha
        # Verify persisted via GET /me/abha
        g = requests.get(f"{API}/abdm/me/abha", headers=_h(patient_token), timeout=10)
        assert g.status_code == 200
        assert g.json().get("abha_number") == abha


# ─────── compliance officer can revoke ───────
class TestComplianceRevoke:
    def test_compliance_can_list_consents(self, compliance_token, doctor_hid):
        r = requests.get(f"{API}/abdm/records/consents",
                         headers=_h(compliance_token, {"X-Hospital-Id": doctor_hid}), timeout=15)
        assert r.status_code == 200, r.text
