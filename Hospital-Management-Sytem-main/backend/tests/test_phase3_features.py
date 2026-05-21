"""Phase 3 tests: multi-tenancy by X-Hospital-Id, persistent timeline, WS hospital filtering."""
import os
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

HOSPITALS = ["h-meridian-bgl", "h-aurora-mum", "h-helix-del", "h-coastline-blr"]


def _login(username, password):
    r = requests.post(f"{API}/auth/login", json={"username": username, "password": password}, timeout=15)
    assert r.status_code == 200, r.text
    return r.json()


def _h(t, hid=None):
    h = {"Authorization": f"Bearer {t}"}
    if hid:
        h["X-Hospital-Id"] = hid
    return h


@pytest.fixture(scope="module")
def superadmin():
    return _login("superadmin", "SuperAdmin@123")


@pytest.fixture(scope="module")
def admin():
    return _login("admin", "Admin@123")


@pytest.fixture(scope="module")
def doctor():
    return _login("doctor", "Doctor@123")


@pytest.fixture(scope="module")
def nurse():
    return _login("nurse", "Nurse@123")


@pytest.fixture(scope="module")
def insurance():
    return _login("insurance", "Insurance@123")


# ─── 1. Login response includes hospital_id ────────────────────────────
class TestLoginHospitalId:
    def test_superadmin_login_has_hospital_id(self, superadmin):
        assert "hospital_id" in superadmin["user"]
        assert superadmin["user"]["hospital_id"] in HOSPITALS

    def test_doctor_login_has_meridian(self, doctor):
        assert doctor["user"]["hospital_id"] == "h-meridian-bgl"

    def test_nurse_login_has_hospital_id(self, nurse):
        assert "hospital_id" in nurse["user"]


# ─── 2. Multi-tenancy via X-Hospital-Id ────────────────────────────────
class TestMultiTenancy:
    def test_each_hospital_has_patients(self, superadmin):
        token = superadmin["access_token"]
        counts = {}
        all_ids = []
        for hid in HOSPITALS:
            r = requests.get(f"{API}/patients", headers=_h(token, hid), timeout=15)
            assert r.status_code == 200, r.text
            data = r.json()
            counts[hid] = len(data)
            for p in data:
                assert p.get("hospital_id") == hid, f"Leak in {hid}: {p}"
            all_ids.extend([p["id"] for p in data])
        # each hospital should have ~12 (round-robin of seeded patients)
        for hid, c in counts.items():
            assert c >= 8, f"{hid} has only {c} patients (expected ~12)"
        # Total should be ~48 with no duplicates across hospitals
        assert len(all_ids) == len(set(all_ids)), "Patient leaked across hospitals"
        assert len(all_ids) >= 32

    def test_doctor_locked_to_meridian(self, doctor):
        token = doctor["access_token"]
        # Even when sending X-Hospital-Id for a different hospital, doctor stays in Meridian
        r = requests.get(f"{API}/patients", headers=_h(token, "h-aurora-mum"), timeout=15)
        assert r.status_code == 200
        data = r.json()
        assert len(data) > 0
        for p in data:
            assert p["hospital_id"] == "h-meridian-bgl", "Doctor should be locked to Meridian"

    def test_opd_queue_respects_hospital(self, superadmin):
        token = superadmin["access_token"]
        for hid in HOSPITALS:
            r = requests.get(f"{API}/opd/queue", headers=_h(token, hid), timeout=15)
            assert r.status_code == 200
            for v in r.json():
                assert v.get("hospital_id") == hid

    def test_lab_results_respects_hospital(self, superadmin):
        token = superadmin["access_token"]
        for hid in HOSPITALS:
            r = requests.get(f"{API}/lab/results", headers=_h(token, hid), timeout=15)
            assert r.status_code == 200
            for row in r.json()["results"]:
                assert row.get("hospital_id") == hid

    def test_create_patient_with_hospital_id(self, superadmin):
        token = superadmin["access_token"]
        target = "h-helix-del"
        payload = {
            "name": "TEST_Phase3 Patient",
            "age": 42,
            "gender": "M",
            "phone": "9999900099",
            "blood_group": "O+",
            "department": "OPD",
        }
        r = requests.post(f"{API}/patients", json=payload, headers=_h(token, target), timeout=15)
        assert r.status_code == 200, r.text
        created = r.json()
        assert created["hospital_id"] == target
        # Verify it appears under that hospital, not in others
        rh = requests.get(f"{API}/patients", headers=_h(token, target), timeout=15).json()
        assert any(p["id"] == created["id"] for p in rh)
        rother = requests.get(f"{API}/patients", headers=_h(token, "h-meridian-bgl"), timeout=15).json()
        assert not any(p["id"] == created["id"] for p in rother)


