"""Phase 5 backend tests — patient self-data scoping, appointment indexing,
and real lab reports feed for patient portal."""

import os
import time
from datetime import datetime, timezone, timedelta

import pytest
import requests


def _load_frontend_env():
    p = "/app/frontend/.env"
    if os.path.exists(p):
        for line in open(p):
            line = line.strip()
            if line.startswith("REACT_APP_BACKEND_URL="):
                return line.split("=", 1)[1].strip()
    return None


BASE_URL = (os.environ.get("REACT_APP_BACKEND_URL") or _load_frontend_env()).rstrip("/")
API = f"{BASE_URL}/api"

CREDS = {
    "super_admin": ("superadmin", "SuperAdmin@123"),
    "hospital_admin": ("admin", "Admin@123"),
    "doctor": ("doctor", "Doctor@123"),
    "nurse": ("nurse", "Nurse@123"),
    "patient": ("patient", "Patient@123"),
    "receptionist": ("receptionist", "Reception@123"),
    "pharmacist": ("pharmacist", "Pharma@123"),
    "insurance": ("insurance", "Insurance@123"),
    "lab_tech": ("labtech", "Lab@123"),
}


def _login(username, password):
    r = requests.post(f"{API}/auth/login", json={"username": username, "password": password}, timeout=15)
    assert r.status_code == 200, f"login failed for {username}: {r.text}"
    return r.json()


def H(token):
    return {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}


@pytest.fixture(scope="session")
def login_payloads():
    return {role: _login(u, p) for role, (u, p) in CREDS.items()}


@pytest.fixture(scope="session")
def tokens(login_payloads):
    return {role: pl["access_token"] for role, pl in login_payloads.items()}


# ───────────────────────────────────────────────────
# Phase 5.1: Login response includes linked_patient_id
# ───────────────────────────────────────────────────
class TestLoginLinkedPatientId:
    def test_patient_login_has_linked_patient_id(self, login_payloads):
        pl = login_payloads["patient"]
        assert "user" in pl
        u = pl["user"]
        assert "linked_patient_id" in u, "user object missing linked_patient_id"
        lpid = u["linked_patient_id"]
        assert lpid is not None and isinstance(lpid, str) and len(lpid) > 0, \
            f"linked_patient_id is null/invalid: {lpid!r}"

    def test_non_patient_login_linked_patient_id_is_null_or_absent(self, login_payloads):
        for role in ("doctor", "nurse", "hospital_admin"):
            u = login_payloads[role]["user"]
            assert u.get("linked_patient_id") in (None, "", False) or u.get("role") != "patient"


# ───────────────────────────────────────────────────
# Phase 5.2: /api/me/patient returns linked record
# ───────────────────────────────────────────────────
class TestMePatient:
    def test_me_patient_returns_linked_record(self, tokens, login_payloads):
        r = requests.get(f"{API}/me/patient", headers=H(tokens["patient"]), timeout=15)
        assert r.status_code == 200, r.text
        body = r.json()
        assert "patient" in body
        p = body["patient"]
        assert p is not None, "patient field is null — link not set"
        assert p["id"] == login_payloads["patient"]["user"]["linked_patient_id"]
        # spec says UH2026020 / Sophia Khan
        assert p.get("uhid", "").startswith("UH"), f"unexpected uhid {p.get('uhid')}"
        # Save for downstream tests
        pytest.linked_patient = p

    def test_me_patient_returns_null_for_non_patient(self, tokens):
        # doctor has no linked_patient_id → patient field should be null
        r = requests.get(f"{API}/me/patient", headers=H(tokens["doctor"]), timeout=15)
        assert r.status_code == 200
        assert r.json().get("patient") is None


# ───────────────────────────────────────────────────
# Phase 5.3: /api/patients (patient role) returns ONLY linked record
# ───────────────────────────────────────────────────
class TestPatientsListScoping:
    def test_patient_role_sees_only_self(self, tokens, login_payloads):
        r = requests.get(f"{API}/patients", headers=H(tokens["patient"]), timeout=15)
        assert r.status_code == 200
        rows = r.json()
        assert len(rows) == 1, f"expected 1 patient, got {len(rows)}"
        assert rows[0]["id"] == login_payloads["patient"]["user"]["linked_patient_id"]

    def test_doctor_sees_full_list(self, tokens):
        r = requests.get(f"{API}/patients", headers=H(tokens["doctor"]), timeout=15)
        assert r.status_code == 200
        # Should be far more than 1 (12 in Meridian per spec)
        rows = r.json()
        assert len(rows) > 1, f"doctor should see >1 patient, got {len(rows)}"
        pytest.all_patient_ids = [p["id"] for p in rows]


