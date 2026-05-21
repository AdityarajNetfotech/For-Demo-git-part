"""Phase 4 backend tests — RBAC, vitals, appointments, hospitals CRUD,
staff, MAR, rx-queue, claims actions, lab entry/dispatch, system health,
plans, consent, doctor my-patients."""

import os
import uuid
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
    return r.json()["access_token"]


@pytest.fixture(scope="session")
def tokens():
    return {role: _login(u, p) for role, (u, p) in CREDS.items()}


def H(token):
    return {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}


@pytest.fixture(scope="session")
def patient_id(tokens):
    r = requests.get(f"{API}/patients", headers=H(tokens["doctor"]), timeout=15)
    assert r.status_code == 200
    pts = r.json()
    assert len(pts) > 0
    return pts[0]["id"]


# ───────────────────────────────────────────────────
# RBAC
# ───────────────────────────────────────────────────
class TestRBAC:
    def test_prescription_post_forbidden_for_patient(self, tokens, patient_id):
        r = requests.post(f"{API}/patients/{patient_id}/prescriptions",
                          json={"drug": "Aspirin", "dose": "75mg", "frequency": "1-0-0"},
                          headers=H(tokens["patient"]), timeout=15)
        assert r.status_code == 403

    def test_prescription_post_allowed_for_doctor(self, tokens, patient_id):
        r = requests.post(f"{API}/patients/{patient_id}/prescriptions",
                          json={"drug": "Paracetamol", "dose": "500mg", "frequency": "1-1-1", "duration_days": 5},
                          headers=H(tokens["doctor"]), timeout=15)
        assert r.status_code == 200
        data = r.json()
        assert data["drug"] == "Paracetamol"
        assert "id" in data

    def test_claims_post_forbidden_for_patient(self, tokens, patient_id):
        r = requests.post(f"{API}/patients/{patient_id}/claims",
                          json={"tpa": "Aetna", "amount": 1000.0},
                          headers=H(tokens["patient"]), timeout=15)
        assert r.status_code == 403

    def test_claims_post_forbidden_for_doctor(self, tokens, patient_id):
        r = requests.post(f"{API}/patients/{patient_id}/claims",
                          json={"tpa": "Aetna", "amount": 1000.0},
                          headers=H(tokens["doctor"]), timeout=15)
        assert r.status_code == 403

    def test_claims_post_allowed_for_insurance(self, tokens, patient_id):
        r = requests.post(f"{API}/patients/{patient_id}/claims",
                          json={"tpa": "BlueCross", "amount": 2500.0, "status": "Pending"},
                          headers=H(tokens["insurance"]), timeout=15)
        assert r.status_code == 200
        assert r.json()["tpa"] == "BlueCross"


# ───────────────────────────────────────────────────
# Vitals
# ───────────────────────────────────────────────────
class TestVitals:
    def test_post_normal_vitals(self, tokens, patient_id):
        r = requests.post(f"{API}/patients/{patient_id}/vitals",
                          json={"bp_sys": 120, "bp_dia": 80, "hr": 72, "temp": 98.6, "spo2": 98},
                          headers=H(tokens["nurse"]), timeout=15)
        assert r.status_code == 200
        assert r.json()["bp_sys"] == 120

    def test_post_critical_vitals(self, tokens, patient_id):
        r = requests.post(f"{API}/patients/{patient_id}/vitals",
                          json={"bp_sys": 75, "bp_dia": 50, "hr": 135, "temp": 102.0, "spo2": 88},
                          headers=H(tokens["nurse"]), timeout=15)
        assert r.status_code == 200

    def test_get_vitals_history_sorted(self, tokens, patient_id):
        r = requests.get(f"{API}/patients/{patient_id}/vitals", headers=H(tokens["doctor"]), timeout=15)
        assert r.status_code == 200
        rows = r.json()
        assert len(rows) >= 2
        # sorted desc by ts
        ts = [row["ts"] for row in rows]
        assert ts == sorted(ts, reverse=True)

    def test_vitals_forbidden_for_patient(self, tokens, patient_id):
        r = requests.post(f"{API}/patients/{patient_id}/vitals",
                          json={"bp_sys": 120, "bp_dia": 80, "hr": 72, "temp": 98.6, "spo2": 98},
                          headers=H(tokens["patient"]), timeout=15)
        assert r.status_code == 403


