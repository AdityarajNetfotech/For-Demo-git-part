"""Phase 11 — FHIR Webhooks + Compliance SLA dashboard + live event emission tests."""
import os
import time
import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "https://hospital-hub-153.preview.emergentagent.com").rstrip("/")
API = f"{BASE_URL}/api"

CREDS = {
    "superadmin": "SuperAdmin@123",
    "admin": "Admin@123",
    "doctor": "Doctor@123",
    "nurse": "Nurse@123",
    "compliance": "Compliance@123",
}

def _login(username):
    r = requests.post(f"{API}/auth/login", json={"username": username, "password": CREDS[username]}, timeout=15)
    assert r.status_code == 200, f"login failed for {username}: {r.status_code} {r.text}"
    tok = r.json().get("access_token")
    return {"Authorization": f"Bearer {tok}"}, r.cookies

# ───── SLA endpoint ─────
class TestComplianceSLA:
    def test_sla_compliance_ok(self):
        h, _ = _login("compliance")
        r = requests.get(f"{API}/compliance/sla", headers=h, timeout=15)
        assert r.status_code == 200, r.text
        d = r.json()
        for k in ["audit", "security", "integrity", "interop", "top_actors_7d", "top_actions_7d"]:
            assert k in d, f"missing {k}"
        assert "mttd_human" in d["security"]
        assert "recent_lockouts" in d["security"]
        assert "webhooks_active" in d["interop"]

    def test_sla_superadmin_ok(self):
        h, _ = _login("superadmin")
        r = requests.get(f"{API}/compliance/sla", headers=h, timeout=15)
        assert r.status_code == 200

    def test_sla_doctor_forbidden(self):
        h, _ = _login("doctor")
        r = requests.get(f"{API}/compliance/sla", headers=h, timeout=15)
        assert r.status_code == 403

    def test_sla_nurse_forbidden(self):
        h, _ = _login("nurse")
        r = requests.get(f"{API}/compliance/sla", headers=h, timeout=15)
        assert r.status_code == 403


# ───── Webhook CRUD ─────
class TestWebhooks:
    @classmethod
    def setup_class(cls):
        cls.h, _ = _login("superadmin")
        cls.created_ids = []

    @classmethod
    def teardown_class(cls):
        for wid in cls.created_ids:
            try:
                requests.delete(f"{API}/webhooks/{wid}", headers=cls.h, timeout=10)
            except Exception:
                pass

    def test_create_webhook_invalid_event(self):
        r = requests.post(f"{API}/webhooks", headers=self.h, json={
            "name": "TEST_bad", "url": "https://httpbin.org/post",
            "events": ["bogus.event"], "active": True
        }, timeout=15)
        assert r.status_code == 400

    def test_create_webhook_invalid_url(self):
        r = requests.post(f"{API}/webhooks", headers=self.h, json={
            "name": "TEST_badurl", "url": "ftp://example.com",
            "events": ["patient.created"], "active": True
        }, timeout=15)
        assert r.status_code == 400

    def test_create_webhook_doctor_forbidden(self):
        h, _ = _login("doctor")
        r = requests.post(f"{API}/webhooks", headers=h, json={
            "name": "TEST_x", "url": "https://httpbin.org/post",
            "events": ["patient.created"], "active": True
        }, timeout=15)
        assert r.status_code == 403

    def test_create_and_list_webhook(self):
        r = requests.post(f"{API}/webhooks", headers=self.h, json={
            "name": "TEST_phase11_hook",
            "url": "https://httpbin.org/post",
            "events": ["patient.created", "prescription.created", "ai.diagnosis.acknowledged"],
            "active": True,
        }, timeout=15)
        assert r.status_code == 200, r.text
        d = r.json()
        assert d["id"].startswith("WH-")
        assert d["signing_secret"].startswith("whsec_")
        assert "secret_hash" not in d
        TestWebhooks.created_ids.append(d["id"])
        TestWebhooks.hook_id = d["id"]

        # list
        r2 = requests.get(f"{API}/webhooks", headers=self.h, timeout=15)
        assert r2.status_code == 200
        items = r2.json()
        assert any(w["id"] == d["id"] for w in items)
        for w in items:
            assert "secret_hash" not in w

    def test_test_webhook_delivery(self):
        wid = TestWebhooks.hook_id
        r = requests.post(f"{API}/webhooks/test", headers=self.h, json={
            "wid": wid, "event": "patient.created"
        }, timeout=20)
        assert r.status_code == 200, r.text
        d = r.json()
        assert "ok" in d and "status_code" in d
        # Don't strictly require 200 from httpbin (sometimes flaky), but should at least not error from our side
        # Verify delivery_count incremented
        lst = requests.get(f"{API}/webhooks", headers=self.h, timeout=15).json()
        hook = next(w for w in lst if w["id"] == wid)
        assert hook["delivery_count"] >= 1

    def test_delete_webhook_not_found(self):
        r = requests.delete(f"{API}/webhooks/WH-doesnotexist", headers=self.h, timeout=10)
        assert r.status_code == 404


