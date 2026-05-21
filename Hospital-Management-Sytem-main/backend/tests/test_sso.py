"""SSO multi-tenant OIDC + SDK install reference tests (Sprint 14)."""
import os
import secrets
from datetime import datetime, timezone, timedelta

import pytest
import requests
from pymongo import MongoClient

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "https://hospital-hub-153.preview.emergentagent.com").rstrip("/")
API = f"{BASE_URL}/api"

MONGO_URL = os.environ.get("MONGO_URL", "mongodb://localhost:27017")
DB_NAME = os.environ.get("DB_NAME", "hms_database")

HOSPITAL_ID = "h-meridian-bgl"
DOMAIN = "meridian-hospital.com"
DISCOVERY = "https://accounts.google.com/.well-known/openid-configuration"


# ───────── fixtures ─────────
@pytest.fixture(scope="module")
def mongo():
    c = MongoClient(MONGO_URL)
    yield c[DB_NAME]
    # cleanup
    c[DB_NAME].sso_configs.delete_many({"hospital_id": HOSPITAL_ID})
    c[DB_NAME].sso_codes.delete_many({"code": {"$regex": "^TEST_"}})
    c.close()


def _login(username, password):
    r = requests.post(f"{API}/auth/login", json={"username": username, "password": password}, timeout=10)
    assert r.status_code == 200, f"Login failed for {username}: {r.text}"
    return r.json()["access_token"]


@pytest.fixture(scope="module")
def super_token():
    return _login("superadmin", "SuperAdmin@123")


@pytest.fixture(scope="module")
def admin_token():
    return _login("admin", "Admin@123")


@pytest.fixture(scope="module")
def doctor_token():
    return _login("doctor", "Doctor@123")


def _h(t): return {"Authorization": f"Bearer {t}"}


# ───────── SSO Config CRUD ─────────
class TestSSOConfigCRUD:
    def test_a_create_as_superadmin(self, super_token, mongo):
        # cleanup any prior
        mongo.sso_configs.delete_many({"hospital_id": HOSPITAL_ID})
        payload = {
            "hospital_id": HOSPITAL_ID,
            "issuer": "https://accounts.google.com",
            "discovery_url": DISCOVERY,
            "client_id": "test",
            "client_secret": "test-secret-XYZ",
            "scopes": ["openid", "email", "profile"],
            "allowed_email_domains": [DOMAIN],
            "role_claim_path": "groups",
            "role_mapping": {"hms-doctors": "doctor", "hms-admins": "hospital_admin"},
        }
        r = requests.post(f"{API}/sso/configs", json=payload, headers=_h(super_token), timeout=10)
        assert r.status_code == 200, r.text
        assert r.json()["ok"] is True

    def test_b_list_redacts_client_secret(self, super_token):
        r = requests.get(f"{API}/sso/configs", headers=_h(super_token), timeout=10)
        assert r.status_code == 200
        cfgs = r.json()
        assert any(c["hospital_id"] == HOSPITAL_ID for c in cfgs)
        for c in cfgs:
            assert "client_secret" not in c, "client_secret must be redacted in list"
        ours = [c for c in cfgs if c["hospital_id"] == HOSPITAL_ID][0]
        assert DOMAIN in ours["allowed_email_domains"]
        assert ours["role_mapping"]["hms-doctors"] == "doctor"

    def test_c_doctor_403_on_post(self, doctor_token):
        r = requests.post(f"{API}/sso/configs", json={
            "hospital_id": HOSPITAL_ID, "issuer": "x", "discovery_url": "x",
            "client_id": "x", "client_secret": "x", "allowed_email_domains": ["x.com"],
        }, headers=_h(doctor_token), timeout=10)
        assert r.status_code == 403

    def test_d_doctor_403_on_delete(self, doctor_token):
        r = requests.delete(f"{API}/sso/configs/{HOSPITAL_ID}", headers=_h(doctor_token), timeout=10)
        assert r.status_code == 403

    def test_e_hospital_admin_403_on_other_hospital(self, admin_token):
        r = requests.post(f"{API}/sso/configs", json={
            "hospital_id": "h-other-hospital", "issuer": "x", "discovery_url": "x",
            "client_id": "x", "client_secret": "x", "allowed_email_domains": ["x.com"],
        }, headers=_h(admin_token), timeout=10)
        assert r.status_code == 403