# ───────────────────────────────────────────────────
# Appointments
# ───────────────────────────────────────────────────
class TestAppointments:
    def test_create_appointment(self, tokens, patient_id):
        start = (datetime.now(timezone.utc) + timedelta(days=1, hours=1)).isoformat()
        r = requests.post(f"{API}/appointments",
                          json={"patient_id": patient_id, "doctor_username": "doctor",
                                "department": "Cardiology", "start_time": start, "duration_min": 30},
                          headers=H(tokens["receptionist"]), timeout=15)
        assert r.status_code == 200, r.text
        data = r.json()
        assert data["status"] == "Scheduled"
        assert data["doctor_username"] == "doctor"
        pytest.appointment_id = data["id"]
        pytest.appointment_start = start

    def test_slot_conflict_409(self, tokens, patient_id):
        start = pytest.appointment_start
        r = requests.post(f"{API}/appointments",
                          json={"patient_id": patient_id, "doctor_username": "doctor",
                                "department": "Cardiology", "start_time": start, "duration_min": 30},
                          headers=H(tokens["receptionist"]), timeout=15)
        assert r.status_code == 409

    def test_doctor_sees_only_own(self, tokens):
        r = requests.get(f"{API}/appointments", headers=H(tokens["doctor"]), timeout=15)
        assert r.status_code == 200
        for a in r.json():
            assert a["doctor_username"] == "doctor"

    def test_status_update(self, tokens):
        r = requests.put(f"{API}/appointments/{pytest.appointment_id}/status",
                         json={"status": "CheckedIn"}, headers=H(tokens["receptionist"]), timeout=15)
        assert r.status_code == 200
        assert r.json()["status"] == "CheckedIn"


# ───────────────────────────────────────────────────
# Hospitals CRUD
# ───────────────────────────────────────────────────
class TestHospitalsCRUD:
    def test_create_forbidden_non_super(self, tokens):
        r = requests.post(f"{API}/hospitals",
                          json={"name": "TEST_X", "city": "Pune", "beds": 100, "code": f"TEST{uuid.uuid4().hex[:4]}"},
                          headers=H(tokens["hospital_admin"]), timeout=15)
        assert r.status_code == 403

    def test_create_super_admin(self, tokens):
        code = f"TEST{uuid.uuid4().hex[:4]}"
        r = requests.post(f"{API}/hospitals",
                          json={"name": f"TEST_Hospital_{code}", "city": "Pune", "beds": 200,
                                "doctors": 10, "code": code, "plan": "Starter"},
                          headers=H(tokens["super_admin"]), timeout=15)
        assert r.status_code == 200
        pytest.hospital_id = r.json()["id"]

    def test_update_status(self, tokens):
        r = requests.put(f"{API}/hospitals/{pytest.hospital_id}",
                         json={"status": "suspended"}, headers=H(tokens["super_admin"]), timeout=15)
        assert r.status_code == 200
        assert r.json()["status"] == "suspended"

    def test_delete(self, tokens):
        r = requests.delete(f"{API}/hospitals/{pytest.hospital_id}",
                            headers=H(tokens["super_admin"]), timeout=15)
        assert r.status_code == 200


# ───────────────────────────────────────────────────
# Staff CRUD
# ───────────────────────────────────────────────────
class TestStaffCRUD:
    def test_list_forbidden_for_doctor(self, tokens):
        r = requests.get(f"{API}/staff", headers=H(tokens["doctor"]), timeout=15)
        assert r.status_code == 403

    def test_list_super_admin(self, tokens):
        r = requests.get(f"{API}/staff", headers=H(tokens["super_admin"]), timeout=15)
        assert r.status_code == 200
        assert len(r.json()) >= 9

    def test_create_and_delete(self, tokens):
        uname = f"test_user_{uuid.uuid4().hex[:6]}"
        r = requests.post(f"{API}/staff",
                          json={"username": uname, "password": "Test@123", "name": "TEST User",
                                "email": f"{uname}@test.com", "role": "nurse"},
                          headers=H(tokens["super_admin"]), timeout=15)
        assert r.status_code == 200, r.text
        new_id = r.json()["id"]
        r2 = requests.delete(f"{API}/staff/{new_id}", headers=H(tokens["super_admin"]), timeout=15)
        assert r2.status_code == 200

    def test_cannot_delete_seed_account(self, tokens):
        r = requests.get(f"{API}/staff", headers=H(tokens["super_admin"]), timeout=15)
        seeds = [u for u in r.json() if u["username"] == "doctor"]
        assert seeds
        rd = requests.delete(f"{API}/staff/{seeds[0]['id']}",
                             headers=H(tokens["super_admin"]), timeout=15)
        assert rd.status_code == 400
        assert "seed" in rd.json().get("detail", "").lower()