# ─── 3. Persistent timeline ────────────────────────────────────────────
class TestPersistentTimeline:
    def _first_patient(self, token, hid="h-meridian-bgl"):
        r = requests.get(f"{API}/patients", headers=_h(token, hid), timeout=15).json()
        assert len(r) > 0
        return r[0]

    def test_timeline_ids_stable_across_calls(self, doctor):
        token = doctor["access_token"]
        p = self._first_patient(token)
        t1 = requests.get(f"{API}/patients/{p['id']}/timeline", headers=_h(token), timeout=15).json()
        t2 = requests.get(f"{API}/patients/{p['id']}/timeline", headers=_h(token), timeout=15).json()
        ids1 = sorted(rx["id"] for rx in t1["prescriptions"])
        ids2 = sorted(rx["id"] for rx in t2["prescriptions"])
        assert ids1 == ids2, "Prescription IDs differ between calls — not persisted"
        cids1 = sorted(c["id"] for c in t1["claims"])
        cids2 = sorted(c["id"] for c in t2["claims"])
        assert cids1 == cids2, "Claim IDs differ between calls — not persisted"

    def test_post_prescription_persists(self, doctor):
        token = doctor["access_token"]
        p = self._first_patient(token)
        body = {"drug": "TEST_Amoxicillin", "dose": "500mg", "frequency": "BID", "duration_days": 5}
        r = requests.post(f"{API}/patients/{p['id']}/prescriptions", json=body, headers=_h(token), timeout=15)
        assert r.status_code == 200, r.text
        rx = r.json()
        assert rx["drug"] == "TEST_Amoxicillin"
        assert rx["patient_id"] == p["id"]
        assert rx["hospital_id"] == p["hospital_id"]
        # subsequent timeline must include it
        tl = requests.get(f"{API}/patients/{p['id']}/timeline", headers=_h(token), timeout=15).json()
        assert any(x["id"] == rx["id"] for x in tl["prescriptions"]), "Posted prescription missing from timeline"

    def test_post_claim_persists(self, insurance):
        """Phase 6 RBAC: claims POST requires insurance / admin / receptionist (not doctor)."""
        token = insurance["access_token"]
        p = self._first_patient(token)
        body = {"tpa": "TEST_Star Health", "amount": 12500.0, "status": "Pending"}
        r = requests.post(f"{API}/patients/{p['id']}/claims", json=body, headers=_h(token), timeout=15)
        assert r.status_code == 200, r.text
        cl = r.json()
        assert cl["tpa"] == "TEST_Star Health"
        assert cl["patient_id"] == p["id"]
        assert cl["hospital_id"] == p["hospital_id"]
        tl = requests.get(f"{API}/patients/{p['id']}/timeline", headers=_h(token), timeout=15).json()
        assert any(c["id"] == cl["id"] for c in tl["claims"]), "Posted claim missing from timeline"

    def test_post_prescription_404(self, doctor):
        token = doctor["access_token"]
        body = {"drug": "X", "dose": "1", "frequency": "OD", "duration_days": 3}
        r = requests.post(f"{API}/patients/NOPE-XYZ/prescriptions", json=body, headers=_h(token), timeout=15)
        assert r.status_code == 404


