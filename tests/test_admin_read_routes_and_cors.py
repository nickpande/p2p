from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app import create_app
from backend.config import BackendSettings
from shared.protocol import CapacityLimits, HardwareSpec


def _hw(fp: str) -> dict:
    return HardwareSpec(
        os_name="Linux",
        arch="x86_64",
        cpu_model="Ryzen 7",
        cpu_cores=16,
        ram_total_mb=32768,
        ram_free_mb=16384,
        gpu_name="RTX 4060",
        vram_total_mb=8192,
        vram_free_mb=7500,
        disk_free_gb=250.0,
        upload_mbps=45.0,
        download_mbps=120.0,
        latency_ms=11.0,
        benchmark_tps=38.5,
        hardware_fingerprint=fp,
    ).model_dump()


class TestAdminReadRoutesAndCors(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        db_path = Path(self.tmpdir.name) / "admin_routes.db"
        self.settings = BackendSettings(
            database_url=f"sqlite+aiosqlite:///{db_path}",
            admin_secret="admin-sec",
            api_keys_csv="user-sec",
            cors_origins_csv="http://localhost:5173",
        )
        self.app = create_app(self.settings)
        self.client = TestClient(self.app)
        self.client.__enter__()

    def tearDown(self) -> None:
        self.client.__exit__(None, None, None)
        self.tmpdir.cleanup()

    def test_cors_preflight_allows_configured_origin(self) -> None:
        r = self.client.options(
            "/admin/providers",
            headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "X-Admin-Secret",
            },
        )
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers.get("access-control-allow-origin"), "http://localhost:5173")

    def test_provider_detail_list_hardware_jobs_and_per_provider_report(self) -> None:
        r_create = self.client.post(
            "/admin/providers",
            headers={"X-Admin-Secret": "admin-sec"},
            json={"name": "gpu-box-1", "region": "ap-south"},
        )
        self.assertEqual(r_create.status_code, 201)
        pid = r_create.json()["provider_id"]
        code = r_create.json()["one_time_code"]

        r_link = self.client.post(
            "/api/v1/agents/link",
            json={
                "one_time_code": code,
                "agent_version": "0.1.0",
                "hardware": _hw("fp_gpu_box_1"),
                "limits": CapacityLimits(cpu_pct=60, gpu_pct=70, vram_mb=6144, ram_mb=8192).model_dump(),
            },
        )
        self.assertEqual(r_link.status_code, 200)

        # List includes hardware & limits
        r_list = self.client.get("/admin/providers", headers={"X-Admin-Secret": "admin-sec"})
        self.assertEqual(r_list.status_code, 200)
        provs = r_list.json()["providers"]
        self.assertEqual(len(provs), 1)
        self.assertEqual(provs[0]["hardware"]["cpu_model"], "Ryzen 7")
        self.assertEqual(provs[0]["limits"]["vram_mb"], 6144)

        # Detail endpoint requires admin auth and returns recent_jobs
        r_unauth = self.client.get(f"/admin/providers/{pid}")
        self.assertEqual(r_unauth.status_code, 401)

        r_detail = self.client.get(f"/admin/providers/{pid}", headers={"X-Admin-Secret": "admin-sec"})
        self.assertEqual(r_detail.status_code, 200)
        detail = r_detail.json()
        self.assertEqual(detail["provider_id"], pid)
        self.assertEqual(detail["hardware"]["gpu_name"], "RTX 4060")
        self.assertEqual(detail["recent_jobs"], [])

        # Missing provider returns 404
        r_missing = self.client.get("/admin/providers/prov_nope", headers={"X-Admin-Secret": "admin-sec"})
        self.assertEqual(r_missing.status_code, 404)

        # Jobs filter and report per_provider breakdown
        r_jobs = self.client.get(
            f"/admin/jobs?limit=10&provider_id={pid}",
            headers={"X-Admin-Secret": "admin-sec"},
        )
        self.assertEqual(r_jobs.status_code, 200)
        self.assertEqual(r_jobs.json()["jobs"], [])

        r_rep = self.client.get("/admin/metrics/phase1-report", headers={"X-Admin-Secret": "admin-sec"})
        self.assertEqual(r_rep.status_code, 200)
        rep = r_rep.json()
        self.assertEqual(len(rep["per_provider"]), 1)
        self.assertEqual(rep["per_provider"][0]["name"], "gpu-box-1")


if __name__ == "__main__":
    unittest.main()