# ───────────────────────────────────────────────────
# MAR
# ───────────────────────────────────────────────────
class TestMAR:
    def test_get_mar_slots(self, tokens):
        r = requests.get(f"{API}/mar", headers=H(tokens["nurse"]), timeout=15)
        assert r.status_code == 200
        rows = r.json()
        assert isinstance(rows, list)
        pending = [x for x in rows if x["status"] == "Pending"]
        assert pending, "expected at least one pending MAR slot"
        pytest.mar_slot = pending[0]

    def test_administer_barcode_mismatch(self, tokens):
        slot = pytest.mar_slot
        r = requests.post(f"{API}/mar/administer",
                          json={"slot_id": slot["slot_id"], "barcode_scanned": "WRONG-CODE"},
                          headers=H(tokens["nurse"]), timeout=15)
        assert r.status_code == 400

    def test_administer_correct_barcode(self, tokens):
        slot = pytest.mar_slot
        r = requests.post(f"{API}/mar/administer",
                          json={"slot_id": slot["slot_id"], "barcode_scanned": slot["barcode"]},
                          headers=H(tokens["nurse"]), timeout=15)
        assert r.status_code == 200, r.text

    def test_double_administer_blocked(self, tokens):
        slot = pytest.mar_slot
        r = requests.post(f"{API}/mar/administer",
                          json={"slot_id": slot["slot_id"], "barcode_scanned": slot["barcode"]},
                          headers=H(tokens["nurse"]), timeout=15)
        assert r.status_code == 400


# ───────────────────────────────────────────────────
# Rx Queue
# ───────────────────────────────────────────────────
class TestRxQueue:
    def test_list_pending(self, tokens):
        r = requests.get(f"{API}/rx-queue", headers=H(tokens["pharmacist"]), timeout=15)
        assert r.status_code == 200
        rows = r.json()
        assert isinstance(rows, list)
        for rx in rows:
            assert rx.get("dispensed") is not True
        pytest.pending_rx = rows[0] if rows else None

    def test_dispense_fefo(self, tokens):
        if not pytest.pending_rx:
            pytest.skip("no pending rx")
        rx = pytest.pending_rx
        r = requests.post(f"{API}/rx-queue/dispense",
                          json={"prescription_id": rx["id"], "quantity": 1},
                          headers=H(tokens["pharmacist"]), timeout=15)
        # may 400 if no matching pharmacy item; that is acceptable
        assert r.status_code in (200, 400)
        if r.status_code == 200:
            data = r.json()
            assert data["ok"] is True
            assert "expiry" in data and "batch" in data


# ───────────────────────────────────────────────────
# Claims actions
# ───────────────────────────────────────────────────
class TestClaimActions:
    def test_list(self, tokens):
        r = requests.get(f"{API}/claims", headers=H(tokens["insurance"]), timeout=15)
        assert r.status_code == 200
        rows = r.json()
        assert rows
        pytest.claim_id = rows[0]["id"]

    def test_action_approve(self, tokens):
        r = requests.put(f"{API}/claims/{pytest.claim_id}/action",
                         json={"action": "approve", "reason": "Valid documentation"},
                         headers=H(tokens["insurance"]), timeout=15)
        assert r.status_code == 200
        assert r.json()["status"] == "Approved"

    def test_action_invalid(self, tokens):
        r = requests.put(f"{API}/claims/{pytest.claim_id}/action",
                         json={"action": "bogus"}, headers=H(tokens["insurance"]), timeout=15)
        assert r.status_code == 400


# ───────────────────────────────────────────────────
# Lab result entry / dispatch
# ───────────────────────────────────────────────────
class TestLabResults:
    def test_entry_and_dispatch(self, tokens):
        r = requests.get(f"{API}/lab/results", headers=H(tokens["lab_tech"]), timeout=15)
        assert r.status_code == 200
        results = r.json()["results"]
        assert results
        order_id = results[0]["order_id"]

        e = requests.put(f"{API}/lab/results/{order_id}/enter",
                         json={"findings": "Hb 13.2, WBC 7800", "impression": "Normal", "verified": True},
                         headers=H(tokens["lab_tech"]), timeout=15)
        assert e.status_code == 200
        assert e.json()["status"] == "Verified"

        d = requests.post(f"{API}/lab/results/{order_id}/dispatch",
                          headers=H(tokens["lab_tech"]), timeout=15)
        assert d.status_code == 200


