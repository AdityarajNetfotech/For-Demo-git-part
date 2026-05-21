"""Tests for 4 new HMS enhancements: hospitals, patient timeline, lab attachments, WebSocket."""
import os
import io
import json
import asyncio
import pytest
import requests

try:
    import websockets
except ImportError:  # pragma: no cover
    websockets = None

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "https://hospital-hub-153.preview.emergentagent.com").rstrip("/")
API = f"{BASE_URL}/api"
WS_BASE = BASE_URL.replace("https://", "wss://").replace("http://", "ws://")


def _login(username, password):
    r = requests.post(f"{API}/auth/login", json={"username": username, "password": password}, timeout=15)
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


@pytest.fixture(scope="module")
def superadmin_token():
    return _login("superadmin", "SuperAdmin@123")


@pytest.fixture(scope="module")
def admin_token():
    return _login("admin", "Admin@123")


@pytest.fixture(scope="module")
def doctor_token():
    return _login("doctor", "Doctor@123")


@pytest.fixture(scope="module")
def nurse_token():
    return _login("nurse", "Nurse@123")


def _h(t):
    return {"Authorization": f"Bearer {t}"}


# ─── Hospitals (multi-tenancy) ─────────────────────────────────
class TestHospitals:
    def test_superadmin_lists_seeded_hospitals(self, superadmin_token):
        r = requests.get(f"{API}/hospitals", headers=_h(superadmin_token), timeout=15)
        assert r.status_code == 200, r.text
        data = r.json()
        assert isinstance(data, list)
        assert len(data) >= 4  # 4 seeded; admin may have added more
        ids = {h["id"] for h in data}
        assert {"h-meridian-bgl", "h-aurora-mum", "h-helix-del", "h-coastline-blr"}.issubset(ids)
        for h in data:
            for k in ("name", "city", "beds", "occupancy", "doctors", "code"):
                assert k in h

    def test_admin_can_list_hospitals(self, admin_token):
        r = requests.get(f"{API}/hospitals", headers=_h(admin_token), timeout=15)
        assert r.status_code == 200
        assert len(r.json()) >= 4

    def test_doctor_forbidden(self, doctor_token):
        r = requests.get(f"{API}/hospitals", headers=_h(doctor_token), timeout=15)
        assert r.status_code == 403

    def test_nurse_forbidden(self, nurse_token):
        r = requests.get(f"{API}/hospitals", headers=_h(nurse_token), timeout=15)
        assert r.status_code == 403

    def test_unauthenticated(self):
        r = requests.get(f"{API}/hospitals", timeout=15)
        assert r.status_code == 401


# ─── Patient Timeline drill-down ───────────────────────────────
class TestPatientTimeline:
    def test_timeline_for_seeded_patient(self, doctor_token):
        # pick first seeded patient
        plist = requests.get(f"{API}/patients", headers=_h(doctor_token), timeout=15).json()
        assert len(plist) > 0
        pid = plist[0]["id"]
        r = requests.get(f"{API}/patients/{pid}/timeline", headers=_h(doctor_token), timeout=20)
        assert r.status_code == 200, r.text
        d = r.json()
        for k in ("patient", "visits", "prescriptions", "claims", "vitals_history"):
            assert k in d
        assert d["patient"]["id"] == pid
        assert isinstance(d["visits"], list)
        # prescriptions hardcoded to 3 via rng.sample(... , 3)
        assert len(d["prescriptions"]) == 3
        for p in d["prescriptions"]:
            for k in ("id", "drug", "dose", "frequency", "duration", "prescribed_by", "date"):
                assert k in p
        assert 2 <= len(d["claims"]) <= 4
        for c in d["claims"]:
            for k in ("id", "tpa", "amount", "status", "submitted"):
                assert k in c
        assert len(d["vitals_history"]) == 7
        for v in d["vitals_history"]:
            for k in ("date", "bp_sys", "hr", "temp"):
                assert k in v

    def test_timeline_404(self, doctor_token):
        r = requests.get(f"{API}/patients/nonexistent-id-xyz/timeline", headers=_h(doctor_token), timeout=15)
        assert r.status_code == 404

    def test_timeline_unauth(self):
        r = requests.get(f"{API}/patients/anyid/timeline", timeout=15)
        assert r.status_code == 401


