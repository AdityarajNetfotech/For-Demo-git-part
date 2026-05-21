"""Hospital Management System - Backend API tests."""
import os
import requests
import pytest

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "https://hospital-hub-153.preview.emergentagent.com").rstrip("/")
API = f"{BASE_URL}/api"

ROLES = [
    ("superadmin", "SuperAdmin@123", "super_admin"),
    ("admin", "Admin@123", "hospital_admin"),
    ("doctor", "Doctor@123", "doctor"),
    ("nurse", "Nurse@123", "nurse"),
    ("patient", "Patient@123", "patient"),
    ("receptionist", "Reception@123", "receptionist"),
    ("pharmacist", "Pharma@123", "pharmacist"),
    ("insurance", "Insurance@123", "insurance"),
    ("labtech", "Lab@123", "lab_tech"),
]


@pytest.fixture(scope="session")
def doctor_token():
    r = requests.post(f"{API}/auth/login", json={"username": "doctor", "password": "Doctor@123"}, timeout=15)
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


@pytest.fixture(scope="session")
def auth_headers(doctor_token):
    return {"Authorization": f"Bearer {doctor_token}"}


# ─── Auth ──────────────────────────────────────────────────────
class TestAuth:
    @pytest.mark.parametrize("username,password,role", ROLES)
    def test_login_all_roles(self, username, password, role):
        r = requests.post(f"{API}/auth/login", json={"username": username, "password": password}, timeout=15)
        assert r.status_code == 200, f"{username}: {r.text}"
        data = r.json()
        assert "access_token" in data
        assert data["user"]["username"] == username
        assert data["user"]["role"] == role

    def test_login_invalid(self):
        r = requests.post(f"{API}/auth/login", json={"username": "doctor", "password": "wrong"}, timeout=15)
        assert r.status_code == 401

    def test_me(self, auth_headers):
        r = requests.get(f"{API}/auth/me", headers=auth_headers, timeout=15)
        assert r.status_code == 200
        assert r.json()["username"] == "doctor"

    def test_logout(self, auth_headers):
        r = requests.post(f"{API}/auth/logout", headers=auth_headers, timeout=15)
        assert r.status_code == 200

    def test_unauthenticated_rejected(self):
        for ep in ["/auth/me", "/dashboard/kpis", "/patients", "/opd/queue", "/ipd/beds",
                   "/ot/status", "/lab/results", "/pharmacy/items", "/pharmacy/kpis",
                   "/billing/summary", "/ai-agents/stats", "/compliance/overview"]:
            r = requests.get(f"{API}{ep}", timeout=15)
            assert r.status_code == 401, f"{ep} should be 401 not {r.status_code}"


# ─── Dashboard ─────────────────────────────────────────────────
class TestDashboard:
    def test_kpis(self, auth_headers):
        r = requests.get(f"{API}/dashboard/kpis", headers=auth_headers, timeout=15)
        assert r.status_code == 200
        d = r.json()
        for k in ["total_patients", "occupancy_pct", "revenue_today", "daily_admissions",
                  "departments", "ot_timeline", "alerts"]:
            assert k in d
        assert len(d["daily_admissions"]) == 14
        assert len(d["departments"]) == 6
        assert len(d["ot_timeline"]) == 4
        assert len(d["alerts"]) == 5


# ─── Patient CRUD ──────────────────────────────────────────────
class TestPatients:
    def test_list_patients_seeded(self, auth_headers):
        r = requests.get(f"{API}/patients", headers=auth_headers, timeout=15)
        assert r.status_code == 200
        items = r.json()
        assert len(items) >= 48

    def test_patient_crud_flow(self, auth_headers):
        body = {"name": "TEST_Patient X", "age": 33, "gender": "Male", "phone": "+1-555-0001",
                "department": "Cardiology", "insurance_provider": "Aetna", "status": "OPD",
                "blood_group": "O+", "allergies": "None"}
        r = requests.post(f"{API}/patients", headers=auth_headers, json=body, timeout=15)
        assert r.status_code == 200, r.text
        pid = r.json()["id"]
        assert r.json()["name"] == "TEST_Patient X"

        # GET
        g = requests.get(f"{API}/patients/{pid}", headers=auth_headers, timeout=15)
        assert g.status_code == 200 and g.json()["name"] == "TEST_Patient X"

        # UPDATE
        u = requests.put(f"{API}/patients/{pid}", headers=auth_headers, json={"status": "Admitted"}, timeout=15)
        assert u.status_code == 200 and u.json()["status"] == "Admitted"

        # DELETE
        d = requests.delete(f"{API}/patients/{pid}", headers=auth_headers, timeout=15)
        assert d.status_code == 200
        g2 = requests.get(f"{API}/patients/{pid}", headers=auth_headers, timeout=15)
        assert g2.status_code == 404