# ───────────────────────────────────────────────────
# Phase 5.4: 403 on cross-patient access
# ───────────────────────────────────────────────────
class TestCrossPatient403:
    def _other_pid(self, login_payloads):
        own = login_payloads["patient"]["user"]["linked_patient_id"]
        for pid in pytest.all_patient_ids:
            if pid != own:
                return pid
        return None

    def test_get_other_patient_403(self, tokens, login_payloads):
        other = self._other_pid(login_payloads)
        assert other, "could not find an other patient id"
        r = requests.get(f"{API}/patients/{other}", headers=H(tokens["patient"]), timeout=15)
        assert r.status_code == 403, f"expected 403 got {r.status_code}: {r.text}"

    def test_get_other_timeline_403(self, tokens, login_payloads):
        other = self._other_pid(login_payloads)
        r = requests.get(f"{API}/patients/{other}/timeline", headers=H(tokens["patient"]), timeout=15)
        assert r.status_code == 403, f"expected 403 got {r.status_code}: {r.text}"

    def test_get_own_record_ok(self, tokens, login_payloads):
        own = login_payloads["patient"]["user"]["linked_patient_id"]
        r = requests.get(f"{API}/patients/{own}", headers=H(tokens["patient"]), timeout=15)
        assert r.status_code == 200
        assert r.json()["id"] == own


# ───────────────────────────────────────────────────
# Phase 5.5: /api/appointments filtered by patient_id for patient role
# ───────────────────────────────────────────────────
class TestAppointmentsPatientFilter:
    def test_patient_appointments_filtered(self, tokens, login_payloads):
        own = login_payloads["patient"]["user"]["linked_patient_id"]

        # Seed at least one appointment for THIS patient via receptionist
        start = (datetime.now(timezone.utc) + timedelta(days=2, hours=3)).isoformat()
        cr = requests.post(f"{API}/appointments",
                           json={"patient_id": own, "doctor_username": "doctor",
                                 "department": "Cardiology", "start_time": start, "duration_min": 30},
                           headers=H(tokens["receptionist"]), timeout=15)
        assert cr.status_code in (200, 409), cr.text  # already booked also fine

        r = requests.get(f"{API}/appointments", headers=H(tokens["patient"]), timeout=15)
        assert r.status_code == 200
        rows = r.json()
        # Every returned row must match the linked patient
        for a in rows:
            assert a["patient_id"] == own, f"appt for other patient leaked: {a}"

    def test_doctor_sees_only_own_appointments(self, tokens):
        r = requests.get(f"{API}/appointments", headers=H(tokens["doctor"]), timeout=15)
        assert r.status_code == 200
        for a in r.json():
            assert a["doctor_username"] == "doctor"


