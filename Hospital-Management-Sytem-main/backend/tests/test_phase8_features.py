"""Phase 8 backend tests — Merkle audit checkpoints, IoT vitals, Diagnostic Vision, Lab Order Tracking."""
import os
import time
import hashlib
import pytest
import requests
from pathlib import Path


def _load_frontend_env_url():
    envf = Path("/app/frontend/.env")
    if envf.exists():
        for line in envf.read_text().splitlines():
            if line.startswith("REACT_APP_BACKEND_URL="):
                return line.split("=", 1)[1].strip()
    return None


BASE_URL = (os.environ.get("REACT_APP_BACKEND_URL") or _load_frontend_env_url()).rstrip("/")
API = f"{BASE_URL}/api"

CREDS = {
    "super_admin": ("superadmin", "SuperAdmin@123"),
    "hospital_admin": ("admin", "Admin@123"),
    "doctor": ("doctor", "Doctor@123"),
    "nurse": ("nurse", "Nurse@123"),
    "patient": ("patient", "Patient@123"),
    "lab_tech": ("labtech", "Lab@123"),
}

# ────────── token cache ──────────
_TOKENS: dict = {}


def _login(role: str) -> str:
    if role in _TOKENS:
        return _TOKENS[role]
    u, p = CREDS[role]
    r = requests.post(f"{API}/auth/login", json={"username": u, "password": p}, timeout=15)
    assert r.status_code == 200, f"login {role}: {r.status_code} {r.text}"
    tok = r.json()["access_token"]
    _TOKENS[role] = tok
    return tok


def H(role: str) -> dict:
    return {"Authorization": f"Bearer {_login(role)}"}


# ════════════════════════ A. Token pre-warm ════════════════════════
def test_aaa_prewarm_tokens():
    for r in ["super_admin", "hospital_admin", "doctor", "nurse", "lab_tech", "patient"]:
        assert _login(r), f"could not login {r}"


# ════════════════════════ B. Audit Merkle Checkpoints ════════════════════════
class TestAuditCheckpoints:
    def test_list_checkpoints_admin(self):
        r = requests.get(f"{API}/compliance/audit/checkpoints", headers=H("hospital_admin"), timeout=10)
        assert r.status_code == 200, r.text
        rows = r.json()
        assert isinstance(rows, list)
        if rows:
            cp = rows[0]
            for k in ("id", "block_start", "block_end", "merkle_root", "prev_checkpoint_hash", "checkpoint_hash", "ts"):
                assert k in cp, f"missing {k}"

    def test_list_checkpoints_forbidden_for_doctor(self):
        r = requests.get(f"{API}/compliance/audit/checkpoints", headers=H("doctor"), timeout=10)
        assert r.status_code == 403

    def test_list_checkpoints_forbidden_for_nurse(self):
        r = requests.get(f"{API}/compliance/audit/checkpoints", headers=H("nurse"), timeout=10)
        assert r.status_code == 403

    def test_verify_audit_chain_ok(self):
        r = requests.get(f"{API}/compliance/audit/verify", headers=H("super_admin"), timeout=30)
        assert r.status_code == 200, r.text
        d = r.json()
        assert d.get("ok") is True
        for k in ("total", "checkpoints", "checkpoint_interval", "tail_rows_walked", "rows_skipped_via_checkpoints"):
            assert k in d, f"missing {k}: {d}"
        assert d["checkpoint_interval"] == 100
        # tail walk should be < 100 (anything past last checkpoint)
        assert d["tail_rows_walked"] < 100, d

    def test_verify_audit_forbidden_doctor(self):
        r = requests.get(f"{API}/compliance/audit/verify", headers=H("doctor"), timeout=10)
        assert r.status_code == 403

    def test_checkpoint_hash_chain_integrity(self):
        r = requests.get(f"{API}/compliance/audit/checkpoints", headers=H("super_admin"), timeout=10)
        assert r.status_code == 200
        rows = r.json()
        if not rows:
            pytest.skip("no checkpoints yet")
        # rows are sorted desc by block_end. Verify each checkpoint_hash = sha256(start|end|root|prev)
        for cp in rows:
            payload = f"{cp['block_start']}|{cp['block_end']}|{cp['merkle_root']}|{cp['prev_checkpoint_hash']}"
            expected = hashlib.sha256(payload.encode()).hexdigest()
            assert cp["checkpoint_hash"] == expected, f"hash mismatch on cp {cp['id']}: got {cp['checkpoint_hash']} expected {expected}"