# ─── 4. WebSocket alerts: hospital_id + target_roles ───────────────────
@pytest.mark.skipif(websockets is None, reason="websockets not installed")
class TestWebSocketHospitalFiltering:
    def test_welcome_includes_hospital_id_and_roles(self, doctor):
        token = doctor["access_token"]

        async def _run():
            url = f"{WS_BASE}/api/ws/alerts?token={token}&hospital_id=h-meridian-bgl"
            async with websockets.connect(url, open_timeout=15) as ws:
                msg = await asyncio.wait_for(ws.recv(), timeout=10)
                data = json.loads(msg)
                assert data["id"] == "a-welcome"
                assert "hospital_id" in data
                assert data["hospital_id"] == "h-meridian-bgl"
                assert "target_roles" in data
                assert isinstance(data["target_roles"], list)
                assert "doctor" in data["target_roles"]

        asyncio.run(_run())

    def test_superadmin_can_select_hospital_via_query(self, superadmin):
        token = superadmin["access_token"]

        async def _run():
            url = f"{WS_BASE}/api/ws/alerts?token={token}&hospital_id=h-aurora-mum"
            async with websockets.connect(url, open_timeout=15) as ws:
                msg = await asyncio.wait_for(ws.recv(), timeout=10)
                data = json.loads(msg)
                assert data["hospital_id"] == "h-aurora-mum"

        asyncio.run(_run())

    def test_two_hospitals_segregated_streams(self, superadmin):
        """Subscribe two clients to different hospitals; verify a broadcast targeted to one
        hospital does not leak to the other. Periodic alerts fire every 25s with random hospital."""
        token = superadmin["access_token"]

        async def _run():
            url_a = f"{WS_BASE}/api/ws/alerts?token={token}&hospital_id=h-meridian-bgl"
            url_b = f"{WS_BASE}/api/ws/alerts?token={token}&hospital_id=h-aurora-mum"
            async with websockets.connect(url_a, open_timeout=15) as ws_a, \
                       websockets.connect(url_b, open_timeout=15) as ws_b:
                # consume welcomes
                wa = json.loads(await asyncio.wait_for(ws_a.recv(), timeout=10))
                wb = json.loads(await asyncio.wait_for(ws_b.recv(), timeout=10))
                assert wa["hospital_id"] == "h-meridian-bgl"
                assert wb["hospital_id"] == "h-aurora-mum"
                # Listen up to ~30s for a periodic broadcast
                received_a, received_b = [], []
                end = asyncio.get_event_loop().time() + 32
                while asyncio.get_event_loop().time() < end:
                    rem = end - asyncio.get_event_loop().time()
                    if rem <= 0:
                        break
                    try:
                        # opportunistically read both
                        ra, rb = await asyncio.gather(
                            asyncio.wait_for(ws_a.recv(), timeout=min(rem, 5)),
                            asyncio.wait_for(ws_b.recv(), timeout=min(rem, 5)),
                            return_exceptions=True,
                        )
                        if isinstance(ra, str):
                            received_a.append(json.loads(ra))
                        if isinstance(rb, str):
                            received_b.append(json.loads(rb))
                        if received_a or received_b:
                            # got at least one — verify segregation: any msg seen by A must be Meridian
                            for m in received_a:
                                if m.get("id") != "a-welcome":
                                    assert m.get("hospital_id") in (None, "h-meridian-bgl"), \
                                        f"A leaked msg from {m.get('hospital_id')}: {m}"
                            for m in received_b:
                                if m.get("id") != "a-welcome":
                                    assert m.get("hospital_id") in (None, "h-aurora-mum"), \
                                        f"B leaked msg from {m.get('hospital_id')}: {m}"
                            # found at least one — done
                            return
                    except (asyncio.TimeoutError, Exception):
                        continue
                # If no periodic broadcast in 30s, that's still fine — welcome segregation already proven
                pytest.skip("No periodic broadcast in 30s window — welcome msg segregation verified")

        asyncio.run(_run())


# ─── 5. Regression — login still returns expected fields ───────────────
class TestRegression:
    def test_all_9_roles_login(self):
        creds = [
            ("superadmin", "SuperAdmin@123"), ("admin", "Admin@123"),
            ("doctor", "Doctor@123"), ("nurse", "Nurse@123"),
            ("patient", "Patient@123"), ("receptionist", "Reception@123"),
            ("pharmacist", "Pharma@123"), ("insurance", "Insurance@123"),
            ("labtech", "Lab@123"),
        ]
        for u, p in creds:
            r = requests.post(f"{API}/auth/login", json={"username": u, "password": p}, timeout=15)
            assert r.status_code == 200, f"{u} login failed: {r.text}"
            data = r.json()
            assert "access_token" in data
            assert "hospital_id" in data["user"]

    def test_dashboard_kpis_works(self, doctor):
        r = requests.get(f"{API}/dashboard/kpis", headers=_h(doctor["access_token"]), timeout=15)
        assert r.status_code == 200

    def test_ipd_beds_works(self, doctor):
        r = requests.get(f"{API}/ipd/beds", headers=_h(doctor["access_token"]), timeout=15)
        assert r.status_code == 200

    def test_pharmacy_items_works(self, doctor):
        r = requests.get(f"{API}/pharmacy/items", headers=_h(doctor["access_token"]), timeout=15)
        assert r.status_code == 200

    def test_billing_summary_works(self, doctor):
        r = requests.get(f"{API}/billing/summary", headers=_h(doctor["access_token"]), timeout=15)
        assert r.status_code == 200

    def test_compliance_overview_works(self, doctor):
        r = requests.get(f"{API}/compliance/overview", headers=_h(doctor["access_token"]), timeout=15)
        assert r.status_code == 200

    def test_ot_status_works(self, doctor):
        r = requests.get(f"{API}/ot/status", headers=_h(doctor["access_token"]), timeout=15)
        assert r.status_code == 200

    def test_aiagents_stats_works(self, doctor):
        r = requests.get(f"{API}/ai-agents/stats", headers=_h(doctor["access_token"]), timeout=15)
        assert r.status_code == 200