# ─── OPD ───────────────────────────────────────────────────────
class TestOPD:
    def test_queue(self, auth_headers):
        r = requests.get(f"{API}/opd/queue", headers=auth_headers, timeout=15)
        assert r.status_code == 200
        q = r.json()
        assert len(q) >= 6
        assert "vitals" in q[0] and "status" in q[0]

    def test_visit_create_update(self, auth_headers):
        # create test patient
        p = requests.post(f"{API}/patients", headers=auth_headers, json={
            "name": "TEST_VisitPatient", "age": 40, "gender": "F", "phone": "+1-555-9999",
            "department": "General Medicine"}, timeout=15).json()
        v = requests.post(f"{API}/opd/visits", headers=auth_headers, json={
            "patient_id": p["id"], "chief_complaint": "test cough",
            "vitals": {"bp": "120/80", "hr": 70, "temp": 98.6, "spo2": 98, "rr": 16}}, timeout=15)
        assert v.status_code == 200, v.text
        vid = v.json()["id"]
        u = requests.put(f"{API}/opd/visits/{vid}", headers=auth_headers,
                         json={"soap_subjective": "S", "status": "In Consult"}, timeout=15)
        assert u.status_code == 200 and u.json()["status"] == "In Consult"
        requests.delete(f"{API}/patients/{p['id']}", headers=auth_headers, timeout=15)

    def test_soap_generate(self, auth_headers):
        r = requests.post(f"{API}/opd/soap-generate", headers=auth_headers, json={
            "patient_id": "x", "chief_complaint": "fever and cough",
            "vitals": {"bp": "120/80", "hr": 90, "temp": 100.5, "spo2": 96, "rr": 18}},
            timeout=60)
        assert r.status_code == 200
        d = r.json()
        for k in ["subjective", "objective", "assessment", "plan", "model"]:
            assert k in d
        assert d["model"] in ("claude-sonnet-4-5", "fallback")


# ─── IPD / OT / Lab ────────────────────────────────────────────
class TestWardsOTLab:
    def test_ipd_beds(self, auth_headers):
        r = requests.get(f"{API}/ipd/beds", headers=auth_headers, timeout=15)
        assert r.status_code == 200
        d = r.json()
        assert len(d["wards"]) == 2
        assert len(d["wards"][0]["beds"]) == 32
        assert len(d["wards"][1]["beds"]) == 16
        assert len(d["discharge_pipeline"]) == 4

    def test_ot_status(self, auth_headers):
        r = requests.get(f"{API}/ot/status", headers=auth_headers, timeout=15)
        assert r.status_code == 200
        ots = r.json()["ots"]
        assert len(ots) == 4
        assert len(ots[0]["checklist"]) == 3
        assert len(ots[0]["consumables"]) == 3

    def test_lab_results(self, auth_headers):
        r = requests.get(f"{API}/lab/results", headers=auth_headers, timeout=15)
        assert r.status_code == 200
        rows = r.json()["results"]
        assert len(rows) == 20
        assert "ai_triage" in rows[0] and "urgency" in rows[0]


# ─── Pharmacy ──────────────────────────────────────────────────
class TestPharmacy:
    def test_items(self, auth_headers):
        r = requests.get(f"{API}/pharmacy/items", headers=auth_headers, timeout=15)
        assert r.status_code == 200
        assert len(r.json()) >= 15

    def test_kpis(self, auth_headers):
        r = requests.get(f"{API}/pharmacy/kpis", headers=auth_headers, timeout=15)
        assert r.status_code == 200
        d = r.json()
        assert "procurement_alerts" in d
        assert isinstance(d["procurement_alerts"], list)

    def test_dispense_decrements(self, auth_headers):
        items = requests.get(f"{API}/pharmacy/items", headers=auth_headers, timeout=15).json()
        item = next(i for i in items if i["stock"] > 10)
        before = item["stock"]
        r = requests.post(f"{API}/pharmacy/dispense", headers=auth_headers, json={
            "item_id": item["id"], "quantity": 2}, timeout=15)
        assert r.status_code == 200
        assert r.json()["remaining_stock"] == before - 2


# ─── Billing / AI / Compliance ─────────────────────────────────
class TestRest:
    def test_billing(self, auth_headers):
        r = requests.get(f"{API}/billing/summary", headers=auth_headers, timeout=15)
        assert r.status_code == 200
        d = r.json()
        assert len(d["claims"]) == 7
        assert len(d["revenue_bot_findings"]) == 4
        assert len(d["revenue_trend"]) == 14

    def test_ai_stats(self, auth_headers):
        r = requests.get(f"{API}/ai-agents/stats", headers=auth_headers, timeout=15)
        assert r.status_code == 200
        assert len(r.json()["agents"]) == 4

    def test_ai_run(self, auth_headers):
        r = requests.post(f"{API}/ai-agents/run", headers=auth_headers,
                          json={"agent_id": "scribe", "input_text": "Patient with fever"},
                          timeout=60)
        assert r.status_code == 200
        d = r.json()
        assert "output" in d and d["model"] in ("claude-sonnet-4-5", "fallback")

    def test_compliance(self, auth_headers):
        r = requests.get(f"{API}/compliance/overview", headers=auth_headers, timeout=15)
        assert r.status_code == 200
        d = r.json()
        assert len(d["hipaa"]) == 7
        assert len(d["gdpr"]) == 6
        assert len(d["dpdp"]) == 5
        assert "audit_log" in d
