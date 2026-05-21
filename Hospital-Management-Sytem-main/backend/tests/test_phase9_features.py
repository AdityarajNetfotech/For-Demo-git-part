"""Phase 9 backend tests — WS vitals push, AI-diagnosis acknowledge,
FHIR R4 export, ePrescription QR + dispense-by-QR."""
import os
import io
import json
import time
import asyncio
import base64
import hmac
import hashlib
import pytest
import requests
from pathlib import Path

import websockets


def _load_frontend_env_url():
    envf = Path("/app/frontend/.env")
    if envf.exists():
        for line in envf.read_text().splitlines():
            if line.startswith("REACT_APP_BACKEND_URL="):
                return line.split("=", 1)[1].strip()
    return None


BASE_URL = (os.environ.get("REACT_APP_BACKEND_URL") or _load_frontend_env_url()).rstrip("/")
API = f"{BASE_URL}/api"
WS_BASE = BASE_URL.replace("https://", "wss://").replace("http://", "ws://")

CREDS = {
    "super_admin": ("superadmin", "SuperAdmin@123"),
    "hospital_admin": ("admin", "Admin@123"),
    "doctor": ("doctor", "Doctor@123"),
    "nurse": ("nurse", "Nurse@123"),
    "patient": ("patient", "Patient@123"),
    "lab_tech": ("labtech", "Lab@123"),
    "pharmacist": ("pharmacist", "Pharma@123"),
    "insurance": ("insurance", "Insurance@123"),
}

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
    for r in CREDS:
        assert _login(r), f"could not login {r}"


# ════════════════════════ B. FHIR R4 Bundle ════════════════════════
def _first_patient_id_uhid():
    r = requests.get(f"{API}/patients", headers=H("doctor"), timeout=10)
    assert r.status_code == 200
    arr = r.json()
    pts = arr if isinstance(arr, list) else arr.get("patients") or arr.get("results") or []
    assert len(pts) > 0, "no patients seeded"
    return pts[0]["id"], pts[0]["uhid"]


class TestFHIR:
    def test_fhir_bundle_doctor(self):
        pid, uhid = _first_patient_id_uhid()
        r = requests.get(f"{API}/patients/{pid}/fhir", headers=H("doctor"), timeout=15)
        assert r.status_code == 200, r.text
        b = r.json()
        assert b["resourceType"] == "Bundle"
        assert b["type"] == "collection"
        assert isinstance(b.get("entry"), list)
        assert len(b["entry"]) >= 1
        for e in b["entry"]:
            assert "resource" in e and "resourceType" in e["resource"]

        # Patient resource present + UHID identifier
        pat = next((e["resource"] for e in b["entry"] if e["resource"]["resourceType"] == "Patient"), None)
        assert pat is not None
        idents = pat.get("identifier", [])
        assert any(i.get("system") == "https://meridian-hms/uhid" and i.get("value") == uhid for i in idents)

        # If observations present, validate vital-signs category and LOINC codes
        obs = [e["resource"] for e in b["entry"] if e["resource"]["resourceType"] == "Observation"]
        if obs:
            o = obs[0]
            cats = [c["code"] for cat in o.get("category", []) for c in cat.get("coding", [])]
            assert "vital-signs" in cats
            comp_codes = {c["code"]["coding"][0]["code"] for c in o.get("component", [])}
            # Spec: 8480-6, 8462-4, 8867-4, 8310-5, 59408-5
            assert {"8480-6", "8462-4", "8867-4", "8310-5", "59408-5"}.issubset(comp_codes)

    def test_fhir_diagnostic_report_with_ai(self):
        pid, _ = _first_patient_id_uhid()
        r = requests.get(f"{API}/patients/{pid}/fhir", headers=H("doctor"), timeout=15)
        assert r.status_code == 200
        dx = [e["resource"] for e in r.json()["entry"] if e["resource"]["resourceType"] == "DiagnosticReport"]
        # Find one with extension for ai-diagnosis
        with_ai = [d for d in dx if d.get("extension")]
        if with_ai:
            ext = with_ai[0]["extension"][0]
            assert ext["url"] == "https://meridian-hms/ai-diagnosis"
            sub_urls = {se["url"] for se in ext["extension"]}
            for k in ("top_finding", "urgency", "confidence_pct", "model", "acknowledged"):
                assert k in sub_urls, f"missing FHIR ai-diagnosis field {k}"

    def test_fhir_rbac_403_patient(self):
        pid, _ = _first_patient_id_uhid()
        r = requests.get(f"{API}/patients/{pid}/fhir", headers=H("patient"), timeout=10)
        assert r.status_code == 403

    def test_fhir_rbac_403_lab_tech(self):
        pid, _ = _first_patient_id_uhid()
        r = requests.get(f"{API}/patients/{pid}/fhir", headers=H("lab_tech"), timeout=10)
        assert r.status_code == 403

    def test_fhir_rbac_200_insurance(self):
        pid, _ = _first_patient_id_uhid()
        r = requests.get(f"{API}/patients/{pid}/fhir", headers=H("insurance"), timeout=10)
        assert r.status_code == 200

    def test_fhir_404_unknown(self):
        r = requests.get(f"{API}/patients/p-does-not-exist/fhir", headers=H("doctor"), timeout=10)
        assert r.status_code == 404


