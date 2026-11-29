# Phase 1 Operator Console (`p2p-ops-console`)

A single-operator web console for managing the Phase 1 pilot of the Peer-to-Peer AI Compute Platform. Enables onboarding providers, monitoring machine metrics, testing OpenAI-compatible chat completions with mid-stream failover, and evaluating the Phase 1 exit gate metrics.

## Tech Stack

- **Framework**: Vite + React 18 + TypeScript
- **Styling**: Tailwind CSS (neutral zinc/slate palette + indigo accent)
- **Data Fetching**: TanStack Query (5s polling paused when tab is hidden)
- **Icons**: Lucide React
- **Charts**: Recharts (tokens/sec by provider, effective price vs baseline)
- **Testing**: Vitest + React Testing Library, Playwright

---

## Getting Started

### 1. Prerequisites

- Node.js (v18+)
- Running Phase 1 backend (FastAPI on `http://127.0.0.1:8000`)

### 2. Installation

```bash
cd web/ops-console
npm install
```

### 3. Environment Variables

Create `.env` if custom configurations are needed (defaults are preset):

```env
# URL for Vite proxy in development
VITE_API_BASE_URL=http://127.0.0.1:8000
```

### 4. Running the Development Server

```bash
npm run dev
```

Visit [http://localhost:5173](http://localhost:5173). The dev server proxies `/v1`, `/admin`, `/api`, and `/healthz` directly to `http://127.0.0.1:8000`.

### 5. Production Build

```bash
npm run build
npm run preview
```

### 6. Running Tests

```bash
# Run unit & component tests (AddProviderDialog, Exit-gate banner)
npm test

# Run Playwright E2E tests (requires running backend & local browser)
npm run test:e2e
```

---

## Security & Privacy

1. **Credentials**:
   - `Admin Secret` (`X-Admin-Secret`) is kept exclusively in `sessionStorage` and never logged or exposed in URLs.
   - `API Base URL` and `User API Key` are stored in `localStorage`.
2. **Privacy**:
   - Operator views never display user chat prompts or completions.
   - Playground contains an explicit warning: *"Not for sensitive data"*.

---

## Screens

1. **Settings / Connect**:
   - Configures backend URL, Admin Secret, and User API Key.
   - Live connectivity status (`/healthz`).
2. **Overview**:
   - Summary stat cards: online providers, paused machines, jobs completed, failure rate, retry rate, avg speed, TTFT.
   - Exit-Gate Banner: Highlights whether the platform achieved ≥30% savings compared to baseline.
3. **Providers**:
   - Live machine table with hardware spec, benchmark TPS, active jobs, relative heartbeat, and agent version.
   - **Add Provider Dialog**: Generates one-time link code with a 15-minute countdown and copyable bash/PowerShell CLI commands.
   - **Row Drawer**: Details machine capacity limits, recent jobs (speed/size only), and Pause/Resume controls.
4. **Playground**:
   - Streaming SSE chat completions interface (`/v1/chat/completions`).
   - Model selector, temperature/max token sliders, and system prompt.
   - Response badges showing provider served, TTFT, speed (tokens/sec), and failover retry indicators.
5. **Phase 1 Report**:
   - Table and charts displaying benchmark vs live throughput per provider and effective cost comparison.
   - Export report as CSV and JSON.