# ════════════════════════ C. IoT devices + vitals push ════════════════════════
class TestIoT:
    @classmethod
    def setup_class(cls):
        # find an arbitrary patient id we can use
        r = requests.get(f"{API}/patients", headers=H("doctor"), timeout=10)
        assert r.status_code == 200
        pts = r.json()
        assert pts, "no patients seeded"
        cls.patient = pts[0]
        cls.device_token = None
        cls.device_id = None

    def test_register_device_doctor(self):
        body = {"patient_id": self.patient["id"], "device_type": "Bedside Monitor", "location": "ICU-1"}
        r = requests.post(f"{API}/iot/devices", json=body, headers=H("doctor"), timeout=10)
        assert r.status_code == 200, r.text
        d = r.json()
        assert d["device_token"].startswith("dev_")
        assert d["patient_uhid"] == self.patient["uhid"]
        assert d["device_type"] == "Bedside Monitor"
        assert d["active"] is True
        type(self).device_token = d["device_token"]
        type(self).device_id = d["id"]

    def test_register_device_unknown_patient_404(self):
        r = requests.post(f"{API}/iot/devices", json={"patient_id": "nonexistent-id-xyz"}, headers=H("doctor"), timeout=10)
        assert r.status_code == 404

    def test_register_device_forbidden_patient_role(self):
        r = requests.post(f"{API}/iot/devices", json={"patient_id": self.patient["id"]}, headers=H("patient"), timeout=10)
        assert r.status_code == 403

    def test_list_devices_visible_to_nurse(self):
        r = requests.get(f"{API}/iot/devices", headers=H("nurse"), timeout=10)
        assert r.status_code == 200
        rows = r.json()
        assert isinstance(rows, list)
        assert any(d.get("device_token") == self.device_token for d in rows)

    def test_iot_push_no_jwt_required(self):
        assert self.device_token, "device not registered"
        body = {"bp_sys": 122, "bp_dia": 78, "hr": 80, "temp": 98.6, "spo2": 97, "rr": 16}
        # Note: NO Authorization header
        r = requests.post(f"{API}/iot/vitals/{self.device_token}", json=body, timeout=10)
        assert r.status_code == 200, r.text
        rec = r.json()
        assert rec["source"] == "iot"
        assert rec["patient_uhid"] == self.patient["uhid"]
        assert "Bedside Monitor" in rec.get("notes", "")

    def test_iot_push_invalid_token_401(self):
        body = {"bp_sys": 120, "bp_dia": 80, "hr": 75, "temp": 98.6, "spo2": 98}
        r = requests.post(f"{API}/iot/vitals/dev_bogus_xxx", json=body, timeout=10)
        assert r.status_code == 401

    def test_iot_push_critical_threshold_accepted(self):
        # spo2=88 → critical, should still accept
        body = {"bp_sys": 78, "bp_dia": 50, "hr": 132, "temp": 100.4, "spo2": 88, "rr": 24}
        r = requests.post(f"{API}/iot/vitals/{self.device_token}", json=body, timeout=10)
        assert r.status_code == 200
        assert r.json()["spo2"] == 88

    def test_iot_simulator_inserts_vitals(self):
        # Run a 12s simulator at 4s interval → 3 iterations
        body = {"duration_seconds": 12, "interval_seconds": 4, "abnormal": False}
        r = requests.post(f"{API}/iot/simulate/{self.patient['id']}", json=body, headers=H("doctor"), timeout=10)
        assert r.status_code == 200, r.text
        d = r.json()
        assert d.get("ok") is True
        assert d["iterations"] == 3
        assert d["interval_seconds"] == 4
        assert d["device_token"].startswith("dev_")
        # Wait for sim to finish + grace period
        time.sleep(15)
        v = requests.get(f"{API}/patients/{self.patient['id']}/vitals", headers=H("doctor"), timeout=10)
        assert v.status_code == 200
        rows = v.json()
        iot_rows = [r for r in rows if r.get("source") == "iot"]
        assert len(iot_rows) >= 2, f"expected iot rows from simulator, got {len(iot_rows)}"

    def test_iot_simulator_unknown_patient_404(self):
        r = requests.post(f"{API}/iot/simulate/nonexistent-patient", json={"duration_seconds": 5}, headers=H("doctor"), timeout=10)
        assert r.status_code == 404

    def test_iot_simulator_forbidden_patient_role(self):
        r = requests.post(f"{API}/iot/simulate/{self.patient['id']}", json={"duration_seconds": 5}, headers=H("patient"), timeout=10)
        assert r.status_code == 403


