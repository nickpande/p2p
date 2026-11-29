from __future__ import annotations

import asyncio
import json
import os
import socket
import tempfile
import threading
import time
import unittest
from pathlib import Path

import httpx
import uvicorn

from agent.src.cli import main as agent_cli_main
from agent.src.tunnel import AgentTunnel
from backend.app import create_app
from backend.config import BackendSettings


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class TestEndToEndPhase1(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.port = _free_port()
        self.base_url = f"http://127.0.0.1:{self.port}"
        db_path = Path(self.tmpdir.name) / "e2e.db"

        self.settings = BackendSettings(
            host="127.0.0.1",
            port=self.port,
            database_url=f"sqlite+aiosqlite:///{db_path}",
            admin_secret="e2e-admin",
            api_keys_csv="e2e-user-key",
            heartbeat_interval_s=1,
            heartbeat_timeout_s=5.0,
            stall_timeout_s=3.0,
            queue_wait_timeout_s=8.0,
            max_job_attempts=3,
            commercial_baseline_per_1m_usd=0.15,
            estimated_provider_cost_per_1m_usd=0.04,
            platform_price_per_1m_usd=0.06,
        )
        self.app = create_app(self.settings)
        config = uvicorn.Config(self.app, host="127.0.0.1", port=self.port, log_level="error")
        self.server = uvicorn.Server(config)
        self.server_thread = threading.Thread(target=self.server.run, daemon=True)
        self.server_thread.start()

        # Wait until backend /healthz is up
        async with httpx.AsyncClient(timeout=2.0) as client:
            for _ in range(50):
                try:
                    r = await client.get(f"{self.base_url}/healthz")
                    if r.status_code == 200:
                        break
                except Exception:
                    pass
                await asyncio.sleep(0.05)

        self.agent1_home = Path(self.tmpdir.name) / "agent1"
        self.agent2_home = Path(self.tmpdir.name) / "agent2"

    async def asyncTearDown(self) -> None:
        self.server.should_exit = True
        self.server_thread.join(timeout=5.0)
        self.tmpdir.cleanup()

    async def _onboard_and_link_agent(self, name: str, home: Path, salt: str) -> str:
        async with httpx.AsyncClient(timeout=5.0) as client:
            r = await client.post(
                f"{self.base_url}/admin/providers",
                headers={"X-Admin-Secret": "e2e-admin"},
                json={"name": name, "region": "ap-south"},
            )
            self.assertEqual(r.status_code, 201)
            data = r.json()

        prev_salt = os.environ.get("P2P_AGENT_FINGERPRINT_SALT")
        os.environ["P2P_AGENT_FINGERPRINT_SALT"] = salt
        try:
            rc = agent_cli_main(
                ["--home", str(home), "link", "--server", self.base_url, "--code", data["one_time_code"]]
            )
            self.assertEqual(rc, 0)
            rc = agent_cli_main(
                ["--home", str(home), "limits", "--cpu-pct", "80", "--ram-mb", "8192", "--gpu-pct", "0", "--vram-mb", "0"]
            )
            self.assertEqual(rc, 0)
        finally:
            if prev_salt is None:
                os.environ.pop("P2P_AGENT_FINGERPRINT_SALT", None)
            else:
                os.environ["P2P_AGENT_FINGERPRINT_SALT"] = prev_salt

        return data["provider_id"]

    async def _wait_for_online_count(self, expected: int) -> None:
        async with httpx.AsyncClient(timeout=5.0) as client:
            for _ in range(50):
                r = await client.get(
                    f"{self.base_url}/admin/providers",
                    headers={"X-Admin-Secret": "e2e-admin"},
                )
                provs = r.json()["providers"]
                online = sum(1 for p in provs if p["online"])
                if online >= expected:
                    return
                await asyncio.sleep(0.05)
        self.fail(f"Timed out waiting for {expected} online providers")

    async def test_e2e_inference_streaming_failover_pause_and_metrics(self) -> None:
        p1_id = await self._onboard_and_link_agent("pilot-1", self.agent1_home, "node-salt-1")
        p2_id = await self._onboard_and_link_agent("pilot-2", self.agent2_home, "node-salt-2")

        tunnel1 = AgentTunnel(agent_home=self.agent1_home, runner_backend="simulated", token_delay_s=0.01)
        tunnel2 = AgentTunnel(agent_home=self.agent2_home, runner_backend="simulated", token_delay_s=0.01)
        # Ensure deterministic ranking preference: pilot-1 has higher benchmark_tps
        assert tunnel1.cfg.hardware is not None and tunnel2.cfg.hardware is not None
        tunnel1.cfg.hardware.benchmark_tps = 40.0
        tunnel2.cfg.hardware.benchmark_tps = 20.0

        t1 = asyncio.create_task(tunnel1.run_forever())
        t2 = asyncio.create_task(tunnel2.run_forever())

        try:
            await self._wait_for_online_count(2)

            async with httpx.AsyncClient(timeout=15.0) as client:
                # 1. Non-streaming OpenAI-compatible request
                r_chat = await client.post(
                    f"{self.base_url}/v1/chat/completions",
                    headers={"Authorization": "Bearer e2e-user-key"},
                    json={
                        "model": "llama-3.2-3b-instruct-q4",
                        "messages": [{"role": "user", "content": "Explain peer to peer AI compute"}],
                        "max_tokens": 32,
                        "stream": False,
                    },
                )
                self.assertEqual(r_chat.status_code, 200, r_chat.text)
                body = r_chat.json()
                self.assertEqual(body["object"], "chat.completion")
                self.assertIn("sandbox", body["choices"][0]["message"]["content"])
                self.assertEqual(body["p2p_meta"]["retries"], 0)

                # 2. Streaming SSE request
                chunks: list[str] = []
                async with client.stream(
                    "POST",
                    f"{self.base_url}/v1/chat/completions",
                    headers={"Authorization": "Bearer e2e-user-key"},
                    json={
                        "model": "llama-3.2-3b-instruct-q4",
                        "messages": [{"role": "user", "content": "Stream hello world"}],
                        "max_tokens": 20,
                        "stream": True,
                    },
                ) as resp:
                    self.assertEqual(resp.status_code, 200)
                    async for line in resp.aiter_lines():
                        if line.startswith("data: ") and line != "data: [DONE]":
                            payload = json.loads(line[6:])
                            delta = payload["choices"][0]["delta"]
                            if "content" in delta:
                                chunks.append(delta["content"])
                self.assertGreater(len(chunks), 2)

                # 3. Mid-stream failover: pause/drop pilot-1 while streaming so pilot-2 takes over
                tunnel1_slow = tunnel1
                tunnel1_slow.runner.token_delay_s = 0.08
                failover_chunks: list[str] = []

                async def _drop_p1_after_first_token() -> None:
                    await asyncio.sleep(0.15)
                    tunnel1.stop()

                drop_task = asyncio.create_task(_drop_p1_after_first_token())
                async with client.stream(
                    "POST",
                    f"{self.base_url}/v1/chat/completions",
                    headers={"Authorization": "Bearer e2e-user-key"},
                    json={
                        "model": "llama-3.2-3b-instruct-q4",
                        "messages": [{"role": "user", "content": "Test failover continuation"}],
                        "max_tokens": 24,
                        "stream": True,
                    },
                ) as resp2:
                    self.assertEqual(resp2.status_code, 200)
                    async for line in resp2.aiter_lines():
                        if line.startswith("data: ") and line != "data: [DONE]":
                            payload = json.loads(line[6:])
                            delta = payload["choices"][0]["delta"]
                            if "content" in delta:
                                failover_chunks.append(delta["content"])
                await drop_task
                joined = "".join(failover_chunks)
                self.assertIn("without dropping user progress", joined)

                # 4. Instant pause from platform on pilot-2 -> resume allows queued job to finish
                r_pause = await client.post(
                    f"{self.base_url}/admin/providers/{p2_id}/pause",
                    headers={"X-Admin-Secret": "e2e-admin"},
                )
                self.assertEqual(r_pause.status_code, 200)
                self.assertTrue(r_pause.json()["paused"])

                async def _resume_soon() -> None:
                    await asyncio.sleep(0.35)
                    await client.post(
                        f"{self.base_url}/admin/providers/{p2_id}/resume",
                        headers={"X-Admin-Secret": "e2e-admin"},
                    )

                res_task = asyncio.create_task(_resume_soon())
                r_queued = await client.post(
                    f"{self.base_url}/v1/chat/completions",
                    headers={"Authorization": "Bearer e2e-user-key"},
                    json={
                        "model": "llama-3.2-3b-instruct-q4",
                        "messages": [{"role": "user", "content": "Queued during pause"}],
                        "max_tokens": 16,
                        "stream": False,
                    },
                )
                await res_task
                self.assertEqual(r_queued.status_code, 200, r_queued.text)

                # 5. Phase 1 measurement report & exit gate
                r_rep = await client.get(
                    f"{self.base_url}/admin/metrics/phase1-report",
                    headers={"X-Admin-Secret": "e2e-admin"},
                )
                self.assertEqual(r_rep.status_code, 200)
                rep = r_rep.json()
                self.assertEqual(rep["jobs"]["completed"], 4)
                self.assertEqual(rep["jobs"]["failed"], 0)
                self.assertGreaterEqual(rep["jobs"]["retried"], 1)
                self.assertTrue(rep["exit_gate"]["beats_baseline_by_30_pct"])
        finally:
            tunnel1.stop()
            tunnel2.stop()
            t1.cancel()
            t2.cancel()
            await asyncio.gather(t1, t2, return_exceptions=True)


if __name__ == "__main__":
    unittest.main()
