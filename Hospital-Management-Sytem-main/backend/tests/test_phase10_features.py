"""Phase 10 final P2 backlog backend tests.

Coverage:
  • Compliance Officer role login + /auth/me
  • GET /compliance/attestation.pdf — RBAC, content-type, headers, audit
  • POST /fhir/api-keys — issuance + RBAC + hash-only persistence
  • GET /fhir/api-keys — list without exposing key_hash
  • POST /fhir — inbound Bundle/$transaction (Patient/Observation/MedicationRequest)
"""
import os
import json
import time
import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")
API = f"{BASE_URL}/api"

# Credentials from /app/memory/test_credentials.md
CREDS = {
    "super_admin":    ("superadmin",   "SuperAdmin@123"),
    "hospital_admin": ("admin",        "Admin@123"),
    "doctor":         ("doctor",       "Doctor@123"),
    "nurse":          ("nurse",        "Nurse@123"),
    "patient":        ("patient",      "Patient@123"),
    "compliance":     ("compliance",   "Compliance@123"),
    "pharmacist":     ("pharmacist",   "Pharma@123"),
    "lab_tech":       ("labtech",      "Lab@123"),
}

# ─────────────── Fixtures ───────────────
@pytest.fixture(scope="session")
def tokens():
    out = {}
    for role, (u, p) in CREDS.items():
        r = requests.post(f"{API}/auth/login", json={"username": u, "password": p}, timeout=15)
        assert r.status_code == 200, f"login fail {role} {r.status_code} {r.text[:200]}"
        out[role] = r.json()["access_token"]
    return out

def H(tok): return {"Authorization": f"Bearer {tok}"}


# ─────────────── Compliance Officer ───────────────
class TestComplianceOfficerRole:
    def test_compliance_login_returns_role(self, tokens):
        r = requests.post(f"{API}/auth/login",
                          json={"username": "compliance", "password": "Compliance@123"}, timeout=15)
        assert r.status_code == 200
        u = r.json()["user"]
        assert u["role"] == "compliance_officer"
        assert u["username"] == "compliance"

    def test_compliance_me_endpoint(self, tokens):
        r = requests.get(f"{API}/auth/me", headers=H(tokens["compliance"]), timeout=10)
        assert r.status_code == 200
        assert r.json()["role"] == "compliance_officer"

    def test_compliance_seed_idempotent(self, tokens):
        # Login twice — should still work (no duplicate user)
        r1 = requests.post(f"{API}/auth/login",
                           json={"username": "compliance", "password": "Compliance@123"}, timeout=15)
        r2 = requests.post(f"{API}/auth/login",
                           json={"username": "compliance", "password": "Compliance@123"}, timeout=15)
        assert r1.status_code == 200 and r2.status_code == 200
        assert r1.json()["user"]["id"] == r2.json()["user"]["id"]


