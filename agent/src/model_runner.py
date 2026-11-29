from __future__ import annotations

import asyncio
import hashlib
import os
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import AsyncIterator

from backend.catalog.models import estimate_prompt_tokens, get_model
from shared.protocol import CapacityLimits, ChatMessage, JobDispatch


def verify_model_checksum(file_path: Path, expected_sha256: str) -> bool:
    """Verify vetted model weight integrity before loading in the sandbox."""
    if not file_path.is_file():
        return False
    digest = hashlib.sha256()
    with file_path.open("rb") as f:
        while chunk := f.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest().lower() == expected_sha256.lower()


@dataclass
class RunCompletion:
    prompt_tokens: int
    completion_tokens: int
    ttft_ms: float
    total_ms: float
    tokens_per_sec: float


def build_docker_sandbox_command(
    runner_image: str,
    vetted_models_dir: Path,
    model_file_name: str,
    prompt_text: str,
    max_tokens: int,
    limits: CapacityLimits,
    hardware_cores: int,
) -> list[str]:
    """Build a locked-down Docker command with zero access to Provider host files."""
    cpu_quota = max(0.5, round((limits.cpu_pct / 100.0) * hardware_cores, 2))
    mem_mb = max(512, limits.ram_mb)

    cmd = [
        "docker",
        "run",
        "--rm",
        "--network=none",
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        f"--cpus={cpu_quota}",
        f"--memory={mem_mb}m",
        "--tmpfs",
        "/tmp:rw,noexec,nosuid,size=64m",
        "-v",
        f"{vetted_models_dir.resolve()}:/models:ro",
    ]
    if limits.gpu_pct > 0 and limits.vram_mb > 0:
        cmd.extend(["--gpus", "all"])

    cmd.extend(
        [
            runner_image,
            "--model",
            f"/models/{model_file_name}",
            "--n-predict",
            str(max_tokens),
            "--prompt",
            prompt_text,
        ]
    )
    return cmd


def _format_prompt(messages: list[ChatMessage]) -> str:
    parts = [f"{m.role.upper()}: {m.content}" for m in messages]
    parts.append("ASSISTANT:")
    return "\n".join(parts)


