# Phase 1 API Specification

## User Endpoints (OpenAI-Compatible)

Authentication: `Authorization: Bearer <API_KEY>`

- `GET /v1/models`: Lists the curated Phase 1 open-source models (`llama-3.2-3b-instruct-q4`, `qwen2.5-7b-instruct-q4`) with context limits and hardware tiers.
- `POST /v1/chat/completions`: Accepts OpenAI-format `{model, messages, max_tokens, temperature, stream}`.
  - Rejects requests exceeding the model's `max_context_tokens` with HTTP `400` before touching a Provider.
  - Supports `stream=false` (JSON `chat.completion`) and `stream=true` (SSE `chat.completion.chunk` + `[DONE]`).

## Agent Endpoints

- `POST /api/v1/agents/link`: Exchanges a single-use `one_time_code`, `hardware`, and `hardware_fingerprint` for an `agent_token` and `provider_id`.
- `POST /api/v1/agents/speedtest/ping`: Measures round-trip latency and upload/download throughput during hardware scan.
- `WS /ws/agent`: Outbound persistent WebSocket connection authenticated with `Authorization: Bearer <agent_token>`.
  - Agent -> Relay messages: `heartbeat`, `job_token`, `job_complete`, `job_error`, `pause_ack`.
  - Relay -> Agent messages: `job_dispatch`, `job_cancel`, `pause`, `resume`.

## Admin Endpoints (Manual Onboarding & Phase 1 Ops)

Authentication: `X-Admin-Secret: <P2P_ADMIN_SECRET>`

- `POST /admin/providers`: Creates a Provider manually and returns an initial 15-minute one-time linking code.
- `POST /admin/providers/{provider_id}/link-code`: Generates a new one-time linking code.
- `GET /admin/providers`: Lists Providers, online/paused state, hardware capabilities, and fixed limits.
- `POST /admin/providers/{provider_id}/pause`: Instantly pauses sharing on the platform and pushes `pause` over the Relay.
- `POST /admin/providers/{provider_id}/resume`: Resumes sharing.
- `GET /admin/jobs`: Lists recent jobs, status, retries, and latencies.
- `GET /admin/metrics/phase1-report`: Aggregates cost per 1M tokens, tokens/sec, TTFT, failure rate, and exit-gate comparison against the commercial small-model API baseline.
