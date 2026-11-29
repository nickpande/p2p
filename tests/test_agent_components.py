from __future__ import annotations

import asyncio
import hashlib
import tempfile
import unittest
from pathlib import Path

from agent.src.benchmark import run_benchmark
from agent.src.cli import main as agent_cli_main
from agent.src.config import load_config
from agent.src.hardware_detect import detect_hardware
from agent.src.model_runner import (
    RunCompletion,
    SandboxedModelRunner,
    build_docker_sandbox_command,
    verify_model_checksum,
)
from agent.src.scheduler import LocalScheduler
from shared.protocol import CapacityLimits, ChatMessage, HardwareSpec, JobDispatch


class TestAgentComponents(unittest.IsolatedAsyncioTestCase):
    def test_hardware_detect_and_benchmark(self) -> None:
        hw = detect_hardware(server_url=None)
        tps = run_benchmark(hw, duration_s=0.05)
        self.assertGreaterEqual(hw.cpu_cores, 1)
        self.assertGreater(hw.ram_total_mb, 0)
        self.assertGreaterEqual(len(hw.hardware_fingerprint), 16)
        self.assertGreater(tps, 0.0)

    def test_local_scheduler_enforces_caps_and_pause(self) -> None:
        hw = HardwareSpec(
            os_name="Linux",
            arch="x86_64",
            cpu_model="CPU",
            cpu_cores=8,
            ram_total_mb=32768,
            ram_free_mb=16384,
            gpu_name="GPU",
            vram_total_mb=12288,
            vram_free_mb=10240,
            disk_free_gb=50.0,
            hardware_fingerprint="fp_local_sched_001",
        )
        limits = CapacityLimits(cpu_pct=50, gpu_pct=50, vram_mb=4096, ram_mb=4096, bandwidth_mbps=20)
        sched = LocalScheduler(
            limits=limits,
            hardware=hw,
            paused=False,
            usage_probe=lambda: (10.0, 5.0, 16384, 10240),
        )

        ok, _ = sched.can_accept_job("llama-3.2-3b-instruct-q4")
        self.assertTrue(ok)

        # Exceeds fixed VRAM cap (4096 < 5120)
        ok_big, reason_big = sched.can_accept_job("qwen2.5-7b-instruct-q4")
        self.assertFalse(ok_big)
        self.assertIn("capacity_limits", reason_big)

        sched.set_paused(True)
        ok_paused, reason_paused = sched.can_accept_job("llama-3.2-3b-instruct-q4")
        self.assertFalse(ok_paused)
        self.assertEqual(reason_paused, "agent_paused")

    def test_checksum_and_docker_sandbox_isolation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "model.gguf"
            content = b"vetted-model-bytes"
            p.write_bytes(content)
            good_sha = hashlib.sha256(content).hexdigest()
            self.assertTrue(verify_model_checksum(p, good_sha))
            self.assertFalse(verify_model_checksum(p, "0" * 64))

            cmd = build_docker_sandbox_command(
                runner_image="p2p-ai-runner:phase1",
                vetted_models_dir=Path(tmp),
                model_file_name="model.gguf",
                prompt_text="hello",
                max_tokens=64,
                limits=CapacityLimits(cpu_pct=50, gpu_pct=0, vram_mb=0, ram_mb=2048, bandwidth_mbps=20),
                hardware_cores=8,
            )
            self.assertIn("--network=none", cmd)
            self.assertIn("--read-only", cmd)
            self.assertIn("--cap-drop=ALL", cmd)
            self.assertIn("--security-opt=no-new-privileges", cmd)
            self.assertIn("--cpus=4.0", cmd)
            self.assertIn("--memory=2048m", cmd)
            self.assertIn(f"{Path(tmp).resolve()}:/models:ro", cmd)
            self.assertNotIn("--gpus", cmd)

    async def test_simulated_runner_streams_and_cancels(self) -> None:
        runner = SandboxedModelRunner(backend="simulated", token_delay_s=0.005)
        job = JobDispatch(
            job_id="job_sim_1",
            attempt=1,
            model="llama-3.2-3b-instruct-q4",
            messages=[ChatMessage(role="user", content="Hello P2P compute")],
            max_tokens=16,
            stream=True,
        )
        limits = CapacityLimits()
        cancel_ev = asyncio.Event()
        tokens = []
        completion = None
        async for item in runner.stream_generate(job, limits, 4, cancel_ev):
            if isinstance(item, RunCompletion):
                completion = item
            else:
                tokens.append(item)

        self.assertGreater(len(tokens), 0)
        self.assertIsNotNone(completion)
        assert completion is not None
        self.assertGreater(completion.tokens_per_sec, 0)

        # Cancellation mid-run
        cancel_ev2 = asyncio.Event()
        with self.assertRaises(asyncio.CancelledError):
            async for item in runner.stream_generate(job, limits, 4, cancel_ev2):
                cancel_ev2.set()

    def test_cli_limits_pause_resume_status(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            rc = agent_cli_main(["--home", tmp, "limits", "--cpu-pct", "40", "--ram-mb", "3584"])
            self.assertEqual(rc, 0)
            rc = agent_cli_main(["--home", tmp, "pause"])
            self.assertEqual(rc, 0)
            cfg = load_config(Path(tmp))
            self.assertTrue(cfg.paused)
            self.assertEqual(cfg.limits.cpu_pct, 40.0)
            self.assertEqual(cfg.limits.ram_mb, 3584)
            rc = agent_cli_main(["--home", tmp, "resume"])
            self.assertEqual(rc, 0)
            cfg2 = load_config(Path(tmp))
            self.assertFalse(cfg2.paused)


if __name__ == "__main__":
    unittest.main()
