from __future__ import annotations

import math
import time

from shared.protocol import HardwareSpec


def run_benchmark(hardware: HardwareSpec | None = None, duration_s: float = 0.2) -> float:
    """Run a short compute/memory benchmark and return estimated tokens/sec."""
    t0 = time.perf_counter()
    iterations = 0
    acc = 0.0
    # Deterministic floating-point inner loop simulating small-matrix dot products
    while (time.perf_counter() - t0) < duration_s:
        for i in range(1, 2000):
            acc += math.sqrt(i * 1.125) * 0.0001
        iterations += 1
    elapsed = max(0.001, time.perf_counter() - t0)
    # Prevent dead-code elimination
    if acc < 0:
        return 0.0

    ops_per_sec = iterations / elapsed
    base_cpu_tps = min(45.0, max(6.0, round(ops_per_sec * 0.25, 2)))

    if hardware and hardware.vram_total_mb >= 4096:
        # Scale upward when dedicated GPU VRAM is available
        vram_factor = min(3.5, 1.5 + (hardware.vram_total_mb / 8192.0))
        return round(base_cpu_tps * vram_factor, 2)

    return round(base_cpu_tps, 2)