# ─── Lab attachments (object storage) ──────────────────────────
class TestLabAttachments:
    def _first_order_id(self, token):
        r = requests.get(f"{API}/lab/results", headers=_h(token), timeout=15)
        assert r.status_code == 200
        rows = r.json()["results"]
        assert len(rows) > 0
        # confirm attachment_count present
        assert "attachment_count" in rows[0]
        return rows[0]["order_id"]

    def test_lab_results_includes_attachment_count(self, doctor_token):
        r = requests.get(f"{API}/lab/results", headers=_h(doctor_token), timeout=15)
        assert r.status_code == 200
        for row in r.json()["results"]:
            assert "attachment_count" in row
            assert isinstance(row["attachment_count"], int)

    def test_upload_list_download_pdf(self, doctor_token):
        order_id = self._first_order_id(doctor_token)

        # tiny valid PDF
        pdf_bytes = (
            b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
        )
        files = {"file": ("TEST_report.pdf", io.BytesIO(pdf_bytes), "application/pdf")}
        r = requests.post(
            f"{API}/lab/results/{order_id}/upload",
            headers=_h(doctor_token),
            files=files,
            timeout=60,
        )
        assert r.status_code == 200, r.text
        rec = r.json()
        for k in ("id", "storage_path", "original_filename", "size", "content_type", "order_id"):
            assert k in rec
        assert rec["original_filename"] == "TEST_report.pdf"
        assert rec["size"] == len(pdf_bytes)
        assert rec["order_id"] == order_id
        att_id = rec["id"]

        # list
        l = requests.get(
            f"{API}/lab/results/{order_id}/attachments",
            headers=_h(doctor_token),
            timeout=15,
        )
        assert l.status_code == 200
        items = l.json()
        assert any(a["id"] == att_id for a in items)

        # attachment_count should now be >=1
        rows = requests.get(f"{API}/lab/results", headers=_h(doctor_token), timeout=15).json()["results"]
        match = next(r for r in rows if r["order_id"] == order_id)
        assert match["attachment_count"] >= 1

        # download via Authorization header
        d = requests.get(
            f"{API}/lab/attachments/{att_id}/download",
            headers=_h(doctor_token),
            timeout=30,
        )
        assert d.status_code == 200, d.text
        assert d.headers.get("Content-Type", "").startswith("application/pdf")
        assert d.content.startswith(b"%PDF")

        # Phase 6: signed URL flow replaces ?auth=<jwt>
        sig_resp = requests.get(f"{API}/lab/attachments/{att_id}/sign", headers=_h(doctor_token), timeout=15)
        assert sig_resp.status_code == 200
        sig_data = sig_resp.json()
        d2 = requests.get(
            f"{API}/lab/attachments/{att_id}/download",
            params={"sig": sig_data["sig"], "exp": sig_data["exp"], "uid": sig_data["uid"]},
            timeout=30,
        )
        assert d2.status_code == 200
        assert d2.content.startswith(b"%PDF")

    def test_upload_404_unknown_order(self, doctor_token):
        files = {"file": ("x.pdf", io.BytesIO(b"%PDF-1.4\n%%EOF"), "application/pdf")}
        r = requests.post(f"{API}/lab/results/NOPE-9999/upload", headers=_h(doctor_token), files=files, timeout=30)
        assert r.status_code == 404

    def test_download_rejects_deprecated_auth_query(self):
        """Phase 6: ?auth=<jwt> static-token query is no longer accepted (security)."""
        r = requests.get(f"{API}/lab/attachments/any-id/download?auth=bad.token.here", timeout=15)
        assert r.status_code == 401

    def test_download_no_token(self):
        r = requests.get(f"{API}/lab/attachments/any-id/download", timeout=15)
        assert r.status_code == 401


# ─── WebSocket alerts ───────────────────────────────────────────
@pytest.mark.skipif(websockets is None, reason="websockets not installed")
class TestWebSocketAlerts:
    def test_ws_welcome_message(self, doctor_token):
        async def _run():
            url = f"{WS_BASE}/api/ws/alerts?token={doctor_token}"
            async with websockets.connect(url, open_timeout=15) as ws:
                msg = await asyncio.wait_for(ws.recv(), timeout=10)
                data = json.loads(msg)
                assert data["id"] == "a-welcome"
                assert data["level"] == "info"
                assert "Real-time stream connected" in data["msg"]
        asyncio.run(_run())

    def test_ws_rejects_no_token(self):
        async def _run():
            url = f"{WS_BASE}/api/ws/alerts"
            try:
                async with websockets.connect(url, open_timeout=10) as ws:
                    await asyncio.wait_for(ws.recv(), timeout=5)
                pytest.fail("Should have closed")
            except websockets.exceptions.ConnectionClosed as e:
                assert e.code == 4401
            except websockets.exceptions.InvalidStatus as e:
                # some proxies translate close to HTTP error
                assert e.response.status_code in (401, 403, 4401)
        asyncio.run(_run())

    def test_ws_rejects_bad_token(self):
        async def _run():
            url = f"{WS_BASE}/api/ws/alerts?token=bad.jwt.token"
            try:
                async with websockets.connect(url, open_timeout=10) as ws:
                    await asyncio.wait_for(ws.recv(), timeout=5)
                pytest.fail("Should have closed")
            except websockets.exceptions.ConnectionClosed as e:
                assert e.code == 4401
            except websockets.exceptions.InvalidStatus as e:
                assert e.response.status_code in (401, 403, 4401)
        asyncio.run(_run())