# ════════════════════════ C. AI-diagnosis Acknowledge ════════════════════════
def _create_lab_order_with_vision():
    pid, uhid = _first_patient_id_uhid()
    r = requests.post(f"{API}/lab/orders", headers=H("doctor"),
                      json={"patient_id": pid, "test": "CT Brain", "urgency": "high",
                            "notes": "phase9 ack test"}, timeout=15)
    assert r.status_code in (200, 201), r.text
    order_id = r.json()["order_id"]
    # run vision
    rv = requests.post(f"{API}/lab/results/{order_id}/run-vision", headers=H("doctor"), timeout=60)
    assert rv.status_code == 200, f"run-vision: {rv.status_code} {rv.text}"
    return order_id


class TestAcknowledgeAI:
    @classmethod
    def setup_class(cls):
        cls.order_id = _create_lab_order_with_vision()

    def test_ack_400_when_no_ai_yet(self):
        # Make a fresh order WITHOUT vision
        pid, _ = _first_patient_id_uhid()
        r = requests.post(f"{API}/lab/orders", headers=H("doctor"),
                          json={"patient_id": pid, "test": "MRI Brain", "urgency": "low",
                                "notes": "phase9 no-vision"}, timeout=10)
        oid = r.json()["order_id"]
        r2 = requests.post(f"{API}/lab/results/{oid}/ai-diagnosis/acknowledge",
                           headers=H("doctor"), json={"agree": True}, timeout=10)
        assert r2.status_code == 400
        assert "run-vision" in r2.text.lower() or "no ai" in r2.text.lower()

    def test_ack_403_nurse(self):
        r = requests.post(f"{API}/lab/results/{self.order_id}/ai-diagnosis/acknowledge",
                          headers=H("nurse"), json={"agree": True}, timeout=10)
        assert r.status_code == 403

    def test_ack_403_patient(self):
        r = requests.post(f"{API}/lab/results/{self.order_id}/ai-diagnosis/acknowledge",
                          headers=H("patient"), json={"agree": True}, timeout=10)
        assert r.status_code == 403

    def test_ack_404_unknown(self):
        r = requests.post(f"{API}/lab/results/LAB-9999999/ai-diagnosis/acknowledge",
                          headers=H("doctor"), json={"agree": True}, timeout=10)
        assert r.status_code == 404

    def test_ack_persists(self):
        r = requests.post(f"{API}/lab/results/{self.order_id}/ai-diagnosis/acknowledge",
                          headers=H("doctor"),
                          json={"agree": True, "note": "Concur with AI; will follow up MRI."},
                          timeout=10)
        assert r.status_code == 200, r.text
        # verify persistence via /lab/results
        rr = requests.get(f"{API}/lab/results", headers=H("doctor"), timeout=10)
        assert rr.status_code == 200
        results = rr.json().get("results") if isinstance(rr.json(), dict) else rr.json()
        target = next((x for x in results if x.get("order_id") == self.order_id), None)
        assert target is not None
        ai = target.get("ai_diagnosis") or {}
        assert ai.get("acknowledged_by") == "doctor"
        assert ai.get("acknowledged_at")
        assert ai.get("radiologist_agrees") is True
        assert "Concur" in (ai.get("radiologist_note") or "")


# ════════════════════════ D. ePrescription QR ════════════════════════
def _first_rx_id_for_patient_user():
    """Get an Rx belonging to the 'patient' login (so we can test ownership)."""
    me = requests.get(f"{API}/auth/me", headers=H("patient"), timeout=10).json()
    pat_pid = me.get("linked_patient_id")
    if pat_pid:
        r = requests.get(f"{API}/patients/{pat_pid}/timeline", headers=H("doctor"), timeout=10)
        if r.status_code == 200:
            arr = r.json().get("prescriptions") or []
            if arr:
                return arr[0]["id"], pat_pid
    # fallback: any prescription
    pid, _ = _first_patient_id_uhid()
    r = requests.get(f"{API}/patients/{pid}/timeline", headers=H("doctor"), timeout=10)
    arr = r.json().get("prescriptions") or []
    assert arr, "no prescriptions seeded"
    return arr[0]["id"], pid