# ───────── Availability ─────────
class TestAvailability:
    def test_configured_domain_returns_available(self, super_token):
        r = requests.post(f"{API}/sso/check-availability",
                          json={"email": "dr.alice@meridian-hospital.com"}, timeout=10)
        assert r.status_code == 200
        d = r.json()
        assert d["available"] is True
        assert d["hospital_id"] == HOSPITAL_ID
        assert d["sso_type"] == "oidc"
        assert "issuer_label" in d and d["issuer_label"]

    def test_unconfigured_domain_returns_unavailable(self):
        r = requests.post(f"{API}/sso/check-availability",
                          json={"email": "alice@nowhere-totally-fake.com"}, timeout=10)
        assert r.status_code == 200
        assert r.json()["available"] is False

    def test_malformed_email(self):
        r = requests.post(f"{API}/sso/check-availability",
                          json={"email": "not-an-email"}, timeout=10)
        assert r.status_code == 200
        assert r.json()["available"] is False


# ───────── OIDC redirect ─────────
class TestOIDCLogin:
    def test_unknown_hospital_404(self):
        r = requests.get(f"{API}/sso/oidc/h-nonexistent/login",
                         allow_redirects=False, timeout=15)
        assert r.status_code == 404

    def test_redirects_to_google_authorize(self):
        r = requests.get(f"{API}/sso/oidc/{HOSPITAL_ID}/login",
                         allow_redirects=False, timeout=20)
        assert r.status_code == 302, f"Expected 302, got {r.status_code}: {r.text[:200]}"
        loc = r.headers.get("Location", "")
        assert "accounts.google.com" in loc
        assert "response_type=code" in loc
        assert "code_challenge_method=S256" in loc
        assert "state=" in loc
        assert "nonce=" in loc
        assert "code_challenge=" in loc


# ───────── Exchange code ─────────
class TestExchangeCode:
    def test_unknown_code_400(self):
        r = requests.post(f"{API}/sso/exchange-code",
                          json={"code": "TEST_does_not_exist_xyz"}, timeout=10)
        assert r.status_code == 400

    def test_empty_code_400(self):
        r = requests.post(f"{API}/sso/exchange-code", json={}, timeout=10)
        assert r.status_code == 400

    def test_valid_code_single_use(self, mongo):
        code = f"TEST_{secrets.token_urlsafe(16)}"
        # Insert directly
        mongo.sso_codes.insert_one({
            "code": code,
            "token": "fake-jwt-token-abc123",
            "username": "dr.alice@meridian-hospital.com",
            "hospital_id": HOSPITAL_ID,
            "expires_at": datetime.now(timezone.utc) + timedelta(seconds=120),
        })
        r1 = requests.post(f"{API}/sso/exchange-code", json={"code": code}, timeout=10)
        assert r1.status_code == 200, r1.text
        d = r1.json()
        assert d["access_token"] == "fake-jwt-token-abc123"
        assert d["token_type"] == "bearer"
        assert d["username"] == "dr.alice@meridian-hospital.com"
        assert d["hospital_id"] == HOSPITAL_ID

        # second use must fail
        r2 = requests.post(f"{API}/sso/exchange-code", json={"code": code}, timeout=10)
        assert r2.status_code == 400, "Code must be single-use"


# ───────── DELETE config ─────────
class TestDelete:
    def test_z_superadmin_can_delete(self, super_token):
        r = requests.delete(f"{API}/sso/configs/{HOSPITAL_ID}",
                            headers=_h(super_token), timeout=10)
        assert r.status_code == 200
        # 404 on second
        r2 = requests.delete(f"{API}/sso/configs/{HOSPITAL_ID}",
                             headers=_h(super_token), timeout=10)
        assert r2.status_code == 404


# ───────── Regression smoke ─────────
class TestRegression:
    def test_superadmin_login(self):
        r = requests.post(f"{API}/auth/login",
                          json={"username": "superadmin", "password": "SuperAdmin@123"}, timeout=10)
        assert r.status_code == 200
        assert "access_token" in r.json()

    def test_compliance_sla(self, super_token):
        r = requests.get(f"{API}/compliance/sla", headers=_h(super_token), timeout=10)
        assert r.status_code == 200

    def test_webhooks_list(self, super_token):
        r = requests.get(f"{API}/webhooks", headers=_h(super_token), timeout=10)
        assert r.status_code == 200
        assert isinstance(r.json(), list)

    def test_all_role_logins(self):
        roles = [
            ("admin", "Admin@123"),
            ("doctor", "Doctor@123"),
            ("nurse", "Nurse@123"),
            ("patient", "Patient@123"),
            ("receptionist", "Reception@123"),
            ("pharmacist", "Pharma@123"),
            ("insurance", "Insurance@123"),
            ("labtech", "Lab@123"),
            ("compliance", "Compliance@123"),
        ]
        for u, p in roles:
            r = requests.post(f"{API}/auth/login", json={"username": u, "password": p}, timeout=10)
            assert r.status_code == 200, f"Login failed for {u}"