# ════════════════════════ D. Lab Order Tracking + Diagnostic Vision ════════════════════════
class TestLabOrdersAndVision:
    @classmethod
    def setup_class(cls):
        cls.order_id = None

    def test_my_orders_doctor(self):
        r = requests.get(f"{API}/lab/my-orders", headers=H("doctor"), timeout=10)
        assert r.status_code == 200, r.text
        rows = r.json()
        assert isinstance(rows, list)
        if rows:
            assert "attachment_count" in rows[0]
            assert "ordered_by" in rows[0]
            type(self).order_id = rows[0].get("id") or rows[0].get("order_id")

    def test_my_orders_forbidden_patient(self):
        r = requests.get(f"{API}/lab/my-orders", headers=H("patient"), timeout=10)
        assert r.status_code in (401, 403)

    def test_create_lab_order_for_vision(self):
        # Make sure we have an order to run vision on
        pts = requests.get(f"{API}/patients", headers=H("doctor"), timeout=10).json()
        body = {"patient_id": pts[0]["id"], "test": "CT Brain", "urgency": "high", "notes": "phase8 vision test"}
        r = requests.post(f"{API}/lab/orders", json=body, headers=H("doctor"), timeout=10)
        assert r.status_code in (200, 201), r.text
        d = r.json()
        # run-vision uses order_id (LAB-NNNN), not uuid id
        oid = d.get("order_id")
        assert oid and oid.startswith("LAB-"), d
        type(self).order_id = oid

    def test_run_vision_doctor(self):
        assert self.order_id, "no order id"
        r = requests.post(f"{API}/lab/results/{self.order_id}/run-vision", headers=H("doctor"), timeout=90)
        assert r.status_code == 200, r.text
        d = r.json()
        # Endpoint may return either the ai_diagnosis dict or a wrapper. Look for canonical fields.
        ai = d.get("ai_diagnosis", d)
        for k in ("top_finding", "differential", "confidence_pct", "urgency", "correlation", "generated_at", "generated_by", "used_image", "model"):
            assert k in ai, f"vision result missing {k}: {ai}"
        assert isinstance(ai["differential"], list)

    def test_run_vision_unknown_order_404(self):
        r = requests.post(f"{API}/lab/results/nonexistent-order-id/run-vision", headers=H("doctor"), timeout=20)
        assert r.status_code == 404

    def test_run_vision_forbidden_nurse(self):
        if not self.order_id:
            pytest.skip("no order id")
        r = requests.post(f"{API}/lab/results/{self.order_id}/run-vision", headers=H("nurse"), timeout=20)
        assert r.status_code == 403

    def test_lab_results_returns_ai_diagnosis(self):
        r = requests.get(f"{API}/lab/results", headers=H("doctor"), timeout=10)
        assert r.status_code == 200
        body = r.json()
        rows = body.get("results", body) if isinstance(body, dict) else body
        # look for our order
        match = [x for x in rows if x.get("order_id") == self.order_id]
        assert match, f"order {self.order_id} not found in /lab/results"
        rec = match[0]
        assert "ai_diagnosis" in rec, f"ai_diagnosis missing in {list(rec.keys())}"
        assert rec["ai_diagnosis"].get("top_finding")


# ════════════════════════ E. Phase 6/7 regression ════════════════════════
class TestRegressionPhase67:
    def test_audit_verify_still_ok(self):
        r = requests.get(f"{API}/compliance/audit/verify", headers=H("super_admin"), timeout=30)
        assert r.status_code == 200
        assert r.json().get("ok") is True

    def test_doctor_dashboard(self):
        r = requests.get(f"{API}/doctor/dashboard", headers=H("doctor"), timeout=10)
        assert r.status_code == 200
        for k in ("today_patients", "completed_consults", "queue_size", "pending_soap"):
            assert k in r.json()

    def test_pending_soap_list(self):
        r = requests.get(f"{API}/opd/pending-soap", headers=H("doctor"), timeout=10)
        assert r.status_code == 200
        assert isinstance(r.json(), list)

    def test_all_role_logins_still_work(self):
        for role in CREDS:
            u, p = CREDS[role]
            r = requests.post(f"{API}/auth/login", json={"username": u, "password": p}, timeout=10)
            assert r.status_code == 200, f"{role}: {r.status_code}"

    def test_hospital_count_no_strict_equality(self):
        r = requests.get(f"{API}/hospitals", timeout=10)
        if r.status_code == 200:
            hs = r.json()
            assert len(hs) >= 4, f"expected >=4 hospitals, got {len(hs)}"
