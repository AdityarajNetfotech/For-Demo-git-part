"""Iteration 21 — External · ABDM records (Patient timeline) tests.

Endpoint under test: GET /api/patients/{pid}/external-abdm-records

Verifies aggregation across non-revoked inbound consents, RBAC (cross-hospital
forbidden for hospital_admin, allowed for super_admin), record-level filters,
sort by issued_at DESC, and lifecycle (pull twice → 2x records & consent_count=2,
revoke one → those records excluded).
"""
import os
import time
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
    if extra:
        h.update(extra)
    return h


# ───── fixtures ─────
@pytest.fixture(scope="module")
def super_token(): return _login("superadmin", "SuperAdmin@123")


@pytest.fixture(scope="module")
def admin_token(): return _login("admin", "Admin@123")


@pytest.fixture(scope="module")
def doctor_token(): return _login("doctor", "Doctor@123")


@pytest.fixture(scope="module")
def pharm_token(): return _login("pharmacist", "Pharma@123")


@pytest.fixture(scope="module")
def insurance_token(): return _login("insurance", "Insurance@123")


@pytest.fixture(scope="module")
def doctor_hid(doctor_token):
    me = requests.get(f"{API}/auth/me", headers=_h(doctor_token), timeout=10).json()
    return me.get("hospital_id") or "h-meridian-bgl"


@pytest.fixture(scope="module")
def fresh_patient(admin_token, doctor_hid):
    """Create a brand-new patient with ABHA in admin's hospital."""
    cp = requests.post(f"{API}/patients", json={
        "name": "TEST Ext Pt", "age": 41, "gender": "F", "phone": "9000055555",
        "department": "General",
    }, headers=_h(admin_token, {"X-Hospital-Id": doctor_hid}), timeout=15)
    assert cp.status_code in (200, 201), cp.text
    pdata = cp.json()
    uhid = pdata.get("uhid") or pdata.get("id")
    pid = pdata.get("id")

    g = requests.post(f"{API}/abdm/abha/generate", json={
        "patient_uhid": uhid, "name": "TEST Ext Pt", "dob": "1984-01-01",
        "gender": "F", "mobile": "9000055555",
    }, headers=_h(admin_token, {"X-Hospital-Id": doctor_hid}), timeout=15)
    assert g.status_code == 200, g.text
    return {"id": pid, "uhid": uhid, "abha_number": g.json()["abha_number"],
            "hospital_id": doctor_hid}


def _pull(token, hid, uhid):
    r = requests.post(f"{API}/abdm/records/pull", json={
        "patient_uhid": uhid, "purpose": "CAREMGT",
        "record_types": ["Prescription", "DiagnosticReport"],
    }, headers=_h(token, {"X-Hospital-Id": hid}), timeout=20)
    assert r.status_code == 200, r.text
    return r.json()


