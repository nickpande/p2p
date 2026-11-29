from __future__ import annotations

import hashlib
import os
import platform
import shutil
import subprocess
import time
import uuid
from pathlib import Path

import httpx
import psutil

from shared.protocol import HardwareSpec


def _detect_cpu_model() -> str:
    if platform.system() == "Linux":
        cpuinfo = Path("/proc/cpuinfo")
        if cpuinfo.exists():
            for line in cpuinfo.read_text(encoding="utf-8", errors="ignore").splitlines():
                if line.lower().startswith("model name"):
                    _, val = line.split(":", 1)
                    return val.strip()
    return platform.processor() or platform.machine() or "unknown-cpu"


def _detect_gpu() -> tuple[str | None, int, int]:
    """Detect NVIDIA GPU name and total/free VRAM in MB if nvidia-smi is present."""
    if shutil.which("nvidia-smi"):
        try:
            proc = subprocess.run(
                [
                    "nvidia-smi",
                    "--query-gpu=name,memory.total,memory.free",
                    "--format=csv,noheader,nounits",
                ],
                capture_output=True,
                text=True,
                timeout=3,
                check=True,
            )
            first_line = proc.stdout.strip().splitlines()[0]
            name, total_str, free_str = [p.strip() for p in first_line.split(",")]
            return name, int(float(total_str)), int(float(free_str))
        except Exception:
            pass
    return None, 0, 0


def _compute_fingerprint(cpu_model: str, ram_total_mb: int, gpu_name: str | None) -> str:
    machine_id = ""
    for candidate in ("/etc/machine-id", "/var/lib/dbus/machine-id"):
        p = Path(candidate)
        if p.exists():
            machine_id = p.read_text(encoding="utf-8", errors="ignore").strip()
            break
    if not machine_id:
        machine_id = str(uuid.getnode())

    salt = os.environ.get("P2P_AGENT_FINGERPRINT_SALT", "")
    raw = f"{machine_id}|{platform.node()}|{cpu_model}|{ram_total_mb}|{gpu_name or 'none'}|{salt}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def measure_network(server_url: str | None = None) -> tuple[float, float, float]:
    """Return (download_mbps, upload_mbps, latency_ms) against the platform."""
    if not server_url:
        return 0.0, 0.0, 0.0

    base = server_url.rstrip("/")
    try:
        with httpx.Client(timeout=5.0) as client:
            t0 = time.perf_counter()
            r_dl = client.get(f"{base}/api/v1/agents/speedtest/download")
            dl_elapsed = max(0.001, time.perf_counter() - t0)
            r_dl.raise_for_status()
            latency_ms = round(dl_elapsed * 1000.0, 2)
            download_mbps = round((len(r_dl.content) * 8) / (dl_elapsed * 1_000_000.0), 2)

            payload = b"X" * 131072  # 128 KB upload probe
            t1 = time.perf_counter()
            r_ul = client.post(f"{base}/api/v1/agents/speedtest/upload", content=payload)
            ul_elapsed = max(0.001, time.perf_counter() - t1)
            r_ul.raise_for_status()
            upload_mbps = round((len(payload) * 8) / (ul_elapsed * 1_000_000.0), 2)
            return download_mbps, upload_mbps, latency_ms
    except Exception:
        return 0.0, 0.0, 0.0


def detect_hardware(server_url: str | None = None, benchmark_tps: float = 0.0) -> HardwareSpec:
    cpu_model = _detect_cpu_model()
    cpu_cores = psutil.cpu_count(logical=True) or 1
    vm = psutil.virtual_memory()
    ram_total_mb = max(1, int(vm.total // (1024 * 1024)))
    ram_free_mb = max(0, int(vm.available // (1024 * 1024)))
    disk = psutil.disk_usage("/")
    disk_free_gb = round(disk.free / (1024 ** 3), 2)
    gpu_name, vram_total_mb, vram_free_mb = _detect_gpu()
    download_mbps, upload_mbps, latency_ms = measure_network(server_url)
    fingerprint = _compute_fingerprint(cpu_model, ram_total_mb, gpu_name)

    return HardwareSpec(
        os_name=platform.system(),
        arch=platform.machine(),
        cpu_model=cpu_model,
        cpu_cores=cpu_cores,
        ram_total_mb=ram_total_mb,
        ram_free_mb=ram_free_mb,
        gpu_name=gpu_name,
        vram_total_mb=vram_total_mb,
        vram_free_mb=vram_free_mb,
        disk_free_gb=disk_free_gb,
        upload_mbps=upload_mbps,
        download_mbps=download_mbps,
        latency_ms=latency_ms,
        benchmark_tps=benchmark_tps,
        hardware_fingerprint=fingerprint,
    )