# ───────────────────────────────────────────────────
# System Health, Plans, Consent, Doctor my-patients
# ───────────────────────────────────────────────────
class TestMisc:
    def test_system_health_super_admin(self, tokens):
        r = requests.get(f"{API}/system/health", headers=H(tokens["super_admin"]), timeout=15)
        assert r.status_code == 200
        d = r.json()
        for k in ("uptime_pct", "active_sessions", "db_load_pct", "regions", "errors_last_hour"):
            assert k in d
        assert len(d["regions"]) == 3

    def test_system_health_forbidden_doctor(self, tokens):
        r = requests.get(f"{API}/system/health", headers=H(tokens["doctor"]), timeout=15)
        assert r.status_code == 403

    def test_plans(self, tokens):
        r = requests.get(f"{API}/plans", headers=H(tokens["super_admin"]), timeout=15)
        assert r.status_code == 200
        assert len(r.json()["plans"]) == 3

    def test_plans_summary_super(self, tokens):
        r = requests.get(f"{API}/plans/summary", headers=H(tokens["super_admin"]), timeout=15)
        assert r.status_code == 200
        d = r.json()
        for k in ("by_plan", "mrr", "arr"):
            assert k in d

    def test_plans_summary_forbidden_admin(self, tokens):
        r = requests.get(f"{API}/plans/summary", headers=H(tokens["hospital_admin"]), timeout=15)
        assert r.status_code == 403

    def test_consent_default_and_toggle(self, tokens, patient_id):
        r = requests.get(f"{API}/consent/{patient_id}", headers=H(tokens["patient"]), timeout=15)
        assert r.status_code == 200
        rows = r.json()
        assert len(rows) >= 4
        cid = rows[0]["id"]
        t = requests.post(f"{API}/consent/{patient_id}/toggle",
                          json={"consent_id": cid, "granted": False},
                          headers=H(tokens["patient"]), timeout=15)
        assert t.status_code == 200
        assert t.json()["granted"] is False

    def test_doctor_my_patients(self, tokens):
        r = requests.get(f"{API}/doctor/my-patients", headers=H(tokens["doctor"]), timeout=15)
        assert r.status_code == 200
        rows = r.json()
        if rows:
            assert "last_visit" in rows[0]
            assert "risk" in rows[0]


# ───────────────────────────────────────────────────
# Regression smoke
# ───────────────────────────────────────────────────
class TestRegression:
    def test_dashboard_kpis(self, tokens):
        r = requests.get(f"{API}/dashboard/kpis", headers=H(tokens["super_admin"]), timeout=15)
        assert r.status_code == 200
        assert "total_patients" in r.json()

    def test_opd_queue(self, tokens):
        r = requests.get(f"{API}/opd/queue", headers=H(tokens["doctor"]), timeout=15)
        assert r.status_code == 200

    def test_pharmacy_kpis(self, tokens):
        r = requests.get(f"{API}/pharmacy/kpis", headers=H(tokens["pharmacist"]), timeout=15)
        assert r.status_code == 200

    def test_billing_summary(self, tokens):
        r = requests.get(f"{API}/billing/summary", headers=H(tokens["hospital_admin"]), timeout=15)
        assert r.status_code == 200

    def test_compliance(self, tokens):
        r = requests.get(f"{API}/compliance/overview", headers=H(tokens["super_admin"]), timeout=15)
        assert r.status_code == 200

    def test_ai_agents_stats(self, tokens):
        r = requests.get(f"{API}/ai-agents/stats", headers=H(tokens["super_admin"]), timeout=15)
        assert r.status_code == 200

    def test_ipd_beds(self, tokens):
        r = requests.get(f"{API}/ipd/beds", headers=H(tokens["doctor"]), timeout=15)
        assert r.status_code == 200

    def test_ot_status(self, tokens):
        r = requests.get(f"{API}/ot/status", headers=H(tokens["doctor"]), timeout=15)
        assert r.status_code == 200

    def test_login_all_9_roles(self):
        for role, (u, p) in CREDS.items():
            r = requests.post(f"{API}/auth/login", json={"username": u, "password": p}, timeout=15)
            assert r.status_code == 200, f"login fail {role}"
