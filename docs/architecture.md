# Phase 1 Architecture

## Overview

Phase 1 implements the minimum end-to-end architecture needed to prove unit economics, latency, and failover reliability across 3–10 controlled Provider machines and 1–2 vetted open-source models.

```
[API Client] ---> [FastAPI API Gateway (/v1/*, /admin/*)]
                         |
                         +---> [Catalog] (2 vetted models + hardware specs + SHA-256)
                         +---> [Metrics] (cost/1M tokens, TTFT, tok/s, failure rate)
                         +---> [Coordinator] (provider filter, FIFO job queue, retry on drop)
                                     |
                                     v
                               [Relay Hub] (/ws/agent outbound WebSocket)
                                     ^
                                     | (outbound TLS/WS, no open ports)
                       [Provider Agent (p2p-agent)]
                         |- hardware_detect (CPU, GPU, VRAM, RAM, disk, net)
                         |- benchmark (compute & tok/s cap verification)
                         |- scheduler (fixed CPU/GPU/VRAM/RAM/bandwidth caps + pause)
                         |- model_runner (Docker/subprocess sandbox + checksum check)
```

## Key Design Decisions in Phase 1

1. **Outbound-Only Tunnel**: Agents dial out to `/ws/agent` on the Relay, eliminating port-forwarding and handling CGNAT/dynamic IPs transparently.
2. **Separate Resource Caps**: Per BRD page 5, GPU, VRAM, CPU, RAM, and bandwidth limits are modeled and enforced independently rather than as a single scalar percentage.
3. **Queue + Retry on Drop**: When a Provider disconnects, stalls (no token within `stall_timeout_s`), or pauses mid-job, the Coordinator immediately cancels the stale attempt, marks the Provider unavailable/paused, and requeues the job to the next eligible Provider.
4. **Local Enforcement**: Even if the platform is momentarily unreachable, the Agent's `Scheduler` enforces local hard caps and instant pause state before accepting or continuing any inference work.