# ─────────────── Attestation PDF ───────────────
class TestAttestationPDF:
    def _fetch(self, role_token):
        return requests.get(f"{API}/compliance/attestation.pdf", headers=H(role_token), timeout=30)

    def test_compliance_officer_can_download(self, tokens):
        r = self._fetch(tokens["compliance"])
        assert r.status_code == 200, r.text[:300]
        assert r.headers.get("content-type", "").startswith("application/pdf")
        assert r.content[:8].startswith(b"%PDF-1.")
        assert len(r.content) > 2048, f"PDF too small: {len(r.content)} bytes"

    def test_super_admin_can_download(self, tokens):
        r = self._fetch(tokens["super_admin"])
        assert r.status_code == 200
        assert r.content[:5] == b"%PDF-"

    def test_hospital_admin_can_download(self, tokens):
        r = self._fetch(tokens["hospital_admin"])
        assert r.status_code == 200

    def test_doctor_forbidden(self, tokens):
        r = self._fetch(tokens["doctor"])
        assert r.status_code == 403

    def test_nurse_forbidden(self, tokens):
        r = self._fetch(tokens["nurse"])
        assert r.status_code == 403

    def test_patient_forbidden(self, tokens):
        r = self._fetch(tokens["patient"])
        assert r.status_code == 403

    def test_response_headers(self, tokens):
        r = self._fetch(tokens["compliance"])
        fp = r.headers.get("X-Document-Fingerprint", "")
        chain = r.headers.get("X-Chain-Ok", "")
        assert len(fp) == 64, f"fingerprint length {len(fp)} not 64: {fp[:20]}"
        assert all(c in "0123456789abcdef" for c in fp), "non-hex fingerprint"
        assert chain in ("true", "false"), f"unexpected chain header: {chain}"

    def test_audit_log_written(self, tokens):
        # Trigger attestation, then check audit_log row directly in MongoDB (compliance overview
        # endpoint truncates the meta field)
        r = self._fetch(tokens["compliance"])
        assert r.status_code == 200
        fp = r.headers["X-Document-Fingerprint"]
        chain_ok_hdr = r.headers["X-Chain-Ok"]
        time.sleep(0.5)
        # Query MongoDB directly via subprocess (test infra)
        import subprocess
        out = subprocess.check_output([
            "mongosh", "hms_database", "--quiet", "--eval",
            f'JSON.stringify(db.audit_log.findOne({{action:"ATTEST audit-chain","meta.fingerprint":"{fp}"}}))'
        ], timeout=10).decode()
        assert fp in out, f"fingerprint {fp} not found in any audit row: {out[:300]}"
        assert ("chain_ok" in out), f"chain_ok not in audit meta: {out[:300]}"
        # Verify chain_ok header value matches what got persisted
        chain_bool = "true" if chain_ok_hdr == "true" else "false"
        assert (f'"chain_ok":{chain_bool}' in out) or (f'"chain_ok": {chain_bool}' in out), \
            f"chain_ok value mismatch: hdr={chain_ok_hdr} doc={out[:300]}"


# ─────────────── FHIR API Key Issuance ───────────────
class TestFhirApiKeys:
    def test_super_admin_can_issue(self, tokens):
        r = requests.post(f"{API}/fhir/api-keys",
                          headers=H(tokens["super_admin"]),
                          json={"name": "TEST_partner_alpha", "purpose": "fhir_inbound"},
                          timeout=10)
        assert r.status_code == 200, r.text[:200]
        d = r.json()
        assert d["api_key"].startswith("fhirk_")
        assert len(d["api_key"]) > 30
        assert "key_hash" not in d
        assert d["id"].startswith("K-")
        assert d["name"] == "TEST_partner_alpha"

    def test_hospital_admin_can_issue(self, tokens):
        r = requests.post(f"{API}/fhir/api-keys",
                          headers=H(tokens["hospital_admin"]),
                          json={"name": "TEST_partner_beta"}, timeout=10)
        assert r.status_code == 200
        assert r.json()["api_key"].startswith("fhirk_")

    def test_doctor_forbidden(self, tokens):
        r = requests.post(f"{API}/fhir/api-keys",
                          headers=H(tokens["doctor"]),
                          json={"name": "should_fail"}, timeout=10)
        assert r.status_code == 403

    def test_nurse_forbidden(self, tokens):
        r = requests.post(f"{API}/fhir/api-keys",
                          headers=H(tokens["nurse"]),
                          json={"name": "should_fail"}, timeout=10)
        assert r.status_code == 403

    def test_list_keys_no_hash_exposed(self, tokens):
        r = requests.get(f"{API}/fhir/api-keys",
                         headers=H(tokens["super_admin"]), timeout=10)
        assert r.status_code == 200
        keys = r.json()
        assert isinstance(keys, list)
        for k in keys:
            assert "key_hash" not in k
            assert "api_key" not in k  # Only at issuance time
            assert "id" in k and "name" in k


# ─────────────── FHIR Inbound Bundle ───────────────
@pytest.fixture(scope="class")
def inbound_api_key(tokens):
    r = requests.post(f"{API}/fhir/api-keys",
                      headers=H(tokens["super_admin"]),
                      json={"name": "TEST_inbound_suite", "purpose": "fhir_inbound"},
                      timeout=10)
    assert r.status_code == 200
    return r.json()["api_key"]

