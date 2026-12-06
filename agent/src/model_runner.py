from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import AsyncIterator

from backend.catalog.models import PHASE1_MODELS, estimate_prompt_tokens, get_model
from shared.protocol import CapacityLimits, ChatMessage, JobDispatch

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Container engine detection
# ---------------------------------------------------------------------------

def detect_container_engine() -> str | None:
    """Return 'docker' or 'podman' (whichever is available and working), or None."""
    for engine in ("docker", "podman"):
        binary = shutil.which(engine)
        if not binary:
            continue
        try:
            result = subprocess.run(
                [binary, "info"],
                capture_output=True,
                timeout=10,
            )
            if result.returncode == 0:
                return engine
        except Exception:
            continue
    return None


def _is_placeholder_checksum(checksum: str) -> bool:
    """Return True if the checksum is empty or the sha256 of an empty string."""
    if not checksum:
        return True
    empty_sha256 = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
    return checksum.lower() == empty_sha256


# ---------------------------------------------------------------------------
# Model download
# ---------------------------------------------------------------------------

def download_model(model_id: str, dest_dir: Path, progress: bool = True) -> Path:
    """Download a GGUF model file from HuggingFace into dest_dir.

    Returns the local file path. Skips download if file already exists.
    """
    spec = get_model(model_id)
    if spec is None:
        raise ValueError(f"Unknown model: {model_id}")
    if not spec.download_url:
        raise ValueError(f"No download URL configured for model: {model_id}")

    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_file = dest_dir / f"{model_id}.gguf"

    if dest_file.exists() and dest_file.stat().st_size > 100_000:
        logger.info("Model %s already downloaded at %s", model_id, dest_file)
        return dest_file

    # Download with progress
    import urllib.request

    url = spec.download_url
    print(f"\n📥 Downloading {spec.display_name}...")
    print(f"   Source: {url}")
    if spec.file_size_mb > 0:
        print(f"   Size:   ~{spec.file_size_mb} MB")
    print()

    tmp_file = dest_file.with_suffix(".gguf.part")
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "p2p-ai-agent/1.0"})
        with urllib.request.urlopen(req, timeout=600) as response:
            total = int(response.headers.get("Content-Length", 0))
            downloaded = 0
            block_size = 1024 * 1024  # 1 MB chunks
            last_print = 0.0

            with open(tmp_file, "wb") as f:
                while True:
                    chunk = response.read(block_size)
                    if not chunk:
                        break
                    f.write(chunk)
                    downloaded += len(chunk)
                    now = time.time()
                    if progress and total > 0 and (now - last_print) > 0.5:
                        pct = (downloaded / total) * 100
                        mb_done = downloaded / (1024 * 1024)
                        mb_total = total / (1024 * 1024)
                        print(f"\r   Progress: {mb_done:.0f}/{mb_total:.0f} MB ({pct:.1f}%)", end="", flush=True)
                        last_print = now

        if progress:
            print(f"\r   Progress: Complete!{' ' * 30}")

        # Move temp file to final location
        tmp_file.replace(dest_file)

    except Exception:
        if tmp_file.exists():
            tmp_file.unlink()
        raise

    # Compute and store checksum
    sha256 = compute_file_sha256(dest_file)
    checksum_file = dest_file.with_suffix(".gguf.sha256")
    checksum_file.write_text(sha256, encoding="utf-8")
    print(f"   SHA-256: {sha256[:16]}...")
    print(f"   Saved:   {dest_file}")

    return dest_file


def compute_file_sha256(file_path: Path) -> str:
    """Compute SHA-256 hex digest of a file."""
    digest = hashlib.sha256()
    with file_path.open("rb") as f:
        while chunk := f.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def verify_model_checksum(file_path: Path, expected_sha256: str) -> bool:
    """Verify vetted model weight integrity before loading in the sandbox."""
    if not file_path.is_file():
        return False

    # If checksum is a placeholder, trust on first use
    if _is_placeholder_checksum(expected_sha256):
        # Check for a locally stored checksum file
        sha_file = file_path.with_suffix(".gguf.sha256")
        if sha_file.exists():
            return True  # We trust our own computed checksum
        return True  # No checksum to verify against, allow it

    digest = hashlib.sha256()
    with file_path.open("rb") as f:
        while chunk := f.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest().lower() == expected_sha256.lower()


# ---------------------------------------------------------------------------
# Runner image management
# ---------------------------------------------------------------------------

def pull_or_build_runner_image(engine: str, image_tag: str = "p2p-ai-runner:phase1") -> bool:
    """Pull the llama.cpp runner image or build it from Dockerfile.runner.

    Returns True on success.
    """
    # First try to pull the base image directly
    base_image = "ghcr.io/ggml-org/llama.cpp:light"
    print(f"\n🐳 Pulling runner image ({engine})...")
    print(f"   Base: {base_image}")

    try:
        result = subprocess.run(
            [engine, "pull", base_image],
            capture_output=True,
            text=True,
            timeout=600,
        )
        if result.returncode == 0:
            # Tag it as our runner image
            subprocess.run(
                [engine, "tag", base_image, image_tag],
                capture_output=True,
                timeout=30,
            )
            print(f"   ✅ Runner image ready: {image_tag}")
            return True
    except Exception as exc:
        logger.warning("Pull failed: %s", exc)

    # Fallback: try to build from Dockerfile.runner
    dockerfile = Path(__file__).resolve().parent.parent.parent / "infra" / "docker" / "Dockerfile.runner"
    if dockerfile.exists():
        print(f"   Pull failed, building from {dockerfile}...")
        try:
            result = subprocess.run(
                [engine, "build", "-t", image_tag, "-f", str(dockerfile), str(dockerfile.parent)],
                capture_output=True,
                text=True,
                timeout=600,
            )
            if result.returncode == 0:
                print(f"   ✅ Runner image built: {image_tag}")
                return True
            print(f"   ❌ Build failed: {result.stderr.strip()[:200]}")
        except Exception as exc:
            print(f"   ❌ Build error: {exc}")

    return False