class TestRxQR:
    def test_qr_png_doctor(self):
        rx_id, _ = _first_rx_id_for_patient_user()
        r = requests.get(f"{API}/prescriptions/{rx_id}/qr", headers=H("doctor"), timeout=15)
        assert r.status_code == 200, r.text
        assert r.headers.get("content-type", "").startswith("image/png")
        assert r.content[:4] == b"\x89PNG"
        assert len(r.content) > 200

    def test_qr_png_404_unknown(self):
        r = requests.get(f"{API}/prescriptions/rx-bogus-xyz/qr", headers=H("doctor"), timeout=10)
        assert r.status_code == 404

    def test_qr_payload_doctor(self):
        rx_id, _ = _first_rx_id_for_patient_user()
        r = requests.get(f"{API}/prescriptions/{rx_id}/qr-payload", headers=H("doctor"), timeout=10)
        assert r.status_code == 200
        p = r.json()
        for k in ("rx_id", "exp", "sig", "iss", "ver"):
            assert k in p
        assert p["rx_id"] == rx_id
        assert p["iss"] == "meridian-hms"
        assert p["ver"] == 1
        assert int(p["exp"]) > int(time.time()) + 6 * 24 * 3600  # ~7d future

    def test_qr_payload_pharmacist_allowed(self):
        rx_id, _ = _first_rx_id_for_patient_user()
        r = requests.get(f"{API}/prescriptions/{rx_id}/qr-payload", headers=H("pharmacist"), timeout=10)
        assert r.status_code == 200

    def test_qr_patient_can_only_see_own(self):
        # Non-owner Rx → patient role should be 403
        pid_alt, uhid_alt = _first_patient_id_uhid()
        rr = requests.get(f"{API}/patients/{pid_alt}/timeline", headers=H("doctor"), timeout=10)
        arr = rr.json().get("prescriptions") or []
        if not arr:
            pytest.skip("no rx to test cross-patient access")
        me = requests.get(f"{API}/auth/me", headers=H("patient"), timeout=10).json()
        my_pid = me.get("linked_patient_id")
        target = next((x for x in arr if x.get("patient_id") != my_pid), None)
        if not target:
            pytest.skip("only patient's own rx available")
        r = requests.get(f"{API}/prescriptions/{target['id']}/qr", headers=H("patient"), timeout=10)
        assert r.status_code == 403


# ════════════════════════ E. Dispense by QR ════════════════════════
class TestDispenseByQR:
    def _fresh_rx_payload(self):
        """Create a brand-new rx so we can dispense it cleanly."""
        pid, uhid = _first_patient_id_uhid()
        # create rx via doctor route
        body = {"patient_uhid": uhid, "drug": "Paracetamol 500mg",
                "dose": "500mg", "frequency": "BID", "duration_days": 3, "notes": "phase9 qr"}
        r = requests.post(f"{API}/patients/{pid}/prescriptions", headers=H("doctor"), json=body, timeout=10)
        assert r.status_code in (200, 201), r.text
        rx = r.json()
        rx_id = rx.get("id") or rx.get("prescription", {}).get("id")
        assert rx_id
        # get signed payload
        r2 = requests.get(f"{API}/prescriptions/{rx_id}/qr-payload", headers=H("doctor"), timeout=10)
        assert r2.status_code == 200
        return rx_id, r2.json()

    def test_dispense_invalid_sig(self):
        _, payload = self._fresh_rx_payload()
        bad = dict(payload)
        bad["rx_id"] = "rx-tampered-xyz"  # keep sig from valid payload → mismatch
        r = requests.post(f"{API}/rx-queue/dispense-by-qr", headers=H("pharmacist"),
                          json={"qr_payload": bad, "quantity": 1}, timeout=10)
        assert r.status_code == 401

    def test_dispense_expired(self):
        _, payload = self._fresh_rx_payload()
        # craft an expired payload — requires same signing key, so mutate exp & re-sign locally is impossible
        # Instead: set exp in the past keeping sig → must fail (sig won't match new exp anyway → 401)
        expired = dict(payload)
        expired["exp"] = int(time.time()) - 100
        r = requests.post(f"{API}/rx-queue/dispense-by-qr", headers=H("pharmacist"),
                          json={"qr_payload": expired, "quantity": 1}, timeout=10)
        assert r.status_code == 401

    def test_dispense_ok_then_already(self):
        rx_id, payload = self._fresh_rx_payload()
        r = requests.post(f"{API}/rx-queue/dispense-by-qr", headers=H("pharmacist"),
                          json={"qr_payload": payload, "quantity": 1}, timeout=15)
        if r.status_code == 400 and "stock" in r.text.lower():
            pytest.skip("no pharmacy stock for Paracetamol — env not seeded")
        assert r.status_code == 200, r.text
        out = r.json()
        assert out.get("ok") is True
        assert out.get("method") == "qr"
        # second time → already dispensed
        r2 = requests.post(f"{API}/rx-queue/dispense-by-qr", headers=H("pharmacist"),
                           json={"qr_payload": payload, "quantity": 1}, timeout=10)
        assert r2.status_code == 400
        assert "dispensed" in r2.text.lower() or "already" in r2.text.lower()

    def test_dispense_rbac_403_doctor(self):
        _, payload = self._fresh_rx_payload()
        r = requests.post(f"{API}/rx-queue/dispense-by-qr", headers=H("doctor"),
                          json={"qr_payload": payload, "quantity": 1}, timeout=10)
        assert r.status_code == 403


