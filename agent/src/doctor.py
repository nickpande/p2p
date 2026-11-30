from __future__ import annotations

from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys

import httpx
import psutil

from backend.catalog.models import PHASE1_MODELS


@dataclass
class CheckResult:
    name: str
    passed: bool
    details: str
    remedy: str | None = None


@dataclass
class DoctorReport:
    os_name: str
    arch: str
    all_passed: bool
    checks: list[CheckResult]
    recommended_models: list[str]


def run_doctor(server_url: str | None = None) -> DoctorReport:
    checks: list[CheckResult] = []
    sys_name = platform.system()
    arch = platform.machine()

    # 1. OS & Architecture Check
    if sys_name == "Linux" and arch in ("x86_64", "amd64"):
        checks.append(CheckResult("OS & Arch", True, f"Linux ({arch}) supported"))
    elif sys_name == "Windows" and arch in ("AMD64", "x86_64"):
        checks.append(CheckResult("OS & Arch", True, f"Windows ({arch}) supported"))
    elif sys_name == "Darwin":
        checks.append(
            CheckResult(
                "OS & Arch",
                True,
                f"macOS ({arch}) — Experimental, CPU-only",
                "NVIDIA GPU execution not supported on macOS.",
            )
        )
    else:
        checks.append(
            CheckResult(
                "OS & Arch",
                False,
                f"{sys_name} ({arch}) not formally supported",
                "Platform currently requires 64-bit Linux, Windows, or macOS.",
            )
        )

    # 2. Python Version Check
    py_ver = sys.version_info
    py_ok = py_ver >= (3, 11)
    checks.append(
        CheckResult(
            "Python Version",
            py_ok,
            f"Python {py_ver.major}.{py_ver.minor}.{py_ver.micro}",
            "Install Python 3.11 or higher." if not py_ok else None,
        )
    )

    # 3. Memory (RAM) Check
    vm = psutil.virtual_memory()
    total_ram_gb = vm.total / (1024**3)
    free_ram_gb = vm.available / (1024**3)
    ram_ok = total_ram_gb >= 3.8
    checks.append(
        CheckResult(
            "System Memory (RAM)",
            ram_ok,
            f"{total_ram_gb:.1f} GB total ({free_ram_gb:.1f} GB free)",
            "At least 4 GB RAM is required to host small models." if not ram_ok else None,
        )
    )

    # 4. Disk Space Check
    try:
        disk = psutil.disk_usage(os.getcwd())
        disk_free_gb = disk.free / (1024**3)
        disk_ok = disk_free_gb >= 5.0
        checks.append(
            CheckResult(
                "Free Disk Space",
                disk_ok,
                f"{disk_free_gb:.1f} GB free",
                "At least 5 GB free disk space is recommended for model weights." if not disk_ok else None,
            )
        )
    except Exception:
        checks.append(CheckResult("Free Disk Space", True, "Unable to inspect disk, skipped"))

    # 5. GPU & NVIDIA Driver Check
    gpu_detected = False
    gpu_details = "No NVIDIA GPU detected (CPU mode active)"
    if shutil.which("nvidia-smi"):
        try:
            res = subprocess.run(
                ["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
                capture_output=True,
                text=True,
                timeout=3,
                check=True,
            )
            line = res.stdout.strip().splitlines()[0]
            gpu_detected = True
            gpu_details = f"NVIDIA {line} MB"
        except Exception:
            gpu_details = "nvidia-smi error, falling back to CPU mode"

    checks.append(
        CheckResult(
            "GPU Acceleration",
            True,  # GPU is optional; CPU is supported for small models
            gpu_details,
            "Install NVIDIA driver and CUDA/container toolkit if you wish to offer GPU compute." if not gpu_detected else None,
        )
    )

    # 6. Container Runtime (Docker / Podman) Check
    docker_bin = shutil.which("docker") or shutil.which("podman")
    container_ok = docker_bin is not None
    checks.append(
        CheckResult(
            "Container Runtime (Isolation)",
            container_ok,
            f"Found {docker_bin}" if container_ok else "Docker/Podman not found",
            "Install Docker or Podman if you want hardware-isolated container execution." if not container_ok else None,
        )
    )

    # 7. Network Connectivity Check
    if server_url:
        try:
            with httpx.Client(timeout=4.0) as client:
                r = client.get(f"{server_url.rstrip('/')}/healthz")
                net_ok = r.status_code == 200
                checks.append(
                    CheckResult(
                        "Platform Connectivity",
                        net_ok,
                        f"Connected to {server_url} (HTTP {r.status_code})",
                        f"Check firewall or network connection to {server_url}" if not net_ok else None,
                    )
                )
        except Exception as exc:
            checks.append(
                CheckResult(
                    "Platform Connectivity",
                    False,
                    f"Could not reach {server_url}: {exc}",
                    f"Ensure outbound internet access to {server_url} is allowed.",
                )
            )

    all_passed = all(c.passed for c in checks if c.name in ("OS & Arch", "Python Version", "System Memory (RAM)"))

    # Recommend models based on detected total RAM
    recommended = []
    total_ram_mb = int(total_ram_gb * 1024)
    for model_id, spec in PHASE1_MODELS.items():
        if total_ram_mb >= spec.min_ram_mb:
            recommended.append(spec.display_name)

    return DoctorReport(
        os_name=sys_name,
        arch=arch,
        all_passed=all_passed,
        checks=checks,
        recommended_models=recommended,
    )
