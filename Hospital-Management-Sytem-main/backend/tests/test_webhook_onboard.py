"""Sprint B regression tests — webhook onboard backend (POST/GET/test/DELETE) + SLA + RBAC."""
import os
import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "https://hospital-hub-153.preview.emergentagent.com").rstrip("/")
API = f"{BASE_URL}/api"


def _login(username, password):
    r = requests.post(f"{API}/auth/login", json={"username": username, "password": password}, timeout=15)
    if r.status_code != 200:
        pytest.skip(f"login failed for {username}: {r.status_code} {r.text[:200]}")
    return r.json().get("access_token")


@pytest.fixture(scope="module")
def super_token():
    return _login("superadmin", "SuperAdmin@123")


@pytest.fixture(scope="module")
def doctor_token():
    return _login("doctor", "Doctor@123")


def _hdrs(tok):
    return {"Authorization": f"Bearer {tok}", "Content-Type": "application/json"}


@pytest.fixture(scope="module")
def created_webhook(super_token):
    """Create a webhook used across tests; cleanup at end."""
    payload = {
        "name": "TEST_onboard_wh",
        "url": "https://httpbin.org/post",
        "events": ["patient.created", "prescription.created"],
    }
    r = requests.post(f"{API}/webhooks", json=payload, headers=_hdrs(super_token), timeout=15)
    assert r.status_code in (200, 201), f"create webhook failed: {r.status_code} {r.text}"
    data = r.json()
    assert "id" in data and "signing_secret" in data, "secret/id missing"
    assert data["signing_secret"].startswith("whsec_") or len(data["signing_secret"]) > 16
    yield data
    # teardown
    try:
        requests.delete(f"{API}/webhooks/{data['id']}", headers=_hdrs(super_token), timeout=10)
    except Exception:
        pass


class TestWebhookCRUD:
    def test_post_webhook_valid(self, created_webhook):
        assert created_webhook["url"] == "https://httpbin.org/post"
        assert "patient.created" in created_webhook["events"]

    def test_post_webhook_invalid_event(self, super_token):
        bad = {"name": "TEST_bad_wh", "url": "https://httpbin.org/post", "events": ["nonexistent.event"]}
        r = requests.post(f"{API}/webhooks", json=bad, headers=_hdrs(super_token), timeout=10)
        assert r.status_code in (400, 422), f"expected 4xx for invalid event, got {r.status_code}"

    def test_get_webhooks_no_secret_leak(self, super_token, created_webhook):
        r = requests.get(f"{API}/webhooks", headers=_hdrs(super_token), timeout=10)
        assert r.status_code == 200
        body = r.json()
        # find our hook
        ours = [w for w in body if w.get("id") == created_webhook["id"]]
        assert ours, "created webhook missing from list"
        for w in body:
            assert "secret_hash" not in w, "secret_hash leaked in list response"
            assert "signing_secret" not in w, "raw signing_secret leaked in list"

    def test_post_webhook_test_delivery(self, super_token, created_webhook):
        r = requests.post(
            f"{API}/webhooks/test",
            json={"wid": created_webhook["id"], "event": "patient.created"},
            headers=_hdrs(super_token),
            timeout=20,
        )
        assert r.status_code == 200, f"test delivery {r.status_code} {r.text}"
        body = r.json()
        assert body.get("ok") is True, f"delivery not ok: {body}"
        assert 200 <= body.get("status_code", 0) < 300

    def test_rbac_doctor_cannot_register(self, doctor_token):
        r = requests.post(
            f"{API}/webhooks",
            json={"name": "TEST_doc_wh", "url": "https://httpbin.org/post", "events": ["patient.created"]},
            headers=_hdrs(doctor_token),
            timeout=10,
        )
        assert r.status_code == 403, f"expected 403 for doctor, got {r.status_code}"

    def test_delete_webhook(self, super_token):
        # create, delete, confirm gone
        r = requests.post(
            f"{API}/webhooks",
            json={"name": "TEST_del_wh", "url": "https://httpbin.org/post", "events": ["patient.created"]},
            headers=_hdrs(super_token),
            timeout=10,
        )
        assert r.status_code in (200, 201)
        wid = r.json()["id"]
        d = requests.delete(f"{API}/webhooks/{wid}", headers=_hdrs(super_token), timeout=10)
        assert d.status_code in (200, 204)
        # Confirm deletion via list
        lst = requests.get(f"{API}/webhooks", headers=_hdrs(super_token), timeout=10).json()
        assert all(w.get("id") != wid for w in lst), "webhook not removed after delete"


class TestSLAEndpoint:
    def test_sla_full_payload(self, super_token):
        r = requests.get(f"{API}/compliance/sla", headers=_hdrs(super_token), timeout=15)
        assert r.status_code == 200, f"sla {r.status_code} {r.text[:200]}"
        body = r.json()
        # required keys per iteration_13
        for k in ["audit", "security", "integrity", "interop"]:
            assert k in body, f"sla missing key {k}"


class TestLiveEventEmission:
    def test_patient_created_increments_delivery(self, super_token, created_webhook):
        # baseline
        before = requests.get(f"{API}/webhooks", headers=_hdrs(super_token), timeout=10).json()
        prev = next((w.get("delivery_count", 0) for w in before if w["id"] == created_webhook["id"]), 0)
        # create patient
        pat = {
            "name": "TEST_onboard_emit",
            "age": 31,
            "gender": "male",
            "phone": "+15551112222",
            "email": "test_onboard_emit@example.com",
            "department": "General",
        }
        r = requests.post(f"{API}/patients", json=pat, headers=_hdrs(super_token), timeout=15)
        assert r.status_code in (200, 201), f"patient create failed: {r.status_code} {r.text}"
        # allow background delivery
        import time
        time.sleep(4)
        after = requests.get(f"{API}/webhooks", headers=_hdrs(super_token), timeout=10).json()
        nxt = next((w.get("delivery_count", 0) for w in after if w["id"] == created_webhook["id"]), 0)
        assert nxt >= prev + 1, f"delivery_count did not increment: {prev} -> {nxt}"