# ════════════════════════ F. WebSocket vitals push ════════════════════════
@pytest.mark.asyncio
async def test_ws_vitals_push_from_simulator():
    """Open WS as nurse, trigger /iot/simulate, expect a {type:'vitals', ...} frame within ~6s."""
    nurse_token = _login("nurse")
    me = requests.get(f"{API}/auth/me", headers=H("nurse"), timeout=10).json()
    hosp = me.get("hospital_id") or "h-meridian-bgl"

    # Pick a patient
    pid, uhid = _first_patient_id_uhid()

    ws_url = f"{WS_BASE}/api/ws/alerts?token={nurse_token}&hospital_id={hosp}"

    received_vitals = []
    try:
        async with websockets.connect(ws_url, open_timeout=10, ping_interval=None) as ws:
            # Drain welcome/buffered alerts up to 1.5s
            try:
                while True:
                    msg = await asyncio.wait_for(ws.recv(), timeout=1.5)
            except asyncio.TimeoutError:
                pass

            # Trigger simulator (3 iterations × 2s)
            sim = requests.post(f"{API}/iot/simulate/{pid}", headers=H("doctor"),
                                json={"iterations": 3, "interval_seconds": 2, "abnormal": False},
                                timeout=10)
            assert sim.status_code == 200, sim.text

            # Listen for up to 12s
            deadline = time.time() + 12
            while time.time() < deadline:
                try:
                    raw = await asyncio.wait_for(ws.recv(), timeout=deadline - time.time())
                except asyncio.TimeoutError:
                    break
                try:
                    m = json.loads(raw)
                except Exception:
                    continue
                if m.get("type") == "vitals" and (m.get("patient_id") == pid or m.get("patient_uhid") == uhid):
                    received_vitals.append(m)
                    if len(received_vitals) >= 1:
                        break
    except Exception as e:
        pytest.fail(f"WS connect/recv error: {e}")

    assert received_vitals, "no vitals frame received from simulator over WS"
    v = received_vitals[0]
    for k in ("patient_id", "bp_sys", "bp_dia", "hr", "spo2", "ts"):
        assert k in v, f"vitals frame missing field {k}: {v}"


@pytest.mark.asyncio
async def test_ws_vitals_push_from_device_token():
    """Register a device, push a manual vital, expect a 'vitals' WS frame."""
    nurse_token = _login("nurse")
    me = requests.get(f"{API}/auth/me", headers=H("nurse"), timeout=10).json()
    hosp = me.get("hospital_id") or "h-meridian-bgl"

    pid, uhid = _first_patient_id_uhid()

    # register device
    rd = requests.post(f"{API}/iot/devices", headers=H("nurse"),
                       json={"patient_id": pid, "device_type": "Bedside Monitor", "location": "ICU-2"},
                       timeout=10)
    assert rd.status_code in (200, 201), rd.text
    dev_token = rd.json().get("device_token")
    assert dev_token

    ws_url = f"{WS_BASE}/api/ws/alerts?token={nurse_token}&hospital_id={hosp}"
    received = []
    async with websockets.connect(ws_url, open_timeout=10, ping_interval=None) as ws:
        try:
            while True:
                await asyncio.wait_for(ws.recv(), timeout=1.0)
        except asyncio.TimeoutError:
            pass

        # push vital (NO auth header — device token is auth)
        rp = requests.post(f"{API}/iot/vitals/{dev_token}",
                           json={"bp_sys": 120, "bp_dia": 80, "hr": 75, "temp": 98.6, "spo2": 98},
                           timeout=10)
        assert rp.status_code == 200, rp.text

        deadline = time.time() + 6
        while time.time() < deadline:
            try:
                raw = await asyncio.wait_for(ws.recv(), timeout=deadline - time.time())
            except asyncio.TimeoutError:
                break
            try:
                m = json.loads(raw)
            except Exception:
                continue
            if m.get("type") == "vitals" and m.get("patient_id") == pid:
                received.append(m)
                break

    assert received, "no vitals frame received after device push"
    assert received[0].get("source") in ("iot", "Bedside Monitor", "device") or received[0].get("source")
