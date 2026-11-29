from __future__ import annotations

from typing import Callable

import psutil

from backend.catalog.models import get_model, provider_fits_model
from shared.protocol import CapacityLimits, HardwareSpec


UsageProbe = Callable[[], tuple[float, float, int, int]]


class LocalScheduler:
    """Enforces the Provider's fixed Phase 1 capacity caps and instant pause locally."""

    def __init__(
        self,
        limits: CapacityLimits,
        hardware: HardwareSpec,
        paused: bool = False,
        usage_probe: UsageProbe | None = None,
    ) -> None:
        self.limits = limits
        self.hardware = hardware
        self.paused = paused
        self.active_job_id: str | None = None
        self._usage_probe = usage_probe

    def update_limits(self, limits: CapacityLimits) -> None:
        self.limits = limits

    def set_paused(self, paused: bool) -> None:
        self.paused = paused

    def live_usage(self) -> tuple[float, float, int, int]:
        """Return (cpu_used_pct, gpu_used_pct, ram_free_mb, vram_free_mb)."""
        if self._usage_probe is not None:
            return self._usage_probe()
        cpu_pct = float(psutil.cpu_percent(interval=None))
        vm = psutil.virtual_memory()
        ram_free_mb = max(0, int(vm.available // (1024 * 1024)))
        gpu_pct = 0.0
        vram_free_mb = self.hardware.vram_free_mb
        return cpu_pct, gpu_pct, ram_free_mb, vram_free_mb

    def can_accept_job(self, model_id: str) -> tuple[bool, str]:
        if self.paused:
            return False, "agent_paused"
        if self.active_job_id is not None:
            return False, "agent_busy"

        model_spec = get_model(model_id)
        if model_spec is None:
            return False, f"unknown_model:{model_id}"

        _, _, ram_free_mb, vram_free_mb = self.live_usage()
        if not provider_fits_model(
            model_spec,
            self.hardware,
            self.limits,
            ram_free_mb=ram_free_mb,
            vram_free_mb=vram_free_mb,
        ):
            return False, "exceeds_capacity_limits_or_free_memory"

        return True, "ok"
