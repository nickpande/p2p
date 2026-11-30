from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest

import httpx

from backend.app import create_app
from backend.config import BackendSettings
from backend.db import Database, LinkCodeRecord, ProviderRecord
from shared.protocol import CapacityLimits, HardwareSpec, LinkRequest


class TestProviderSelfOnboarding(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        db_path = Path(self.tmpdir.name) / "test_onboarding.db"
        self.settings = BackendSettings(
            database_url=f"sqlite+aiosqlite:///{db_path}",
            admin_secret="test-admin-secret",
            api_keys_csv="test-user-key",
            require_provider_approval=False,
            max_devices_per_account=2,
            max_active_link_codes_per_account=2,
        )
        self.app = create_app(self.settings)
        await self.app.state.db.init()

    async def asyncTearDown(self) -> None:
        await self.app.state.db.close()
        self.tmpdir.cleanup()

    async def test_auth_signup_login_csrf_and_isolation(self) -> None:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app), base_url="http://test") as client:
            # 1. Signup Account A
            r_up = await client.post(
                "/api/v1/auth/signup",
                json={"email": "alice@example.com", "password": "securepassword123"},
            )
            self.assertEqual(r_up.status_code, 200)
            user_a = r_up.json()
            csrf_a = user_a["csrf_token"]
            self.assertEqual(user_a["status"], "active")

            # 2. Duplicate signup returns generic error
            r_dup = await client.post(
                "/api/v1/auth/signup",
                json={"email": "alice@example.com", "password": "securepassword123"},
            )
            self.assertEqual(r_dup.status_code, 400)

            # 3. Create device for Account A
            r_dev = await client.post(
                "/api/v1/provider/devices",
                json={"os": "linux", "nickname": "Alice Workstation"},
                headers={"x-csrf-token": csrf_a},
            )
            self.assertEqual(r_dev.status_code, 200)
            dev_a = r_dev.json()
            dev_id = dev_a["id"]
            code_a = dev_a["one_time_code"]

            # 4. Enforce max devices cap
            # Add 2nd device (max=2)
            r_dev2 = await client.post(
                "/api/v1/provider/devices",
                json={"os": "windows", "nickname": "Alice Laptop"},
                headers={"x-csrf-token": csrf_a},
            )
            self.assertEqual(r_dev2.status_code, 200)

            # Add 3rd device (should be blocked by cap)
            r_dev3 = await client.post(
                "/api/v1/provider/devices",
                json={"os": "linux", "nickname": "Alice Server"},
                headers={"x-csrf-token": csrf_a},
            )
            self.assertEqual(r_dev3.status_code, 400)
            self.assertIn("Device cap reached", r_dev3.json()["detail"])

            # 5. Signup Account B and verify isolation
            # Use a separate client session (separate cookies)
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app), base_url="http://test") as client_b:
                r_b = await client_b.post(
                    "/api/v1/auth/signup",
                    json={"email": "bob@example.com", "password": "passwordbob123"},
                )
                self.assertEqual(r_b.status_code, 200)
                csrf_b = r_b.json()["csrf_token"]

                # Account B listing devices sees empty list
                r_b_list = await client_b.get("/api/v1/provider/devices")
                self.assertEqual(r_b_list.status_code, 200)
                self.assertEqual(len(r_b_list.json()), 0)

                # Account B cannot read Account A's device
                r_b_get = await client_b.get(f"/api/v1/provider/devices/{dev_id}")
                self.assertEqual(r_b_get.status_code, 404)

                # Account B cannot pause Account A's device
                r_b_pause = await client_b.post(
                    f"/api/v1/provider/devices/{dev_id}/pause",
                    headers={"x-csrf-token": csrf_b},
                )
                self.assertEqual(r_b_pause.status_code, 404)

            # 6. Linking device A with the one-time code
            hw = HardwareSpec(
                os_name="Linux",
                arch="x86_64",
                cpu_model="AMD Ryzen 9",
                cpu_cores=16,
                ram_total_mb=32768,
                ram_free_mb=24576,
                disk_free_gb=120.0,
                hardware_fingerprint="alice_hw_fp_12345",
            )
            link_req = LinkRequest(
                one_time_code=code_a,
                hardware=hw,
                limits=CapacityLimits(cpu_pct=60.0),
            )
            r_link = await client.post("/api/v1/agents/link", json=link_req.model_dump())
            self.assertEqual(r_link.status_code, 200)
            self.assertEqual(r_link.json()["provider_id"], dev_id)

            # Code is single use: second link attempt with same code fails
            r_link_dup = await client.post("/api/v1/agents/link", json=link_req.model_dump())
            self.assertEqual(r_link_dup.status_code, 409)

            # Duplicate hardware fingerprint across another device is blocked
            code_dup_hw = r_dev2.json()["one_time_code"]
            link_dup_hw = LinkRequest(
                one_time_code=code_dup_hw,
                hardware=hw,  # same fingerprint
            )
            r_fp = await client.post("/api/v1/agents/link", json=link_dup_hw.model_dump())
            self.assertEqual(r_fp.status_code, 409)

            # 7. Device detail now shows is_linked=True and detected hardware
            r_dev_detail = await client.get(f"/api/v1/provider/devices/{dev_id}")
            self.assertEqual(r_dev_detail.status_code, 200)
            data = r_dev_detail.json()
            self.assertTrue(data["is_linked"])
            self.assertEqual(data["hardware"]["cpu_model"], "AMD Ryzen 9")

            # 8. Installer endpoints test
            r_sh = await client.get("/install/linux.sh")
            self.assertEqual(r_sh.status_code, 200)
            self.assertIn("#!/usr/bin/env bash", r_sh.text)

            r_ps = await client.get("/install/windows.ps1")
            self.assertEqual(r_ps.status_code, 200)
            self.assertIn("p2p-agent", r_ps.text)

            # 9. Onboarding OS content test
            r_os_linux = await client.get("/api/v1/provider/onboarding/linux")
            self.assertEqual(r_os_linux.status_code, 200)
            self.assertTrue(r_os_linux.json()["supported"])
            self.assertIn("curl", r_os_linux.json()["install_command_template"])

            r_os_mac = await client.get("/api/v1/provider/onboarding/macos")
            self.assertEqual(r_os_mac.status_code, 200)
            self.assertEqual(r_os_mac.json()["status_badge"], "Experimental, CPU only")

    async def test_require_provider_approval_flow(self) -> None:
        # App with require_provider_approval = True
        app_approval = create_app(
            BackendSettings(
                database_url="sqlite+aiosqlite:///:memory:",
                admin_secret="adm-secret",
                require_provider_approval=True,
            )
        )
        await app_approval.state.db.init()
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app_approval), base_url="http://test") as client:
            # 1. Signup creates a "pending" account
            r_up = await client.post(
                "/api/v1/auth/signup",
                json={"email": "charlie@example.com", "password": "password12345"},
            )
            self.assertEqual(r_up.status_code, 200)
            data = r_up.json()
            self.assertEqual(data["status"], "pending")
            csrf = data["csrf_token"]
            acc_id = data["id"]

            # 2. Pending account cannot create devices (HTTP 403)
            r_dev = await client.post(
                "/api/v1/provider/devices",
                json={"os": "linux"},
                headers={"x-csrf-token": csrf},
            )
            self.assertEqual(r_dev.status_code, 403)
            self.assertIn("pending operator approval", r_dev.json()["detail"])

            # 3. Admin views pending accounts and approves Charlie
            r_pending = await client.get(
                "/admin/accounts/pending",
                headers={"X-Admin-Secret": "adm-secret"},
            )
            self.assertEqual(r_pending.status_code, 200)
            self.assertEqual(len(r_pending.json()["accounts"]), 1)

            r_approve = await client.post(
                f"/admin/accounts/{acc_id}/approve",
                headers={"X-Admin-Secret": "adm-secret"},
            )
            self.assertEqual(r_approve.status_code, 200)

            # 4. Now Charlie can create devices
            r_dev_ok = await client.post(
                "/api/v1/provider/devices",
                json={"os": "linux"},
                headers={"x-csrf-token": csrf},
            )
            self.assertEqual(r_dev_ok.status_code, 200)
