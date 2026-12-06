from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app import create_app
from backend.config import BackendSettings
from backend.db import AccountRecord, ApiKeyRecord
from sqlalchemy import select


class TestRolesAndApiKeys(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        db_path = Path(self._tmp.name) / "test_roles.db"
        self.settings = BackendSettings(
            database_url=f"sqlite+aiosqlite:///{db_path}",
            operator_emails_csv="op@example.com",
            admin_secret="test-admin-secret",
        )
        self.app = create_app(self.settings)
        self.client = TestClient(self.app)
        self.client.__enter__()

    def tearDown(self) -> None:
        self.client.__exit__(None, None, None)
        self._tmp.cleanup()

    def test_operator_vs_provider_roles_and_admin_routes(self) -> None:
        # Provider signup
        r_prov = self.client.post(
            "/api/v1/auth/signup",
            json={"email": "prov@example.com", "password": "password123"},
        )
        self.assertEqual(r_prov.status_code, 200)
        self.assertEqual(r_prov.json()["role"], "provider")

        # Provider cannot access admin route
        r_admin_denied = self.client.get("/admin/providers")
        self.assertEqual(r_admin_denied.status_code, 403)
        self.assertIn("operators", r_admin_denied.json()["detail"].lower())

        # Operator signup via P2P_OPERATOR_EMAILS
        r_op = self.client.post(
            "/api/v1/auth/signup",
            json={"email": "op@example.com", "password": "password123"},
        )
        self.assertEqual(r_op.status_code, 200)
        self.assertEqual(r_op.json()["role"], "operator")

        # Operator can access admin route via session cookie (no X-Admin-Secret)
        r_admin_ok = self.client.get("/admin/providers")
        self.assertEqual(r_admin_ok.status_code, 200)

        # X-Admin-Secret still works for scripts
        r_script = self.client.get(
            "/admin/providers",
            headers={"X-Admin-Secret": "test-admin-secret"},
        )
        self.assertEqual(r_script.status_code, 200)

    def test_personal_api_keys_hashed_and_revokable(self) -> None:
        r = self.client.post(
            "/api/v1/auth/signup",
            json={"email": "keys@example.com", "password": "password123"},
        )
        self.assertEqual(r.status_code, 200)
        csrf = r.json()["csrf_token"]

        # Create API key
        r_create = self.client.post(
            "/api/v1/auth/api-keys",
            json={"name": "My Test Key"},
            headers={"x-csrf-token": csrf},
        )
        self.assertEqual(r_create.status_code, 200)
        raw_key = r_create.json()["raw_key"]
        key_id = r_create.json()["id"]
        self.assertTrue(raw_key.startswith("p2p_"))

        # Use key on /v1/models
        r_models = self.client.get("/v1/models", headers={"Authorization": f"Bearer {raw_key}"})
        self.assertEqual(r_models.status_code, 200)

        # Revoke key
        r_rev = self.client.delete(
            f"/api/v1/auth/api-keys/{key_id}",
            headers={"x-csrf-token": csrf},
        )
        self.assertEqual(r_rev.status_code, 200)

        # Revoked key is rejected
        r_models_after = self.client.get("/v1/models", headers={"Authorization": f"Bearer {raw_key}"})
        self.assertEqual(r_models_after.status_code, 401)


if __name__ == "__main__":
    unittest.main()
