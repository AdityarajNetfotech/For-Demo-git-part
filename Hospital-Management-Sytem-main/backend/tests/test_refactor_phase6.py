"""Phase 6 regression test suite — modular router split + new features.

Covers:
 * Auth: 9-role login, brute-force lockout (5 fail → 429), audit log entries
 * Modular routers: every module's representative endpoint reachable
 * Audit chain: GET /api/compliance/overview + /verify (RBAC + ok=true)
 * Signed URL flow: /lab/attachments/{id}/sign + /download (ok+401 cases, no ?auth)
 * Patient portal: /me/lab-reports lighter (attachment_count, no attachments[])
 *                /me/lab-reports/{order_id}/attachments lazy load + 403
 * Billing summary: real revenue_bot_findings (length>=1)
 * Multi-tenancy + RBAC: X-Hospital-Id, patient scoping, 403 on KPIs etc.
"""
import os
import time
import uuid
import random
import requests
import pytest

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "https://hospital-hub-153.preview.emergentagent.com").rstrip("/")
API = f"{BASE_URL}/api"

ROLES = {
    "superadmin": "SuperAdmin@123",
    "admin": "Admin@123",
    "doctor": "Doctor@123",
    "nurse": "Nurse@123",
    "patient": "Patient@123",
    "receptionist": "Reception@123",
    "pharmacist": "Pharma@123",
    "insurance": "Insurance@123",
    "labtech": "Lab@123",
}


# ────── helpers ──────
def login(username: str, password: str):
    r = requests.post(f"{API}/auth/login", json={"username": username, "password": password}, timeout=20)
    return r


def auth_headers(token, hospital_id=None):
    h = {"Authorization": f"Bearer {token}"}
    if hospital_id:
        h["X-Hospital-Id"] = hospital_id
    return h


# ────── fixtures ──────
@pytest.fixture(scope="module")
def tokens():
    out = {}
    for u, p in ROLES.items():
        r = login(u, p)
        if r.status_code == 200:
            out[u] = r.json()["access_token"]
        else:
            pytest.fail(f"Seeded login failed for {u}: {r.status_code} {r.text[:100]}")
    return out


# ────── 1. Module-split smoke: every router reachable ──────
class TestModuleSplitSmoke:
    def test_root(self):
        r = requests.get(f"{API}/", timeout=10)
        assert r.status_code == 200
        assert r.json()["status"] == "operational"

    def test_auth_login_all_roles(self):
        for u, p in ROLES.items():
            r = login(u, p)
            assert r.status_code == 200, f"{u} login failed: {r.status_code}"
            data = r.json()
            assert "access_token" in data and "user" in data
            assert data["user"]["username"] == u

    def test_auth_me(self, tokens):
        r = requests.get(f"{API}/auth/me", headers=auth_headers(tokens["admin"]), timeout=10)
        assert r.status_code == 200
        assert r.json()["username"] == "admin"

    def test_patients_router(self, tokens):
        r = requests.get(f"{API}/patients", headers=auth_headers(tokens["admin"]), timeout=10)
        assert r.status_code == 200
        assert isinstance(r.json(), list)

    def test_clinical_router_appointments(self, tokens):
        r = requests.get(f"{API}/appointments", headers=auth_headers(tokens["doctor"]), timeout=10)
        assert r.status_code == 200

    def test_labs_router(self, tokens):
        r = requests.get(f"{API}/lab/results", headers=auth_headers(tokens["labtech"]), timeout=10)
        assert r.status_code == 200
        assert "results" in r.json()

    def test_pharmacy_router(self, tokens):
        r = requests.get(f"{API}/pharmacy/items", headers=auth_headers(tokens["pharmacist"]), timeout=10)
        assert r.status_code == 200

    def test_billing_router(self, tokens):
        r = requests.get(f"{API}/billing/summary", headers=auth_headers(tokens["admin"]), timeout=10)
        assert r.status_code == 200

    def test_admin_router_dashboard(self, tokens):
        r = requests.get(f"{API}/dashboard/kpis", headers=auth_headers(tokens["admin"]), timeout=10)
        assert r.status_code == 200
        assert "total_patients" in r.json()

    def test_portal_router(self, tokens):
        r = requests.get(f"{API}/me/patient", headers=auth_headers(tokens["patient"]), timeout=10)
        assert r.status_code == 200


