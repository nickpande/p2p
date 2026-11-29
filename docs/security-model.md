# Phase 1 Security & Isolation Model

## Protecting the Provider

1. **Zero Inbound Ports**: The Agent initiates outbound WebSocket connections only.
2. **Sandbox Isolation (P11)**:
   - Docker mode runs inference inside `--network=none`, `--read-only`, `--cap-drop=ALL`, `--security-opt=no-new-privileges`, explicit CPU/memory/GPU caps, and a read-only vetted models directory — zero access to the Provider's personal files, camera, or applications.
   - Subprocess fallback runs in an isolated temporary working directory with stripped environment variables and OS `resource.setrlimit` memory/CPU bounds.
3. **Vetted Models & Checksums**: Only models listed in the platform catalog with matching SHA-256 checksums may be loaded; Providers cannot upload custom models in version 1.
4. **Single-Machine Hardware Fingerprint**: Linking checks hardware fingerprints to prevent duplicate registration of the same machine across accounts.

## Protecting Users & Platform

1. **No Prompt Persistence on Provider**: Prompts are passed in memory for the active job only; the Agent stores no prompt history on disk.
2. **Sensitive Data Notice**: Version 1 is strictly out of scope for sensitive or enterprise data; prompts exceeding context limits are rejected at the gateway.
3. **Authentication**:
   - Single-use, short-lived (15 min) linking codes exchanged for per-provider bearer tokens (stored hashed on the backend).
   - Separate `X-Admin-Secret` for manual Phase 1 operator endpoints and `Authorization: Bearer` keys for User API access.