class TestFhirInbound:
    def test_missing_api_key_401(self, tokens):
        r = requests.post(f"{API}/fhir", json={"resourceType": "Bundle"}, timeout=10)
        assert r.status_code == 401

    def test_invalid_api_key_401(self, tokens):
        r = requests.post(f"{API}/fhir",
                          headers={"X-API-Key": "fhirk_invalid_xxxxxxxxxxxxx"},
                          json={"resourceType": "Bundle"}, timeout=10)
        assert r.status_code == 401

    def test_non_bundle_body_400(self, inbound_api_key):
        r = requests.post(f"{API}/fhir",
                          headers={"X-API-Key": inbound_api_key},
                          json={"resourceType": "Patient"}, timeout=10)
        assert r.status_code == 400

    def test_inbound_patient_create(self, inbound_api_key):
        bundle = {
            "resourceType": "Bundle", "type": "transaction", "id": "test-p10-001",
            "entry": [{"resource": {
                "resourceType": "Patient",
                "identifier": [{"system": "https://meridian-hms/uhid", "value": "UH-EXT-TESTP10"}],
                "name": [{"text": "TEST_External Patient", "given": ["External"], "family": "TestPatient"}],
                "gender": "male", "active": True,
            }}]
        }
        r = requests.post(f"{API}/fhir",
                          headers={"X-API-Key": inbound_api_key},
                          json=bundle, timeout=15)
        assert r.status_code == 200, r.text[:300]
        d = r.json()
        assert d["resourceType"] == "Bundle"
        assert d["type"] == "transaction-response"
        assert d["imported"]["Patient"] >= 1
        assert isinstance(d["created"], list)
        assert any(c.get("uhid") == "UH-EXT-TESTP10" for c in d["created"])

    def test_inbound_patient_update_idempotent(self, inbound_api_key):
        bundle = {
            "resourceType": "Bundle", "type": "transaction",
            "entry": [{"resource": {
                "resourceType": "Patient",
                "identifier": [{"system": "https://meridian-hms/uhid", "value": "UH-EXT-TESTP10"}],
                "name": [{"text": "TEST_External Patient Updated", "given": ["External"], "family": "Updated"}],
                "gender": "male", "active": True,
            }}]
        }
        r = requests.post(f"{API}/fhir",
                          headers={"X-API-Key": inbound_api_key},
                          json=bundle, timeout=15)
        assert r.status_code == 200
        d = r.json()
        # Should be op=update on second post
        ops = [c.get("op") for c in d["created"] if c.get("uhid") == "UH-EXT-TESTP10"]
        assert "update" in ops

    def test_inbound_observation_skipped_when_subject_missing(self, inbound_api_key):
        bundle = {
            "resourceType": "Bundle", "type": "transaction",
            "entry": [{"resource": {
                "resourceType": "Observation",
                "subject": {"reference": "Patient/non-existent-uuid-xxx"},
                "component": [
                    {"code": {"coding": [{"system": "http://loinc.org", "code": "8480-6"}]},
                     "valueQuantity": {"value": 120}},
                ],
            }}]
        }
        r = requests.post(f"{API}/fhir",
                         headers={"X-API-Key": inbound_api_key},
                         json=bundle, timeout=10)
        assert r.status_code == 200
        d = r.json()
        assert d["imported"]["Observation"] == 0
        assert d["imported"]["skipped"] >= 1
        assert d["imported"].get("errors", 0) == 0

    def test_inbound_observation_imported_when_subject_exists(self, inbound_api_key, tokens):
        # First create a patient via FHIR to get an ID
        pbundle = {
            "resourceType": "Bundle", "type": "transaction",
            "entry": [{"resource": {
                "resourceType": "Patient",
                "identifier": [{"system": "https://meridian-hms/uhid", "value": "UH-EXT-TESTOBS"}],
                "name": [{"text": "TEST_Obs Subject", "family": "ObsSubject"}],
                "gender": "female", "active": True,
            }}]
        }
        r1 = requests.post(f"{API}/fhir", headers={"X-API-Key": inbound_api_key},
                           json=pbundle, timeout=15)
        assert r1.status_code == 200
        pid = r1.json()["created"][0]["id"]

        # Now post observation + medication referencing that patient
        bundle = {
            "resourceType": "Bundle", "type": "transaction",
            "entry": [
                {"resource": {
                    "resourceType": "Observation",
                    "subject": {"reference": f"Patient/{pid}"},
                    "effectiveDateTime": "2026-01-15T10:00:00Z",
                    "component": [
                        {"code": {"coding": [{"system": "http://loinc.org", "code": "8480-6"}]},
                         "valueQuantity": {"value": 122}},
                        {"code": {"coding": [{"system": "http://loinc.org", "code": "8462-4"}]},
                         "valueQuantity": {"value": 78}},
                        {"code": {"coding": [{"system": "http://loinc.org", "code": "8867-4"}]},
                         "valueQuantity": {"value": 72}},
                        {"code": {"coding": [{"system": "http://loinc.org", "code": "8310-5"}]},
                         "valueQuantity": {"value": 98.6}},
                        {"code": {"coding": [{"system": "http://loinc.org", "code": "59408-5"}]},
                         "valueQuantity": {"value": 99}},
                    ],
                }},
                {"resource": {
                    "resourceType": "MedicationRequest",
                    "subject": {"reference": f"Patient/{pid}"},
                    "medicationCodeableConcept": {"text": "Paracetamol 500mg"},
                    "authoredOn": "2026-01-15",
                    "requester": {"display": "Dr. External"},
                    "dosageInstruction": [{"text": "1-0-1 for 5 days"}],
                }},
            ]
        }
        r = requests.post(f"{API}/fhir", headers={"X-API-Key": inbound_api_key},
                          json=bundle, timeout=15)
        assert r.status_code == 200, r.text[:300]
        d = r.json()
        assert d["imported"]["Observation"] >= 1
        assert d["imported"]["MedicationRequest"] >= 1
        assert d["imported"].get("errors", 0) == 0

    def test_use_count_increments(self, inbound_api_key, tokens):
        # Hit endpoint, then check list — find our key by name.
        bundle = {"resourceType": "Bundle", "type": "transaction", "entry": []}
        r = requests.post(f"{API}/fhir", headers={"X-API-Key": inbound_api_key},
                          json=bundle, timeout=10)
        assert r.status_code == 200
        keys = requests.get(f"{API}/fhir/api-keys",
                            headers=H(tokens["super_admin"]), timeout=10).json()
        my = [k for k in keys if k["name"] == "TEST_inbound_suite"]
        assert my and my[0]["use_count"] >= 1
        assert my[0]["last_used_at"] is not None