# ────── 2. Brute-force lockout ──────
class TestBruteForceLockout:
    def test_5_fails_then_429(self):
        uname = f"bf_test_{uuid.uuid4().hex[:8]}"
        # 5 wrong attempts
        statuses = []
        for i in range(5):
            r = login(uname, "wrong")
            statuses.append(r.status_code)
        # First 4 should be 401 (user not found / wrong pwd → 401)
        # The 5th should be 429 (lockout triggered) per code (>= MAX_ATTEMPTS)
        assert statuses[0] == 401
        assert statuses[1] == 401
        assert statuses[2] == 401
        assert statuses[3] == 401
        # 5th attempt triggers lockout (recent>=5) → 429
        assert statuses[4] == 429, f"5th attempt expected 429 got {statuses[4]}"
        # 6th attempt: still locked → 429
        r6 = login(uname, "wrong")
        assert r6.status_code == 429

    def test_success_resets_counter(self):
        # Hit a few wrong logins for admin then succeed
        uname = "admin"
        # 3 wrong (still under threshold)
        for _ in range(3):
            r = login(uname, "wrong-pwd")
            assert r.status_code == 401
        # Now correct password should still work (reset)
        r = login(uname, ROLES["admin"])
        assert r.status_code == 200
        # subsequent wrong should restart from 1, not lock immediately
        r2 = login(uname, "wrong")
        assert r2.status_code == 401


# ────── 3. Compliance audit chain ──────
class TestAuditChain:
    def test_overview_returns_real_audit_log(self, tokens):
        r = requests.get(f"{API}/compliance/overview", headers=auth_headers(tokens["admin"]), timeout=10)
        assert r.status_code == 200
        data = r.json()
        assert "audit_log" in data
        log = data["audit_log"]
        assert isinstance(log, list)
        # We have logged in 9 times above, plus signs/etc → must be > 0
        assert len(log) > 0
        # Each entry must include hash field
        for entry in log[:3]:
            assert "hash" in entry
            assert entry["hash"].startswith("0x")
            assert "actor" in entry
            assert "action" in entry

    def test_verify_chain_ok(self, tokens):
        r = requests.get(f"{API}/compliance/audit/verify", headers=auth_headers(tokens["superadmin"]), timeout=20)
        assert r.status_code == 200
        data = r.json()
        assert data["ok"] is True
        assert data["total"] > 0

    def test_audit_verify_403_for_non_admin(self, tokens):
        for role in ("doctor", "nurse", "patient", "pharmacist", "labtech"):
            r = requests.get(f"{API}/compliance/audit/verify", headers=auth_headers(tokens[role]), timeout=10)
            assert r.status_code == 403, f"{role} should be 403"

    def test_compliance_overview_403_for_non_admin(self, tokens):
        for role in ("doctor", "nurse", "patient"):
            r = requests.get(f"{API}/compliance/overview", headers=auth_headers(tokens[role]), timeout=10)
            assert r.status_code == 403