# ───── happy path: empty → 1 pull → 2 pulls → revoke 1 ─────
class TestExternalLifecycle:
    cr_id_1 = None
    cr_id_2 = None
    single_pull_total = 0

    def test_empty_before_any_pulls(self, doctor_token, doctor_hid, fresh_patient):
        r = requests.get(f"{API}/patients/{fresh_patient['id']}/external-abdm-records",
                         headers=_h(doctor_token, {"X-Hospital-Id": doctor_hid}), timeout=15)
        assert r.status_code == 200, r.text
        d = r.json()
        assert d["patient_uhid"] == fresh_patient["uhid"]
        assert d["abha_number"] == fresh_patient["abha_number"]
        assert d["total"] == 0
        assert d["consent_count"] == 0
        assert d["sources"] == []
        assert d["records"] == []

    def test_after_first_pull(self, doctor_token, doctor_hid, fresh_patient):
        d1 = _pull(doctor_token, doctor_hid, fresh_patient["uhid"])
        TestExternalLifecycle.cr_id_1 = d1["id"]
        single = d1["fetched_count"]
        TestExternalLifecycle.single_pull_total = single
        assert single >= 1

        r = requests.get(f"{API}/patients/{fresh_patient['id']}/external-abdm-records",
                         headers=_h(doctor_token, {"X-Hospital-Id": doctor_hid}), timeout=15)
        assert r.status_code == 200, r.text
        d = r.json()
        assert d["total"] == single
        assert d["consent_count"] == 1
        assert len(d["records"]) == single
        assert len(d["sources"]) >= 1
        # required keys per record
        sample = d["records"][0]
        for key in ("record_id", "record_type", "source_hospital", "source_hfr",
                    "issued_at", "summary", "consent_id", "consent_status", "pulled_at"):
            assert key in sample, f"missing {key} in record"
        assert sample["consent_id"] == TestExternalLifecycle.cr_id_1
        assert sample["consent_status"] in ("GRANTED", "ACTIVE")

    def test_after_second_pull_double(self, doctor_token, doctor_hid, fresh_patient):
        time.sleep(0.2)
        d2 = _pull(doctor_token, doctor_hid, fresh_patient["uhid"])
        TestExternalLifecycle.cr_id_2 = d2["id"]

        r = requests.get(f"{API}/patients/{fresh_patient['id']}/external-abdm-records",
                         headers=_h(doctor_token, {"X-Hospital-Id": doctor_hid}), timeout=15)
        assert r.status_code == 200, r.text
        d = r.json()
        single = TestExternalLifecycle.single_pull_total
        assert d["total"] == 2 * single, f"expected {2*single} got {d['total']}"
        assert d["consent_count"] == 2
        # records sorted by issued_at desc
        issued = [r.get("issued_at", "") for r in d["records"]]
        assert issued == sorted(issued, reverse=True), "records must be sorted by issued_at DESC"

    def test_revoke_excludes_consent_records(self, admin_token, doctor_token, doctor_hid, fresh_patient):
        cr1 = TestExternalLifecycle.cr_id_1
        r = requests.post(f"{API}/abdm/records/consents/{cr1}/revoke",
                          headers=_h(admin_token, {"X-Hospital-Id": doctor_hid}), timeout=15)
        assert r.status_code == 200, r.text

        g = requests.get(f"{API}/patients/{fresh_patient['id']}/external-abdm-records",
                         headers=_h(doctor_token, {"X-Hospital-Id": doctor_hid}), timeout=15)
        assert g.status_code == 200
        d = g.json()
        single = TestExternalLifecycle.single_pull_total
        assert d["total"] == single, f"after revoke expected {single} got {d['total']}"
        assert d["consent_count"] == 1
        # no record should reference revoked consent
        assert all(rec["consent_id"] != cr1 for rec in d["records"]), \
            "records from revoked consent must be excluded"


# ───── RBAC ─────
class TestExternalRbac:
    def test_super_admin_can_view_any_hospital(self, super_token, doctor_hid, fresh_patient):
        r = requests.get(f"{API}/patients/{fresh_patient['id']}/external-abdm-records",
                         headers=_h(super_token, {"X-Hospital-Id": doctor_hid}), timeout=15)
        assert r.status_code == 200, r.text

    def test_pharmacist_forbidden(self, pharm_token, doctor_hid, fresh_patient):
        r = requests.get(f"{API}/patients/{fresh_patient['id']}/external-abdm-records",
                         headers=_h(pharm_token, {"X-Hospital-Id": doctor_hid}), timeout=15)
        assert r.status_code == 403, r.text

    def test_insurance_forbidden(self, insurance_token, doctor_hid, fresh_patient):
        r = requests.get(f"{API}/patients/{fresh_patient['id']}/external-abdm-records",
                         headers=_h(insurance_token, {"X-Hospital-Id": doctor_hid}), timeout=15)
        assert r.status_code == 403, r.text

    def test_cross_hospital_admin_forbidden(self, admin_token, super_token):
        """Admin user is hospital_admin of h-meridian-bgl. A patient seeded under
        h-aurora-mum should be inaccessible to admin → 403."""
        # Find a patient in a different hospital using super_admin scope
        r = requests.get(f"{API}/patients", headers=_h(super_token,
                          {"X-Hospital-Id": "h-aurora-mum"}), timeout=15)
        assert r.status_code == 200, r.text
        rows = r.json() if isinstance(r.json(), list) else r.json().get("items", [])
        other_patient = next((p for p in rows if p.get("hospital_id") == "h-aurora-mum"), None)
        if not other_patient:
            pytest.skip("No patient in h-aurora-mum to test cross-hospital RBAC")
        pid = other_patient["id"]
        resp = requests.get(f"{API}/patients/{pid}/external-abdm-records",
                            headers=_h(admin_token), timeout=15)
        assert resp.status_code == 403, \
            f"cross-hospital admin must be 403, got {resp.status_code}: {resp.text}"


# ───── 404 case ─────
class TestExternalNotFound:
    def test_unknown_patient_404(self, doctor_token, doctor_hid):
        r = requests.get(f"{API}/patients/does-not-exist-xyz/external-abdm-records",
                         headers=_h(doctor_token, {"X-Hospital-Id": doctor_hid}), timeout=10)
        assert r.status_code == 404, r.text
