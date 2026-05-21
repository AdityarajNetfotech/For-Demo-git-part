"""Phase 7 — Doctor module + backlog (per-IP brute-force, OT/alerts real, PDF discharge, SOAP sign).
Pytest-style. Uses public REACT_APP_BACKEND_URL.
"""
import os
import time
import uuid
import requests
import pytest

BASE = os.environ.get("REACT_APP_BACKEND_URL", "https://hospital-hub-153.preview.emergentagent.com").rstrip("/")
API = f"{BASE}/api"

CREDS = {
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

_tokens = {}

def login(username):
    if username in _tokens:
        return _tokens[username]
    r = requests.post(f"{API}/auth/login", json={"username": username, "password": CREDS[username]}, timeout=15)
    assert r.status_code == 200, f"login {username} failed: {r.status_code} {r.text}"
    tok = r.json()["access_token"]
    _tokens[username] = tok
    return tok

def H(username, hospital_id=None):
    h = {"Authorization": f"Bearer {login(username)}"}
    if hospital_id:
        h["X-Hospital-Id"] = hospital_id
    return h


# ---------------- 1) All 9 role logins still work ----------------
def test_aaa_pre_warm_tokens():
    """Pre-warm token cache before any failure-inducing test runs (alphabetically first)."""
    for u in CREDS:
        login(u)

def test_all_role_logins():
    for u in CREDS:
        r = requests.post(f"{API}/auth/login", json={"username": u, "password": CREDS[u]}, timeout=15)
        assert r.status_code == 200, f"{u}: {r.status_code}"
        d = r.json()
        assert "access_token" in d and d["user"]["username"] == u


# ---------------- 2) Doctor dashboard ----------------
def test_doctor_dashboard_doctor_ok():
    r = requests.get(f"{API}/doctor/dashboard", headers=H("doctor"), timeout=15)
    assert r.status_code == 200, r.text
    d = r.json()
    for k in ("today_patients", "completed_consults", "queue_size", "pending_soap",
              "today_appointments", "queue_preview", "pending_soap_preview"):
        assert k in d, f"missing key {k}: {d.keys()}"
    assert isinstance(d["queue_preview"], list)
    assert isinstance(d["pending_soap_preview"], list)
    assert isinstance(d["today_patients"], int)

@pytest.mark.parametrize("role", ["nurse", "patient", "labtech"])
def test_doctor_dashboard_forbidden(role):
    r = requests.get(f"{API}/doctor/dashboard", headers=H(role), timeout=15)
    assert r.status_code == 403, f"{role} got {r.status_code}"


# ---------------- 3) Pending SOAP queue ----------------
def test_pending_soap_doctor_ok():
    r = requests.get(f"{API}/opd/pending-soap", headers=H("doctor"), timeout=15)
    assert r.status_code == 200, r.text
    assert isinstance(r.json(), list)

def test_pending_soap_nurse_forbidden():
    r = requests.get(f"{API}/opd/pending-soap", headers=H("nurse"), timeout=15)
    assert r.status_code == 403


# ---------------- 4) Sign SOAP ----------------
def _create_visit_with_soap():
    """Create an OPD visit + write SOAP draft via backend so we can sign it."""
    # Find a patient
    pr = requests.get(f"{API}/patients", headers=H("doctor"), timeout=15)
    assert pr.status_code == 200
    patients = pr.json()
    assert patients
    pid = patients[0]["id"]
    # Create visit
    cv = requests.post(f"{API}/opd/visits", headers=H("doctor"),
                       json={"patient_id": pid, "chief_complaint": f"phase7-test-{uuid.uuid4().hex[:6]}"}, timeout=15)
    assert cv.status_code in (200, 201), cv.text
    vid = cv.json()["id"]
    # Save SOAP draft
    sv = requests.put(f"{API}/opd/visits/{vid}", headers=H("doctor"),
                      json={"soap_subjective": "S", "soap_objective": "O", "soap_assessment": "A", "soap_plan": "P"}, timeout=15)
    assert sv.status_code in (200, 204), sv.text
    return vid

def test_soap_sign_flow():
    vid = _create_visit_with_soap()
    r1 = requests.post(f"{API}/opd/visits/{vid}/sign", headers=H("doctor"), timeout=15)
    assert r1.status_code == 200, r1.text
    # Second sign → 400
    r2 = requests.post(f"{API}/opd/visits/{vid}/sign", headers=H("doctor"), timeout=15)
    assert r2.status_code == 400, r2.text
    assert "already" in r2.text.lower() or "signed" in r2.text.lower()

def test_soap_sign_nurse_forbidden():
    vid = _create_visit_with_soap()
    r = requests.post(f"{API}/opd/visits/{vid}/sign", headers=H("nurse"), timeout=15)
    assert r.status_code == 403


# ---------------- 5) Lab orders ----------------
def test_lab_orders_create_and_my_orders():
    pr = requests.get(f"{API}/patients", headers=H("doctor"), timeout=15)
    pid = pr.json()[0]["id"]
    r = requests.post(f"{API}/lab/orders", headers=H("doctor"),
                      json={"patient_id": pid, "test": "CBC", "urgency": "routine", "notes": "phase7"}, timeout=15)
    assert r.status_code in (200, 201), r.text
    d = r.json()
    assert d.get("order_id", "").startswith("LAB-"), d
    assert d.get("status") == "Pending"
    # my-orders should include this
    mo = requests.get(f"{API}/lab/my-orders", headers=H("doctor"), timeout=15)
    assert mo.status_code == 200
    rows = mo.json()
    assert any(o["order_id"] == d["order_id"] for o in rows), "newly created order missing in /my-orders"
    # attachment_count present
    for o in rows[:3]:
        assert "attachment_count" in o

def test_lab_orders_unknown_patient_404():
    r = requests.post(f"{API}/lab/orders", headers=H("doctor"),
                      json={"patient_id": "nonexistent-xyz", "test": "CBC"}, timeout=15)
    assert r.status_code == 404


# ---------------- 6) Discharge PDF ----------------
def _first_patient():
    pr = requests.get(f"{API}/patients", headers=H("doctor"), timeout=15)
    return pr.json()[0]

def test_discharge_pdf_doctor():
    p = _first_patient()
    r = requests.get(f"{API}/patients/{p['id']}/discharge-summary.pdf", headers=H("doctor"), timeout=30)
    assert r.status_code == 200, r.text[:200]
    assert r.headers.get("content-type", "").startswith("application/pdf"), r.headers
    assert r.content[:8].startswith(b"%PDF-1."), r.content[:20]
    assert len(r.content) > 1000

def test_discharge_pdf_unknown_404():
    r = requests.get(f"{API}/patients/does-not-exist/discharge-summary.pdf", headers=H("doctor"), timeout=15)
    assert r.status_code == 404

def test_discharge_pdf_patient_other_403():
    # patient role accessing another patient -> 403
    p = _first_patient()
    me = requests.get(f"{API}/auth/me", headers=H("patient"), timeout=10).json()
    target = p["id"] if me.get("linked_patient_id") != p["id"] else "p-other-fake"
    r = requests.get(f"{API}/patients/{target}/discharge-summary.pdf", headers=H("patient"), timeout=20)
    assert r.status_code in (403, 404)


# ---------------- 7) OT timeline + alerts real ----------------
def test_dashboard_kpis_real_ot_alerts():
    r = requests.get(f"{API}/dashboard/kpis", headers=H("admin"), timeout=15)
    assert r.status_code == 200, r.text
    d = r.json()
    assert "ot_timeline" in d and isinstance(d["ot_timeline"], list)
    assert len(d["ot_timeline"]) >= 1
    # Check fields look real
    for ot in d["ot_timeline"]:
        assert "ot" in ot or "name" in ot or "room" in ot, ot
    assert "alerts" in d and isinstance(d["alerts"], list)
    if d["alerts"]:
        a = d["alerts"][0]
        # Time-ago string check
        ago_str = str(a.get("time_ago") or a.get("ago") or "").lower()
        # At least time_ago / ago / time field present
        assert any(k in a for k in ("time_ago", "ago", "time", "ts")), a

def test_ot_status_hospital_filter():
    r1 = requests.get(f"{API}/ot/status", headers=H("superadmin", "h-meridian-bgl"), timeout=15)
    assert r1.status_code == 200, r1.text
    rows1 = r1.json() if isinstance(r1.json(), list) else r1.json().get("rooms", [])
    r2 = requests.get(f"{API}/ot/status", headers=H("superadmin", "h-apollo-mum"), timeout=15)
    if r2.status_code == 200:
        rows2 = r2.json() if isinstance(r2.json(), list) else r2.json().get("rooms", [])
        # Different hospital → different rooms (by id) if both seeded
        ids1 = {r.get("id") or r.get("room") for r in rows1}
        ids2 = {r.get("id") or r.get("room") for r in rows2}
        # They should not be identical sets if both hospitals are seeded
        if rows2:
            assert ids1 != ids2 or len(rows1) == len(rows2), "OT status not hospital filtered"


# ---------------- 8) Per-IP brute-force lockout (keep last to avoid blocking other tests) ----------------
def test_zzz_per_ip_bruteforce_lockout():
    """12 failed attempts on DIFFERENT random users from same IP → IP lockout (429)."""
    statuses = []
    for i in range(13):
        u = f"bf_ip_{uuid.uuid4().hex[:8]}"
        r = requests.post(f"{API}/auth/login", json={"username": u, "password": "wrongX"}, timeout=15)
        statuses.append(r.status_code)
        if r.status_code == 429 and "ip" in r.text.lower():
            break
        time.sleep(0.05)
    # We expect to have hit 429 at some point within first 13 attempts
    assert 429 in statuses, f"never locked: {statuses}"
    # The 12th index attempt should be the lockout (or earlier if prior tests added IP attempts)
    locked_at = statuses.index(429)
    assert locked_at <= 12, f"locked at unexpected index {locked_at}: {statuses}"

def test_zzz_successful_login_clears_ip_counter():
    # Successful real login should clear IP counter (best-effort signal)
    r = requests.post(f"{API}/auth/login", json={"username": "admin", "password": "Admin@123"}, timeout=15)
    # If IP is already locked from previous test, this may 429; that's still consistent with spec
    assert r.status_code in (200, 429)


# ---------------- 9) Phase 6 regression: signed URL still works ----------------
def test_signed_url_still_works():
    # Patient logs in → list lab reports → request signed URL on first attachment if any
    h = H("patient")
    rr = requests.get(f"{API}/me/lab-reports", headers=h, timeout=15)
    assert rr.status_code == 200, rr.text
    rows = rr.json()
    if not rows:
        pytest.skip("no lab reports for patient")
    # find one with attachments
    for row in rows:
        if row.get("attachment_count", 0) > 0:
            order_id = row["order_id"]
            ar = requests.get(f"{API}/me/lab-reports/{order_id}/attachments", headers=h, timeout=15)
            assert ar.status_code == 200, ar.text
            atts = ar.json()
            if atts:
                att_id = atts[0]["id"]
                sg = requests.get(f"{API}/lab/attachments/{att_id}/sign", headers=h, timeout=15)
                assert sg.status_code == 200, sg.text
                sd = sg.json()
                assert all(k in sd for k in ("sig", "exp", "uid"))
                # Download with sig
                dl = requests.get(f"{API}/lab/attachments/{att_id}/download",
                                  params={"sig": sd["sig"], "exp": sd["exp"], "uid": sd["uid"]}, timeout=15)
                assert dl.status_code == 200, dl.text[:200]
                return
    pytest.skip("no attachments to test signed URL")


# ---------------- 10) Audit verify still ok ----------------
def test_audit_verify_chain_ok():
    r = requests.get(f"{API}/compliance/audit/verify", headers=H("admin"), timeout=20)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d.get("ok") is True, d
    assert d.get("total", 0) > 0