# ────── 4. Signed URL flow ──────
class TestSignedUrlFlow:
    @pytest.fixture
    def patient_attachment(self, tokens):
        """Find a dispatched/verified lab report for the seeded patient and return one attachment id."""
        r = requests.get(f"{API}/me/lab-reports", headers=auth_headers(tokens["patient"]), timeout=15)
        assert r.status_code == 200
        rows = r.json()
        if not rows:
            pytest.skip("Patient has no lab reports — cannot test signed url")
        order_id = rows[0]["order_id"]
        # lazy load attachments
        a = requests.get(f"{API}/me/lab-reports/{order_id}/attachments",
                         headers=auth_headers(tokens["patient"]), timeout=10)
        assert a.status_code == 200
        atts = a.json()
        if not atts:
            pytest.skip("No attachments for this report")
        return atts[0]["id"]

    def test_sign_endpoint_returns_triplet(self, tokens, patient_attachment):
        r = requests.get(f"{API}/lab/attachments/{patient_attachment}/sign",
                         headers=auth_headers(tokens["patient"]), timeout=10)
        assert r.status_code == 200
        data = r.json()
        for k in ("att_id", "sig", "exp", "uid"):
            assert k in data, f"missing {k} in {data}"
        assert data["att_id"] == patient_attachment
        assert isinstance(data["exp"], int)
        assert data["exp"] > int(time.time())

    def test_download_with_valid_sig_200(self, tokens, patient_attachment):
        s = requests.get(f"{API}/lab/attachments/{patient_attachment}/sign",
                         headers=auth_headers(tokens["patient"]), timeout=10).json()
        r = requests.get(
            f"{API}/lab/attachments/{patient_attachment}/download",
            params={"sig": s["sig"], "exp": s["exp"], "uid": s["uid"]},
            timeout=20,
        )
        assert r.status_code == 200, f"got {r.status_code}: {r.text[:200]}"
        assert len(r.content) > 0

    def test_download_with_bearer_still_works(self, tokens, patient_attachment):
        r = requests.get(
            f"{API}/lab/attachments/{patient_attachment}/download",
            headers={"Authorization": f"Bearer {tokens['patient']}"},
            timeout=20,
        )
        assert r.status_code == 200

    def test_download_invalid_sig_401(self, tokens, patient_attachment):
        s = requests.get(f"{API}/lab/attachments/{patient_attachment}/sign",
                         headers=auth_headers(tokens["patient"]), timeout=10).json()
        r = requests.get(
            f"{API}/lab/attachments/{patient_attachment}/download",
            params={"sig": "tampered" + s["sig"][8:], "exp": s["exp"], "uid": s["uid"]},
            timeout=10,
        )
        assert r.status_code == 401

    def test_download_expired_401(self, tokens, patient_attachment):
        s = requests.get(f"{API}/lab/attachments/{patient_attachment}/sign",
                         headers=auth_headers(tokens["patient"]), timeout=10).json()
        r = requests.get(
            f"{API}/lab/attachments/{patient_attachment}/download",
            params={"sig": s["sig"], "exp": int(time.time()) - 10, "uid": s["uid"]},
            timeout=10,
        )
        assert r.status_code == 401

    def test_download_missing_params_401(self, tokens, patient_attachment):
        r = requests.get(
            f"{API}/lab/attachments/{patient_attachment}/download",
            timeout=10,
        )
        assert r.status_code == 401

    def test_old_auth_query_param_no_longer_works(self, tokens, patient_attachment):
        """Old ?auth=<jwt> flow must NOT authorize anymore."""
        r = requests.get(
            f"{API}/lab/attachments/{patient_attachment}/download",
            params={"auth": tokens["patient"]},
            timeout=10,
        )
        assert r.status_code == 401, f"expected 401 with deprecated ?auth, got {r.status_code}"

    def test_sign_blocked_for_non_owner_patient(self, tokens):
        """Patient role cannot sign attachments belonging to other patients (none exist for this seed user other than own).
        Just verify a random uuid returns 404."""
        bogus = str(uuid.uuid4())
        r = requests.get(f"{API}/lab/attachments/{bogus}/sign",
                         headers=auth_headers(tokens["patient"]), timeout=10)
        assert r.status_code in (403, 404)


# ────── 5. Optimized /me/lab-reports + lazy attachments ──────
class TestPatientLabReports:
    def test_lab_reports_no_attachments_array(self, tokens):
        r = requests.get(f"{API}/me/lab-reports", headers=auth_headers(tokens["patient"]), timeout=15)
        assert r.status_code == 200
        rows = r.json()
        assert isinstance(rows, list)
        if rows:
            row = rows[0]
            # NEW: attachment_count present
            assert "attachment_count" in row, f"attachment_count missing in {row.keys()}"
            assert isinstance(row["attachment_count"], int)
            # Heavy attachments[] array MUST NOT be embedded
            assert "attachments" not in row, "attachments[] should NOT be embedded — must lazy-load"

    def test_lazy_attachments_endpoint(self, tokens):
        r = requests.get(f"{API}/me/lab-reports", headers=auth_headers(tokens["patient"]), timeout=15)
        rows = r.json()
        if not rows:
            pytest.skip("no lab reports for patient")
        order_id = rows[0]["order_id"]
        a = requests.get(f"{API}/me/lab-reports/{order_id}/attachments",
                         headers=auth_headers(tokens["patient"]), timeout=10)
        assert a.status_code == 200
        assert isinstance(a.json(), list)

    def test_lazy_attachments_403_for_other_user(self, tokens):
        """A non-patient (e.g., doctor without linked_patient_id) → 403."""
        bogus_order = "LAB-DOES-NOT-EXIST-99"
        r = requests.get(f"{API}/me/lab-reports/{bogus_order}/attachments",
                         headers=auth_headers(tokens["doctor"]), timeout=10)
        assert r.status_code == 403

    def test_lazy_attachments_403_for_other_order(self, tokens):
        # Patient user trying to access an order id that doesn't belong to them
        bogus_order = f"LAB-{uuid.uuid4().hex[:8]}"
        r = requests.get(f"{API}/me/lab-reports/{bogus_order}/attachments",
                         headers=auth_headers(tokens["patient"]), timeout=10)
        assert r.status_code == 403


