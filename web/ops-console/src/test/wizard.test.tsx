import { describe, it, expect, vi } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ApiContext } from "../api/context";
import { AddDeviceWizard } from "../components/provider/AddDeviceWizard";
import type { ApiClient, OnboardingOsContent, DeviceDetail } from "../api/client";

const stubCreds = { baseUrl: "http://localhost:8000", adminSecret: "s", apiKey: "k" };

function makeQc() {
  return new QueryClient({ defaultOptions: { queries: { retry: false } } });
}

const mockLinuxContent: OnboardingOsContent = {
  os: "linux",
  supported: true,
  status_badge: null,
  headline: "Linux x86_64",
  requirements_checklist: ["Python 3.11+", "4 GB RAM minimum"],
  troubleshooting_tips: ["Check permissions"],
  security_notice: "Runs in isolated sandbox.",
  catalog_models: [
    { id: "llama-3.2-3b", display_name: "Llama 3.2 3B", min_ram_mb: 2048, min_vram_mb: 0, tier: "small" },
  ],
  doctor_command: "p2p-agent doctor",
  install_command_template: "bash <(curl -sSf http://test/install/linux.sh)",
  script_url: "http://test/install/linux.sh",
  script_sha256: "sha256dummy1234567890",
};

const mockMacContent: OnboardingOsContent = {
  os: "macos",
  supported: true,
  status_badge: "Experimental, CPU only",
  headline: "macOS (Apple Silicon & Intel)",
  requirements_checklist: ["macOS 12.0+", "8 GB Unified Memory"],
  troubleshooting_tips: ["Energy Saver settings"],
  security_notice: "Runs in user space.",
  catalog_models: [
    { id: "llama-3.2-3b", display_name: "Llama 3.2 3B", min_ram_mb: 2048, min_vram_mb: 0, tier: "small" },
  ],
  doctor_command: "p2p-agent doctor",
  install_command_template: "bash <(curl -sSf http://test/install/linux.sh)",
  script_url: "http://test/install/linux.sh",
  script_sha256: "sha256dummy1234567890",
};

function makeCtx(overrides: Partial<ApiClient> = {}) {
  return {
    creds: stubCreds,
    connected: true as boolean | null,
    user: { id: "acc_1", email: "test@example.com", role: "provider" as const, status: "active" as const, created_at: "", csrf_token: "csrf" },
    userLoading: false,
    setUser: vi.fn(),
    refreshUser: vi.fn().mockResolvedValue(undefined),
    setCreds: vi.fn(),
    refresh: vi.fn(),
    client: {
      getOnboardingContent: vi.fn().mockImplementation((os: string) => {
        if (os === "macos") return Promise.resolve(mockMacContent);
        return Promise.resolve(mockLinuxContent);
      }),
      createDevice: vi.fn().mockResolvedValue({
        id: "prov_dev1",
        name: "Test Machine",
        os_target: "linux",
        one_time_code: "LINK1234",
        code_expires_at: new Date(Date.now() + 15 * 60 * 1000).toISOString(),
        install_command: "curl http://test | bash",
        install_script_sha256: "abcdef123456",
        server_url: "http://test",
      }),
      getDevice: vi.fn().mockResolvedValue({
        id: "prov_dev1",
        name: "Test Machine",
        is_linked: false,
        online: false,
        paused: false,
        limits: { cpu_pct: 50, gpu_pct: 50, ram_mb: 4096, vram_mb: 4096, bandwidth_mbps: 25 },
        recent_jobs: [],
        created_at: "",
      } as DeviceDetail),
      updateDeviceLimits: vi.fn().mockResolvedValue({ status: "updated" }),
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

describe("AddDeviceWizard", () => {
  it("renders Step 1 with OS cards and allows changing OS", () => {
    wrap(<AddDeviceWizard onDone={vi.fn()} onCancel={vi.fn()} />);

    expect(screen.getByText("Add Compute Device")).toBeInTheDocument();
    expect(screen.getByText("Choose OS")).toBeInTheDocument();
    expect(screen.getByText("Linux")).toBeInTheDocument();
    expect(screen.getByText("Windows")).toBeInTheDocument();
    expect(screen.getByText("macOS")).toBeInTheDocument();

    // Select macOS
    fireEvent.click(screen.getByText("macOS"));
    expect(screen.getByText("Experimental, CPU only")).toBeInTheDocument();
  });

  it("navigates to Step 2 and displays requirements & catalog models", async () => {
    wrap(<AddDeviceWizard onDone={vi.fn()} onCancel={vi.fn()} />);

    // Click Next: Check Requirements
    fireEvent.click(screen.getByText(/Next: Check Requirements/i));

    await waitFor(() => {
      expect(screen.getByText("Hardware & Environment Checklist")).toBeInTheDocument();
      expect(screen.getByText("Catalog Models You Can Host")).toBeInTheDocument();
      expect(screen.getByText("Llama 3.2 3B")).toBeInTheDocument();
    });
  });

  it("creates device and displays link code with countdown in Step 3", async () => {
    wrap(<AddDeviceWizard onDone={vi.fn()} onCancel={vi.fn()} />);

    // Go to Step 2
    fireEvent.click(screen.getByText(/Next: Check Requirements/i));

    // Wait for Step 2 then click Generate Link Code
    await waitFor(() => {
      expect(screen.getByText(/Generate Link Code & Continue/i)).toBeInTheDocument();
    });
    fireEvent.click(screen.getByText(/Generate Link Code & Continue/i));

    // Wait for Step 3 to show link code
    await waitFor(() => {
      expect(screen.getByText("LINK1234")).toBeInTheDocument();
      expect(screen.getByText(/curl http:\/\/test \| bash/)).toBeInTheDocument();
    });
  });

  it("shows honest experimental status for macOS", async () => {
    const ctx = makeCtx();
    wrap(<AddDeviceWizard onDone={vi.fn()} onCancel={vi.fn()} />, ctx);

    // Select macOS
    fireEvent.click(screen.getByText("macOS"));
    fireEvent.click(screen.getByText(/Next: Check Requirements/i));

    await waitFor(() => {
      expect(screen.getByText(/Experimental, CPU only:/i)).toBeInTheDocument();
      expect(screen.getByText(/On macOS, models run in CPU mode/i)).toBeInTheDocument();
    });
  });
});
