# Peer-to-Peer AI Compute Platform — Phase 1

Phase 1 ("Prove it works") implementation of the Peer-to-Peer AI Compute Platform BRD.

## Phase 1 Scope

- **Manual Provider Onboarding (P1)**: Admin API issues provider accounts and single-use linking codes.
- **One-Step Agent Installers (P2)**: Linux (`agent/installers/install.sh`) and Windows (`agent/installers/install.ps1`).
- **One-Time Code Linking (P3)**: Provider links the Agent using a short-lived one-time code.
- **Hardware Auto-Detection & Benchmark (P4)**: Detects CPU, GPU, VRAM, RAM, disk, and network speed/latency, and runs a short benchmark.
- **Fixed Capacity Limits (P5)**: Enforces separate local caps for CPU, GPU, VRAM, RAM, and bandwidth.
- **Instant Pause / Stop (P7)**: Pause or resume sharing immediately from either the Agent CLI/local control or the platform Admin API.
- **Isolated Sandbox Execution (P11)**: Runs models inside an isolated Docker container (`--network=none`, `--read-only`, `--cap-drop=ALL`, no host file mounts) or OS subprocess sandbox with verified model checksums.
- **OpenAI-Compatible API + Failover Queue**: `/v1/models` and `/v1/chat/completions` (streaming & non-streaming) over an outbound WebSocket Relay, with automatic queuing and retry when a Provider drops or stalls.
- **Phase 1 Measurement Report**: Tracks tokens served, TTFT, tokens/sec, failure/retry rate, and cost vs. small-model API baseline (`GET /admin/metrics/phase1-report`).

> Explicitly deferred to Phase 2/3 per BRD: self-service web sign-up/KYC, time-of-day schedules, live monitoring/chat web UIs, automated UPI/bank payouts, reliability tiers, macOS installer, and auto-updater.

## Quickstart

### 1. Start the Platform Backend

```bash
export P2P_ADMIN_SECRET="dev-admin-secret"
export P2P_API_KEYS="user-key-1"
python3 -m backend.app
```

### 2. Onboard a Provider & Generate a One-Time Code

```bash
curl -X POST http://127.0.0.1:8000/admin/providers \
  -H "X-Admin-Secret: dev-admin-secret" \
  -H "Content-Type: application/json" \
  -d '{"name": "pilot-node-1", "region": "ap-south"}'
```

### 3. Link & Run the Agent

```bash
python3 -m agent.src.cli link --server http://127.0.0.1:8000 --code <ONE_TIME_CODE>
python3 -m agent.src.cli scan
python3 -m agent.src.cli limits --cpu-pct 50 --ram-mb 4096 --gpu-pct 50 --vram-mb 4096 --bandwidth-mbps 25
python3 -m agent.src.cli run --runner simulated
```

### 4. Send an OpenAI-Compatible Inference Request

```bash
curl -X POST http://127.0.0.1:8000/v1/chat/completions \
  -H "Authorization: Bearer user-key-1" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "llama-3.2-3b-instruct-q4",
    "messages": [{"role": "user", "content": "Summarize why edge compute reduces latency."}],
    "max_tokens": 128,
    "stream": false
  }'
```

### 5. Run Tests

```bash
python3 -m unittest discover -s tests -v
```
