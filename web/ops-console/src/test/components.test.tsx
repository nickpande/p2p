import { describe, it, expect, vi } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ApiContext } from "../api/context";
import { AddProviderDialog } from "../components/providers/ProviderDialogs";
import { OverviewPage } from "../components/overview/OverviewPage";
import type { ApiClient, Phase1Report } from "../api/client";

// Minimal stub credentials
const stubCreds = { baseUrl: "http://localhost:8000", adminSecret: "s", apiKey: "k" };

function makeQc() {
  return new QueryClient({ defaultOptions: { queries: { retry: false } } });
}

function makeCtx(overrides: Partial<ApiClient> = {}) {
  return {
    creds: stubCreds,
    connected: true as boolean | null,
    user: null,
    userLoading: false,
    setUser: vi.fn(),
    refreshUser: vi.fn().mockResolvedValue(undefined),
    setCreds: vi.fn(),
    refresh: vi.fn(),
    client: {
      healthz: vi.fn().mockResolvedValue({ status: "ok", phase: "1" }),
      listProviders: vi.fn().mockResolvedValue({ providers: [] }),
      getProvider: vi.fn(),
      createProvider: vi.fn(),
      pauseProvider: vi.fn(),
      resumeProvider: vi.fn(),
      issueLinkCode: vi.fn(),
      listJobs: vi.fn().mockResolvedValue({ jobs: [] }),
      phase1Report: vi.fn(),
      listModels: vi.fn().mockResolvedValue({ data: [] }),
      chatCompletionStream: vi.fn(),
      ...overrides,
    } as unknown as ApiClient,
  };
}

function wrap(ui: React.ReactNode, ctx = makeCtx(), qc = makeQc()) {
  return render(
    <QueryClientProvider client={qc}>
      <ApiContext.Provider value={ctx}>{ui}</ApiContext.Provider>
    </QueryClientProvider>
  );
}

// ---- AddProviderDialog ---------------------------------------------------
describe("AddProviderDialog", () => {
  it("renders with name field and submit button", () => {
    wrap(<AddProviderDialog open={true} onClose={vi.fn()} />);
    expect(screen.getByTestId("add-provider-dialog")).toBeInTheDocument();
    expect(screen.getByTestId("provider-name-input")).toBeInTheDocument();
    expect(screen.getByTestId("create-provider-btn")).toBeDisabled();
  });

  it("enables submit when name typed", async () => {
    wrap(<AddProviderDialog open={true} onClose={vi.fn()} />);
    fireEvent.change(screen.getByTestId("provider-name-input"), {
      target: { value: "gpu-box-1" },
    });
    expect(screen.getByTestId("create-provider-btn")).not.toBeDisabled();
  });

  it("shows link code and expiry countdown after create", async () => {
    const expiresAt = new Date(Date.now() + 15 * 60 * 1000).toISOString();
    const mockCreate = vi.fn().mockResolvedValue({
      provider_id: "prov_123",
      name: "gpu-box-1",
      region: "ap-south",
      one_time_code: "ABCD1234",
      code_expires_at: expiresAt,
    });
    wrap(<AddProviderDialog open={true} onClose={vi.fn()} />, makeCtx({ createProvider: mockCreate }));

    fireEvent.change(screen.getByTestId("provider-name-input"), {
      target: { value: "gpu-box-1" },
    });
    fireEvent.click(screen.getByTestId("create-provider-btn"));

    await waitFor(() => {
      expect(screen.getByText("ABCD1234")).toBeInTheDocument();
    });
    expect(screen.getByTestId("expiry-countdown")).toBeInTheDocument();
  });

  it("shows error message on API failure", async () => {
    const mockCreate = vi.fn().mockRejectedValue(new Error("Admin secret invalid"));
    wrap(<AddProviderDialog open={true} onClose={vi.fn()} />, makeCtx({ createProvider: mockCreate }));

    fireEvent.change(screen.getByTestId("provider-name-input"), {
      target: { value: "fail-box" },
    });
    fireEvent.click(screen.getByTestId("create-provider-btn"));

    await waitFor(() => {
      expect(screen.getByText(/Admin secret invalid/i)).toBeInTheDocument();
    });
  });
});

// ---- Exit-gate banner ---------------------------------------------------
const makeReport = (savings: number, completed: number): Phase1Report => ({
  phase: 1,
  providers: { registered: 2, online: 2, paused: 0, target_range: "3-10" },
  jobs: { total: 10, completed, failed: 0, retried: 1, failure_rate_pct: 0, retry_rate_pct: 10 },
  tokens: { prompt_tokens: 500, completion_tokens: 300, total_tokens: 800 },
  performance: { avg_ttft_ms: 80, avg_tokens_per_sec: 32, avg_total_latency_ms: 400 },
  economics: {
    commercial_baseline_per_1m_usd: 0.15,
    effective_price_per_1m_usd: 0.15 * (1 - savings / 100),
    estimated_provider_cost_per_1m_usd: 0.04,
    total_billed_usd: 0.0001,
    total_estimated_cost_usd: 0.00005,
    savings_vs_baseline_pct: savings,
  },
  exit_gate: { target_savings_pct: 30, beats_baseline_by_30_pct: savings >= 30 && completed > 0 },
  per_provider: [],
});

describe("Exit-gate banner", () => {
  it("shows PASSED when savings >= 30% and jobs completed", async () => {
    const ctx = makeCtx({ phase1Report: vi.fn().mockResolvedValue(makeReport(40, 5)) });
    wrap(<OverviewPage />, ctx);
    await waitFor(() => {
      expect(screen.getByTestId("exit-gate-banner")).toHaveTextContent(/PASSED/i);
    });
  });

  it("shows Not yet when savings < 30%", async () => {
    const ctx = makeCtx({ phase1Report: vi.fn().mockResolvedValue(makeReport(20, 5)) });
    wrap(<OverviewPage />, ctx);
    await waitFor(() => {
      expect(screen.getByTestId("exit-gate-banner")).toHaveTextContent(/Not yet/i);
    });
  });

  it("shows Not yet when no completed jobs even with high savings", async () => {
    const ctx = makeCtx({ phase1Report: vi.fn().mockResolvedValue(makeReport(50, 0)) });
    wrap(<OverviewPage />, ctx);
    await waitFor(() => {
      expect(screen.getByTestId("exit-gate-banner")).toHaveTextContent(/Not yet/i);
    });
  });
});