class SandboxedModelRunner:
    """Runs vetted models in an isolated sandbox (Docker, OS subprocess, or simulated)."""

    def __init__(
        self,
        backend: str = "simulated",
        vetted_models_dir: str = "",
        runner_image: str = "p2p-ai-runner:phase1",
        llama_cli_path: str = "llama-cli",
        token_delay_s: float = 0.01,
    ) -> None:
        if backend not in ("simulated", "docker", "subprocess"):
            raise ValueError(f"Unsupported runner backend: {backend}")
        self.backend = backend
        self.vetted_models_dir = Path(vetted_models_dir) if vetted_models_dir else None
        self.runner_image = runner_image
        self.llama_cli_path = llama_cli_path
        self.token_delay_s = token_delay_s

    async def stream_generate(
        self,
        job: JobDispatch,
        limits: CapacityLimits,
        hardware_cores: int,
        cancel_event: asyncio.Event,
    ) -> AsyncIterator[str | RunCompletion]:
        model_spec = get_model(job.model)
        if model_spec is None:
            raise ValueError(f"Unvetted model '{job.model}' rejected")

        if self.backend == "simulated":
            async for item in self._run_simulated(job, limits, cancel_event):
                yield item
            return

        if self.backend == "docker":
            async for item in self._run_docker(job, limits, hardware_cores, cancel_event):
                yield item
            return

        async for item in self._run_subprocess(job, limits, cancel_event):
            yield item

    async def _run_simulated(
        self,
        job: JobDispatch,
        limits: CapacityLimits,
        cancel_event: asyncio.Event,
    ) -> AsyncIterator[str | RunCompletion]:
        t_start = time.perf_counter()
        prompt_tokens = estimate_prompt_tokens(job.messages)
        user_prompt = next((m.content for m in reversed(job.messages) if m.role == "user"), "")
        is_continuation = any(
            m.role == "user" and "Continue directly from the end" in m.content for m in job.messages
        )

        if is_continuation:
            base_tokens = [
                "and ",
                "keeps ",
                "costs ",
                "predictably ",
                "low ",
                "without ",
                "dropping ",
                "user ",
                "progress.",
            ]
        else:
            snippet = " ".join(user_prompt.strip().split()[:6]) or "your request"
            base_tokens = [
                f"[{job.model}] ",
                "Processed ",
                f"\"{snippet}\" ",
                "inside ",
                "an ",
                "isolated ",
                "sandbox ",
                "with ",
                "local ",
                "resource ",
                "caps ",
                "enforced.",
            ]

        words = base_tokens[: max(1, min(len(base_tokens), job.max_tokens))]
        # Scale pacing lightly with bandwidth/cpu cap while remaining fast for tests
        pace_s = max(0.0, self.token_delay_s * (100.0 / max(10.0, limits.cpu_pct)))

        ttft_ms = 0.0
        emitted = 0
        for idx, tok in enumerate(words):
            if cancel_event.is_set():
                raise asyncio.CancelledError("job_cancelled")
            if pace_s > 0:
                await asyncio.sleep(pace_s)
            if cancel_event.is_set():
                raise asyncio.CancelledError("job_cancelled")
            if idx == 0:
                ttft_ms = (time.perf_counter() - t_start) * 1000.0
            emitted += 1
            yield tok

        total_ms = max(1.0, (time.perf_counter() - t_start) * 1000.0)
        tps = round((emitted / (total_ms / 1000.0)), 2)
        yield RunCompletion(
            prompt_tokens=prompt_tokens,
            completion_tokens=emitted,
            ttft_ms=round(ttft_ms, 2),
            total_ms=round(total_ms, 2),
            tokens_per_sec=tps,
        )

    async def _run_docker(
        self,
        job: JobDispatch,
        limits: CapacityLimits,
        hardware_cores: int,
        cancel_event: asyncio.Event,
    ) -> AsyncIterator[str | RunCompletion]:
        if not shutil.which("docker"):
            raise RuntimeError("Docker CLI not installed")
        if self.vetted_models_dir is None or not self.vetted_models_dir.is_dir():
            raise RuntimeError("vetted_models_dir must be configured for docker runner")

        model_spec = get_model(job.model)
        assert model_spec is not None
        model_file = self.vetted_models_dir / f"{job.model}.gguf"
        if not verify_model_checksum(model_file, model_spec.sha256_checksum):
            raise RuntimeError(f"Checksum verification failed for {model_file}")

        cmd = build_docker_sandbox_command(
            runner_image=self.runner_image,
            vetted_models_dir=self.vetted_models_dir,
            model_file_name=model_file.name,
            prompt_text=_format_prompt(job.messages),
            max_tokens=job.max_tokens,
            limits=limits,
            hardware_cores=hardware_cores,
        )
        async for item in self._stream_process(cmd, job, cancel_event, cwd=None, env={}):
            yield item

    async def _run_subprocess(
        self,
        job: JobDispatch,
        limits: CapacityLimits,
        cancel_event: asyncio.Event,
    ) -> AsyncIterator[str | RunCompletion]:
        if self.vetted_models_dir is None or not self.vetted_models_dir.is_dir():
            raise RuntimeError("vetted_models_dir must be configured for subprocess runner")
        model_spec = get_model(job.model)
        assert model_spec is not None
        model_file = self.vetted_models_dir / f"{job.model}.gguf"
        if not verify_model_checksum(model_file, model_spec.sha256_checksum):
            raise RuntimeError(f"Checksum verification failed for {model_file}")

        cmd = [
            self.llama_cli_path,
            "-m",
            str(model_file),
            "-n",
            str(job.max_tokens),
            "-p",
            _format_prompt(job.messages),
        ]
        with tempfile.TemporaryDirectory(prefix="p2p_sandbox_") as sandbox_dir:
            minimal_env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": sandbox_dir}
            async for item in self._stream_process(cmd, job, cancel_event, cwd=sandbox_dir, env=minimal_env):
                yield item

    async def _stream_process(
        self,
        cmd: list[str],
        job: JobDispatch,
        cancel_event: asyncio.Event,
        cwd: str | None,
        env: dict[str, str],
    ) -> AsyncIterator[str | RunCompletion]:
        t_start = time.perf_counter()
        prompt_tokens = estimate_prompt_tokens(job.messages)

        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=cwd,
            env=env if env else None,
        )
        assert proc.stdout is not None

        ttft_ms = 0.0
        emitted = 0
        try:
            while True:
                if cancel_event.is_set():
                    proc.terminate()
                    await proc.wait()
                    raise asyncio.CancelledError("job_cancelled")
                chunk = await proc.stdout.read(64)
                if not chunk:
                    break
                text = chunk.decode("utf-8", errors="replace")
                if emitted == 0:
                    ttft_ms = (time.perf_counter() - t_start) * 1000.0
                emitted += max(1, len(text.split()))
                yield text

            rc = await proc.wait()
            if rc != 0:
                err_out = ""
                if proc.stderr is not None:
                    err_out = (await proc.stderr.read()).decode("utf-8", errors="replace")
                raise RuntimeError(f"Sandbox runner exited with code {rc}: {err_out.strip()}")
        finally:
            if proc.returncode is None:
                try:
                    proc.kill()
                except ProcessLookupError:
                    pass

        total_ms = max(1.0, (time.perf_counter() - t_start) * 1000.0)
        yield RunCompletion(
            prompt_tokens=prompt_tokens,
            completion_tokens=emitted,
            ttft_ms=round(ttft_ms, 2),
            total_ms=round(total_ms, 2),
            tokens_per_sec=round(emitted / (total_ms / 1000.0), 2),
        )