# ───── Live event emission ─────
class TestLiveEvents:
    @classmethod
    def setup_class(cls):
        cls.h_admin, _ = _login("superadmin")
        cls.h_doc, _ = _login("doctor")
        # Register an active hook for all events
        r = requests.post(f"{API}/webhooks", headers=cls.h_admin, json={
            "name": "TEST_live_events",
            "url": "https://httpbin.org/post",
            "events": ["patient.created", "prescription.created", "ai.diagnosis.acknowledged", "lab.dispatched"],
            "active": True,
        }, timeout=15)
        assert r.status_code == 200
        cls.wid = r.json()["id"]

    @classmethod
    def teardown_class(cls):
        try:
            requests.delete(f"{API}/webhooks/{cls.wid}", headers=cls.h_admin, timeout=10)
        except Exception:
            pass

    def _delivery_count(self):
        lst = requests.get(f"{API}/webhooks", headers=self.h_admin, timeout=15).json()
        hook = next((w for w in lst if w["id"] == self.wid), None)
        return hook["delivery_count"] if hook else -1

    def test_patient_created_emits_event(self):
        before = self._delivery_count()
        # Create a patient
        r = requests.post(f"{API}/patients", headers=self.h_doc, json={
            "name": "TEST_phase11_patient",
            "age": 33,
            "gender": "male",
            "phone": "+15550001111",
            "department": "general",
        }, timeout=20)
        if r.status_code not in (200, 201):
            pytest.skip(f"patient create returned {r.status_code}: {r.text[:200]}")
        # background task — wait a bit
        for _ in range(10):
            time.sleep(1)
            after = self._delivery_count()
            if after > before:
                break
        assert after > before, f"patient.created event did not fire (before={before}, after={after})"
        TestLiveEvents.pid = r.json().get("id") or r.json().get("patient_id")

    def test_prescription_created_emits_event(self):
        pid = getattr(TestLiveEvents, "pid", None)
        if not pid:
            pytest.skip("no patient id from previous test")
        before = self._delivery_count()
        r = requests.post(f"{API}/patients/{pid}/prescriptions", headers=self.h_doc, json={
            "drug": "TEST_paracetamol",
            "dose": "500mg",
            "frequency": "BID",
            "duration_days": 5,
        }, timeout=20)
        if r.status_code not in (200, 201):
            pytest.skip(f"prescription create returned {r.status_code}: {r.text[:200]}")
        for _ in range(10):
            time.sleep(1)
            after = self._delivery_count()
            if after > before:
                break
        assert after > before, f"prescription.created event did not fire (before={before}, after={after})"


# ───── Manifest / PWA ─────
class TestPWA:
    def test_manifest_served(self):
        r = requests.get(f"{BASE_URL}/manifest.json", timeout=15)
        assert r.status_code == 200
        d = r.json()
        assert d["name"] == "Meridian — Hospital Management System"
        assert d["theme_color"] == "#0f766e"


# ───── Phase 10 regression ─────
class TestPhase10Regression:
    def test_login_all_roles(self):
        for u in CREDS:
            r = requests.post(f"{API}/auth/login", json={"username": u, "password": CREDS[u]}, timeout=15)
            assert r.status_code == 200, f"{u} login failed: {r.status_code}"

    def test_audit_verify(self):
        h, _ = _login("superadmin")
        r = requests.get(f"{API}/compliance/audit/verify", headers=h, timeout=20)
        assert r.status_code == 200

    def test_attestation_pdf(self):
        h, _ = _login("compliance")
        r = requests.get(f"{API}/compliance/attestation.pdf", headers=h, timeout=30)
        assert r.status_code == 200
        assert r.headers.get("content-type", "").startswith("application/pdf")
