# Peer-to-Peer AI Compute Platform — Phase 1 & Provider Self-Onboarding

Phase 1 ("Prove it works") implementation of the Peer-to-Peer AI Compute Platform with **Self-Serve Provider Onboarding**, OS-specific guided setup, machine management, and Operator Console.

---

## Features

1. **Provider Self-Onboarding**:
   - Direct account registration (`POST /api/v1/auth/signup`) with bcrypt password hashing and session cookies.
   - Optional `P2P_REQUIRE_PROVIDER_APPROVAL` mode to gate onboarding until operator review.
   - OS-specific guided wizard (Windows, Linux, macOS).
   - "My Devices" dashboard with live hardware specs, resource limits, and Pause/Resume.
2. **`p2p-agent doctor`**:
   - Inspects OS architecture, Python version, RAM, disk space, GPU drivers, and container runtimes.
   - Outputs human-readable checklist or machine JSON (`--json`).
3. **One-Step Installers Served Over HTTPS**:
   - `/install/linux.sh` and `/install/windows.ps1` served directly from the platform with SHA-256 integrity verification.
4. **Security & Isolation**:
   - Single-use 15-minute link codes stored as SHA-256 hashes.
   - Duplicate physical hardware fingerprints blocked across accounts.
   - Device count cap (`P2P_MAX_DEVICES_PER_ACCOUNT`, default 3).
   - Rate limiting on auth and link code generation.
   - Prompt inputs and outputs are never returned to admin or provider views.
5. **Operator Ops Console & Playground**:
   - Admin console with exit-gate economics report (30%+ target savings vs baseline).
   - Real-time OpenAI-compatible SSE streaming chat playground.

---

## Environment Variables

| Variable | Default | Purpose |
| :--- | :--- | :--- |
| `P2P_PORT` | `8000` | Port for the backend and unified web service |
| `P2P_HOST` | `0.0.0.0` | Bind host |
| `P2P_DATABASE_URL` | `sqlite+aiosqlite:///./p2p_phase1.db` | SQLAlchemy async connection string (SQLite or PostgreSQL) |
| `P2P_ADMIN_SECRET` | `dev-admin-secret` | Shared secret for Operator Console (`X-Admin-Secret`) |
| `P2P_API_KEYS` | `user-key-1` | Comma-separated user Bearer API keys |
| `P2P_CORS_ORIGINS_CSV` | `*` or localhost ports | Allowed CORS origins for external frontends |
| `P2P_PUBLIC_BASE_URL` | `""` | Public platform URL (e.g. `https://p2p.example.com`) |
| `P2P_REQUIRE_PROVIDER_APPROVAL` | `false` | When true, new provider accounts must be approved by admin |
| `P2P_MAX_DEVICES_PER_ACCOUNT` | `3` | Maximum number of compute devices per provider account |

---

## Quickstart

### 1. Start Platform Backend & Web Console

```bash
export P2P_ADMIN_SECRET="dev-admin-secret"
export P2P_API_KEYS="user-key-1"
python3 -m backend.app
```

Access the console in your browser at `http://localhost:8000` (or `http://localhost:5173` if running Vite dev server).

### 2. Self-Onboard a Machine as a Provider

1. Open `http://localhost:8000` and switch to the **Provider Portal** (or visit directly).
2. Create an account with your email and password.
3. Click **Add Device** $\rightarrow$ select your OS (Linux, Windows, or macOS).
4. Run the generated install & link command on your computer:
   ```bash
   p2p-agent link --server http://localhost:8000 --code <ONE_TIME_CODE>
   p2p-agent run
   ```
5. Your machine will appear in **My Devices** with detected hardware, benchmark speed, and capacity limits.

### 3. Verify Hardware with Doctor CLI

```bash
p2p-agent doctor --server http://localhost:8000
# or JSON format:
p2p-agent doctor --server http://localhost:8000 --json
```

### 4. Run Tests

```bash
# Backend unit & integration tests (13 tests)
python3 -m unittest discover -s tests -v

# Frontend component & wizard tests (11 tests)
cd web/ops-console && npm test
```