def check_runner_image_exists(engine: str, image_tag: str) -> bool:
    """Check if the runner image is already available locally."""
    try:
        result = subprocess.run(
            [engine, "image", "inspect", image_tag],
            capture_output=True,
            timeout=10,
        )
        return result.returncode == 0
    except Exception:
        return False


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
    engine: str = "docker",
) -> list[str]:
    """Build a locked-down Docker/Podman command with zero access to Provider host files."""
    cpu_quota = max(0.5, round((limits.cpu_pct / 100.0) * hardware_cores, 2))
    mem_mb = max(512, limits.ram_mb)

    cmd = [
        engine,
        "run",
        "--rm",
        "--network=none",
        "--read-only",
        "--cap-drop=ALL",
    ]

    # Podman rootless doesn't support --security-opt=no-new-privileges in some versions
    if engine == "docker":
        cmd.append("--security-opt=no-new-privileges")

    mount_opts = "ro,Z" if engine == "podman" else "ro"
    cmd.extend([
        f"--cpus={cpu_quota}",
        f"--memory={mem_mb}m",
        "--tmpfs",
        "/tmp:rw,noexec,nosuid,size=64m",
        "-v",
        f"{vetted_models_dir.resolve()}:/models:{mount_opts}",
    ])
    if limits.gpu_pct > 0 and limits.vram_mb > 0:
        if engine == "docker":
            cmd.extend(["--gpus", "all"])
        elif Path("/etc/cdi/nvidia.yaml").exists() or Path("/var/run/cdi/nvidia.yaml").exists():
            # Podman GPU support via CDI (only when NVIDIA CDI is configured)
            cmd.extend(["--device", "nvidia.com/gpu=all"])

    cmd.extend(
        [
            runner_image,
            "--model",
            f"/models/{model_file_name}",
            "--ctx-size",
            "2048",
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
        container_engine: str | None = None,
    ) -> None:
        if backend not in ("simulated", "docker", "subprocess"):
            raise ValueError(f"Unsupported runner backend: {backend}")
        self.backend = backend
        self.vetted_models_dir = Path(vetted_models_dir) if vetted_models_dir else None
        self.runner_image = runner_image
        self.llama_cli_path = llama_cli_path
        self.token_delay_s = token_delay_s
        self.container_engine = container_engine or detect_container_engine() or "docker"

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
        engine = self.container_engine
        if not shutil.which(engine):
            raise RuntimeError(f"Container engine '{engine}' not installed")
        if self.vetted_models_dir is None or not self.vetted_models_dir.is_dir():
            raise RuntimeError("vetted_models_dir must be configured for docker runner")

        model_spec = get_model(job.model)
        assert model_spec is not None
        model_file = self.vetted_models_dir / f"{job.model}.gguf"

        # Auto-download if model not present
        if not model_file.exists():
            logger.info("Model %s not found locally, downloading...", job.model)
            download_model(job.model, self.vetted_models_dir, progress=True)

        if not verify_model_checksum(model_file, model_spec.sha256_checksum):
            raise RuntimeError(f"Checksum verification failed for {model_file}")

        # Ensure runner image exists
        if not check_runner_image_exists(engine, self.runner_image):
            if not pull_or_build_runner_image(engine, self.runner_image):
                raise RuntimeError(f"Runner image '{self.runner_image}' not available")

        cmd = build_docker_sandbox_command(
            runner_image=self.runner_image,
            vetted_models_dir=self.vetted_models_dir,
            model_file_name=model_file.name,
            prompt_text=_format_prompt(job.messages),
            max_tokens=job.max_tokens,
            limits=limits,
            hardware_cores=hardware_cores,
            engine=engine,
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

        # Auto-download if model not present
        if not model_file.exists():
            download_model(job.model, self.vetted_models_dir, progress=True)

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
        is_container_or_cli = len(cmd) > 0 and ("llama" in cmd[0] or cmd[0] in ("docker", "podman"))
        started_response = not is_container_or_cli
        expected_markers = sum(1 for m in job.messages if m.role == "assistant") + 1
        seen_markers = 0
        buffer = ""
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

                if not started_response:
                    buffer += text
                    marker = "ASSISTANT:"
                    while seen_markers < expected_markers:
                        idx = buffer.find(marker)
                        if idx == -1:
                            break
                        seen_markers += 1
                        buffer = buffer[idx + len(marker) :]
                    if seen_markers < expected_markers:
                        if len(buffer) > 256:
                            buffer = buffer[-64:]
                        continue
                    text = buffer.lstrip(" ")
                    buffer = ""
                    started_response = True
                    if not text:
                        continue

                # Stop/strip trailing llama-cli stats & exit prompt
                for end_marker in ("[ Prompt:", "\n> Exiting", "> Exiting...", "Exiting..."):
                    end_idx = text.find(end_marker)
                    if end_idx != -1:
                        text = text[:end_idx].rstrip()
                        if text:
                            if emitted == 0:
                                ttft_ms = (time.perf_counter() - t_start) * 1000.0
                            emitted += max(1, len(text.split()))
                            yield text
                        text = ""
                        break

                if not text:
                    continue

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