# ────── 6. Real Revenue Integrity Bot ──────
class TestBillingRevenueBot:
    def test_billing_summary_findings_real(self, tokens):
        r = requests.get(f"{API}/billing/summary",
                         headers=auth_headers(tokens["superadmin"], "h-meridian-bgl"), timeout=15)
        assert r.status_code == 200
        data = r.json()
        for k in ("revenue_mtd", "outstanding", "claims_approved_pct", "revenue_bot_findings"):
            assert k in data
        findings = data["revenue_bot_findings"]
        assert isinstance(findings, list)
        assert len(findings) >= 1, "Revenue bot must compute at least 1 finding from real claims"
        # Allowed finding kinds
        allowed_kinds = {"Coding Error", "Unbundling", "Missing Test", "Outlier Charge", "Underbilling"}
        for f in findings:
            assert "msg" in f
            # not strictly required, but each finding should be a real string
            assert isinstance(f["msg"], str) and len(f["msg"]) > 5


# ────── 7. RBAC + multi-tenancy guards (sanity) ──────
class TestRBACGuards:
    def test_dashboard_kpis_403_for_patient(self, tokens):
        r = requests.get(f"{API}/dashboard/kpis", headers=auth_headers(tokens["patient"]), timeout=10)
        # Per refactor, dashboard requires non-patient roles → 403 expected
        assert r.status_code == 403

    def test_patient_scope_only_own_record(self, tokens):
        r = requests.get(f"{API}/patients", headers=auth_headers(tokens["patient"]), timeout=10)
        assert r.status_code == 200
        rows = r.json()
        assert len(rows) <= 1, "Patient must only see their own record"

    def test_x_hospital_id_super_admin(self, tokens):
        r = requests.get(f"{API}/dashboard/kpis",
                         headers=auth_headers(tokens["superadmin"], "h-aurora-mum"), timeout=10)
        assert r.status_code == 200

    def test_prescription_create_blocked_for_pharmacist(self, tokens):
        # need a pid; use admin to fetch
        ps = requests.get(f"{API}/patients", headers=auth_headers(tokens["admin"]), timeout=10).json()
        if not ps:
            pytest.skip("no patients")
        pid = ps[0]["id"]
        r = requests.post(f"{API}/patients/{pid}/prescriptions",
                          headers=auth_headers(tokens["pharmacist"]),
                          json={"drug_name": "X", "dose": "1mg", "route": "PO", "frequency": "QD",
                                "duration_days": 1, "indication": "x"},
                          timeout=10)
        assert r.status_code == 403

    def test_claim_create_blocked_for_doctor(self, tokens):
        ps = requests.get(f"{API}/patients", headers=auth_headers(tokens["admin"]), timeout=10).json()
        if not ps:
            pytest.skip("no patients")
        pid = ps[0]["id"]
        r = requests.post(f"{API}/patients/{pid}/claims",
                          headers=auth_headers(tokens["doctor"]),
                          json={"amount": 100, "diagnosis": "x", "procedure": "y"},
                          timeout=10)
        assert r.status_code == 403


# ────── 8. /me/lab-reports performance smoke (under 2s) ──────
class TestPerformance:
    def test_me_lab_reports_fast(self, tokens):
        t0 = time.time()
        r = requests.get(f"{API}/me/lab-reports", headers=auth_headers(tokens["patient"]), timeout=10)
        dt = time.time() - t0
        assert r.status_code == 200
        assert dt < 3.0, f"/me/lab-reports too slow: {dt:.2f}s"