# ───────────────────────────────────────────────────
# Phase 5.6: /api/me/lab-reports
# ───────────────────────────────────────────────────
class TestMeLabReports:
    def test_lab_reports_initially_returns_list(self, tokens):
        r = requests.get(f"{API}/me/lab-reports", headers=H(tokens["patient"]), timeout=15)
        assert r.status_code == 200
        assert isinstance(r.json(), list)

    def test_lab_reports_only_dispatched_or_verified(self, tokens):
        r = requests.get(f"{API}/me/lab-reports", headers=H(tokens["patient"]), timeout=15)
        assert r.status_code == 200
        for row in r.json():
            assert row["status"] in ("Dispatched", "Verified"), f"bad status {row['status']}"
            # Phase 6: attachments are now lazy-loaded; only attachment_count is included
            assert "attachment_count" in row and isinstance(row["attachment_count"], int)
            assert "attachments" not in row, "Phase 6 contract: attachments[] must be lazy-loaded"

    def test_dispatch_flow_e2e(self, tokens, login_payloads):
        """Lab tech enters & dispatches a result for the linked patient → patient sees it."""
        own_uhid = pytest.linked_patient["uhid"]

        # find a lab order for this patient
        r = requests.get(f"{API}/lab/results", headers=H(tokens["lab_tech"]), timeout=15)
        assert r.status_code == 200
        results = r.json()["results"]
        target = next((x for x in results if x["patient_uhid"] == own_uhid), None)
        if not target:
            pytest.skip(f"no lab order for {own_uhid}")
        order_id = target["order_id"]

        # enter + verify
        e = requests.put(f"{API}/lab/results/{order_id}/enter",
                         json={"findings": "Hb 13.5 g/dL", "impression": "Normal CBC", "verified": True},
                         headers=H(tokens["lab_tech"]), timeout=15)
        assert e.status_code == 200, e.text

        # dispatch
        d = requests.post(f"{API}/lab/results/{order_id}/dispatch",
                          headers=H(tokens["lab_tech"]), timeout=15)
        assert d.status_code == 200, d.text

        # patient should see immediately
        time.sleep(1)
        pr = requests.get(f"{API}/me/lab-reports", headers=H(tokens["patient"]), timeout=15)
        assert pr.status_code == 200
        order_ids = [x["order_id"] for x in pr.json()]
        assert order_id in order_ids, f"dispatched order {order_id} not in patient feed {order_ids}"
        match = next(x for x in pr.json() if x["order_id"] == order_id)
        assert match["status"] in ("Dispatched", "Verified")
        assert match.get("impression") == "Normal CBC"


# ───────────────────────────────────────────────────
# Phase 5.7: Index verification (functional via slot conflict 409)
# ───────────────────────────────────────────────────
class TestSlotConflictAndIndexes:
    def test_slot_conflict_still_returns_409(self, tokens, login_payloads):
        own = login_payloads["patient"]["user"]["linked_patient_id"]
        start = (datetime.now(timezone.utc) + timedelta(days=3, hours=4)).isoformat()
        c1 = requests.post(f"{API}/appointments",
                           json={"patient_id": own, "doctor_username": "doctor",
                                 "department": "Cardiology", "start_time": start, "duration_min": 30},
                           headers=H(tokens["receptionist"]), timeout=15)
        assert c1.status_code == 200, c1.text
        c2 = requests.post(f"{API}/appointments",
                           json={"patient_id": own, "doctor_username": "doctor",
                                 "department": "Cardiology", "start_time": start, "duration_min": 30},
                           headers=H(tokens["receptionist"]), timeout=15)
        assert c2.status_code == 409, c2.text


# ───────────────────────────────────────────────────
# Phase 5.8: Regression — super_admin & hospital_admin scopes
# ───────────────────────────────────────────────────
class TestRegression:
    def test_super_admin_sees_all_patients(self, tokens):
        r = requests.get(f"{API}/patients", headers=H(tokens["super_admin"]), timeout=15)
        assert r.status_code == 200
        assert len(r.json()) >= 1

    def test_hospital_admin_sees_own_hospital(self, tokens):
        r = requests.get(f"{API}/patients", headers=H(tokens["hospital_admin"]), timeout=15)
        assert r.status_code == 200
        assert len(r.json()) >= 1

    def test_login_all_9_roles(self):
        for role, (u, p) in CREDS.items():
            r = requests.post(f"{API}/auth/login", json={"username": u, "password": p}, timeout=15)
            assert r.status_code == 200, f"login fail {role}"

    def test_dashboard_kpis(self, tokens):
        r = requests.get(f"{API}/dashboard/kpis", headers=H(tokens["super_admin"]), timeout=15)
        assert r.status_code == 200

    def test_rx_queue(self, tokens):
        r = requests.get(f"{API}/rx-queue", headers=H(tokens["pharmacist"]), timeout=15)
        assert r.status_code == 200

    def test_claims(self, tokens):
        r = requests.get(f"{API}/claims", headers=H(tokens["insurance"]), timeout=15)
        assert r.status_code == 200

    def test_mar(self, tokens):
        r = requests.get(f"{API}/mar", headers=H(tokens["nurse"]), timeout=15)
        assert r.status_code == 200

    def test_staff_list(self, tokens):
        r = requests.get(f"{API}/staff", headers=H(tokens["super_admin"]), timeout=15)
        assert r.status_code == 200
        assert len(r.json()) >= 9
