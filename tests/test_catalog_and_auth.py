from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from backend.api.auth import hash_token
from backend.app import create_app
from backend.catalog.models import get_model, provider_fits_model
from backend.config import BackendSettings
from backend.db import LinkCodeRecord
from shared.protocol import CapacityLimits, HardwareSpec


def _sample_hw(fingerprint: str = "fp_node_alpha_001", ram_free_mb: int = 8192, vram_free_mb: int = 8192) -> HardwareSpec:
    return HardwareSpec(
        os_name="Linux",
        arch="x86_64",
        cpu_model="Test CPU",
        cpu_cores=8,
        ram_total_mb=16384,
        ram_free_mb=ram_free_mb,
        gpu_name="Test GPU" if vram_free_mb > 0 else None,
        vram_total_mb=vram_free_mb,
        vram_free_mb=vram_free_mb,
        disk_free_gb=100.0,
        upload_mbps=50.0,
        download_mbps=100.0,
        latency_ms=12.0,
        benchmark_tps=25.0,
        hardware_fingerprint=fingerprint,
    )


class TestCatalogAndAuth(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        db_path = Path(self.tmpdir.name) / "test.db"
        self.settings = BackendSettings(
            database_url=f"sqlite+aiosqlite:///{db_path}",
            admin_secret="test-admin",
            api_keys_csv="user-secret-1",
        )
        self.app = create_app(self.settings)
        self.client = TestClient(self.app)
        self.client.__enter__()

    def tearDown(self) -> None:
        self.client.__exit__(None, None, None)
        self.tmpdir.cleanup()

    def test_catalog_fits_hardware_and_separate_limits(self) -> None:
        small = get_model("llama-3.2-3b-instruct-q4")
        medium = get_model("qwen2.5-7b-instruct-q4")
        assert small is not None and medium is not None

        cpu_hw = _sample_hw(ram_free_mb=8192, vram_free_mb=0)
        limits = CapacityLimits(cpu_pct=50, gpu_pct=0, vram_mb=0, ram_mb=4096, bandwidth_mbps=20)
        self.assertTrue(provider_fits_model(small, cpu_hw, limits))
        self.assertFalse(provider_fits_model(medium, cpu_hw, limits))

        gpu_hw = _sample_hw(ram_free_mb=12000, vram_free_mb=8192)
        tight_vram = CapacityLimits(cpu_pct=80, gpu_pct=50, vram_mb=2048, ram_mb=8192, bandwidth_mbps=50)
        self.assertFalse(provider_fits_model(medium, gpu_hw, tight_vram))

        ok_vram = CapacityLimits(cpu_pct=80, gpu_pct=50, vram_mb=6144, ram_mb=8192, bandwidth_mbps=50)
        self.assertTrue(provider_fits_model(medium, gpu_hw, ok_vram))

    def test_onboarding_linking_single_use_and_duplicate_fingerprint(self) -> None:
        # Unauthorized admin call
        r_unauth = self.client.post("/admin/providers", json={"name": "node1"})
        self.assertEqual(r_unauth.status_code, 401)

        # Create provider 1
        r1 = self.client.post(
            "/admin/providers",
            headers={"X-Admin-Secret": "test-admin"},
            json={"name": "node-1", "region": "ap-south"},
        )
        self.assertEqual(r1.status_code, 201)
        code1 = r1.json()["one_time_code"]

        link_payload = {
            "one_time_code": code1,
            "agent_version": "0.1.0",
            "hardware": _sample_hw("fp_unique_machine_1").model_dump(),
            "limits": CapacityLimits().model_dump(),
        }
        r_link = self.client.post("/api/v1/agents/link", json=link_payload)
        self.assertEqual(r_link.status_code, 200)
        self.assertTrue(r_link.json()["agent_token"].startswith("p2p_agt_"))

        # Single-use code rejected on second use
        r_reuse = self.client.post("/api/v1/agents/link", json=link_payload)
        self.assertEqual(r_reuse.status_code, 409)

        # Create provider 2 and attempt linking with same hardware fingerprint
        r2 = self.client.post(
            "/admin/providers",
            headers={"X-Admin-Secret": "test-admin"},
            json={"name": "node-2", "region": "ap-south"},
        )
        code2 = r2.json()["one_time_code"]
        dup_payload = {
            "one_time_code": code2,
            "agent_version": "0.1.0",
            "hardware": _sample_hw("fp_unique_machine_1").model_dump(),
            "limits": CapacityLimits().model_dump(),
        }
        r_dup = self.client.post("/api/v1/agents/link", json=dup_payload)
        self.assertEqual(r_dup.status_code, 409)

    def test_openai_auth_and_context_limit_validation(self) -> None:
        r_no_auth = self.client.get("/v1/models")
        self.assertEqual(r_no_auth.status_code, 401)

        r_models = self.client.get("/v1/models", headers={"Authorization": "Bearer user-secret-1"})
        self.assertEqual(r_models.status_code, 200)
        ids = {m["id"] for m in r_models.json()["data"]}
        self.assertEqual(ids, {"llama-3.2-3b-instruct-q4", "qwen2.5-7b-instruct-q4"})

        # Oversized prompt rejected before reaching Provider
        huge_prompt = "word " * 10000
        r_big = self.client.post(
            "/v1/chat/completions",
            headers={"Authorization": "Bearer user-secret-1"},
            json={
                "model": "llama-3.2-3b-instruct-q4",
                "messages": [{"role": "user", "content": huge_prompt}],
                "max_tokens": 256,
            },
        )
        self.assertEqual(r_big.status_code, 400)
        self.assertIn("exceeds context limit", r_big.json()["detail"])


if __name__ == "__main__":
    unittest.main()