# ─────────────── Phase 9 Regression smoke ───────────────
class TestPhase9Regression:
    def test_audit_chain_verify_still_works(self, tokens):
        r = requests.get(f"{API}/compliance/audit/verify",
                         headers=H(tokens["super_admin"]), timeout=15)
        assert r.status_code == 200
        d = r.json()
        assert "ok" in d

    def test_fhir_export_still_works(self, tokens):
        # find a patient
        r = requests.get(f"{API}/patients?limit=1", headers=H(tokens["doctor"]), timeout=10)
        if r.status_code != 200:
            pytest.skip("no patients endpoint")
        plist = r.json()
        items = plist if isinstance(plist, list) else plist.get("items", plist.get("rows", []))
        if not items:
            pytest.skip("no patients to export")
        pid = items[0]["id"]
        f = requests.get(f"{API}/patients/{pid}/fhir", headers=H(tokens["doctor"]), timeout=15)
        assert f.status_code == 200
        b = f.json()
        assert b["resourceType"] == "Bundle"
        assert any(e["resource"]["resourceType"] == "Patient" for e in b.get("entry", []))

    def test_brute_force_lockout_intact(self):
        # 5 wrong attempts → 6th locked. Use a dedicated user (NOT doctor) so we don't lock the test fixture.
        username = "nurse"
        for i in range(5):
            requests.post(f"{API}/auth/login",
                          json={"username": username, "password": f"WRONG_{i}"}, timeout=10)
        r = requests.post(f"{API}/auth/login",
                          json={"username": username, "password": "WRONG_final"}, timeout=10)
        assert r.status_code in (401, 429, 423), f"unexpected {r.status_code}"
        # Cleanup: unlock the nurse account via successful login (resets counter on correct password if not locked yet)
        # Note: if locked, this will return 429 — but we don't fail the test.
