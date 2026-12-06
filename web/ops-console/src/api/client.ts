// Typed API layer — mirrors exact backend schemas, no `any`
// Endpoints used:
//   GET  /healthz
//   GET  /admin/providers
//   GET  /admin/providers/{id}
//   POST /admin/providers
//   POST /admin/providers/{id}/pause
//   POST /admin/providers/{id}/resume
//   POST /admin/providers/{id}/link-code
//   GET  /admin/jobs?limit=&provider_id=
//   GET  /admin/metrics/phase1-report
//   GET  /v1/models
//   POST /v1/chat/completions (stream)

// ---- Stored credentials ------------------------------------------------
export interface Credentials {
  baseUrl: string;
  adminSecret: string;
  apiKey: string;
}

const LS_URL_KEY = "p2p_base_url";
const LS_KEY_KEY = "p2p_api_key";
const SS_SECRET_KEY = "p2p_admin_secret";
const SS_CSRF_KEY = "p2p_csrf_token";

export function saveCredentials(creds: Credentials): void {
  localStorage.setItem(LS_URL_KEY, creds.baseUrl);
  localStorage.setItem(LS_KEY_KEY, creds.apiKey);
  sessionStorage.setItem(SS_SECRET_KEY, creds.adminSecret);
}

export function saveCsrfToken(token: string): void {
  sessionStorage.setItem(SS_CSRF_KEY, token);
}

export function loadCsrfToken(): string {
  return sessionStorage.getItem(SS_CSRF_KEY) ?? "";
}

export function loadCredentials(): Credentials {
  const defaultUrl =
    typeof window !== "undefined" && window.location.origin.startsWith("http")
      ? window.location.origin
      : "http://127.0.0.1:8000";

  const savedUrl = localStorage.getItem(LS_URL_KEY);
  // If the saved URL is localhost/127.0.0.1 but we're running on a deployed host, default to the current host
  const effectiveUrl =
    savedUrl && !(savedUrl.includes("127.0.0.1") && defaultUrl !== "http://127.0.0.1:8000")
      ? savedUrl
      : defaultUrl;

  return {
    baseUrl: effectiveUrl,
    apiKey: localStorage.getItem(LS_KEY_KEY) || "user-key-1",
    adminSecret: sessionStorage.getItem(SS_SECRET_KEY) ?? "",
  };
}

export function clearCredentials(): void {
  localStorage.removeItem(LS_URL_KEY);
  localStorage.removeItem(LS_KEY_KEY);
  sessionStorage.removeItem(SS_SECRET_KEY);
  sessionStorage.removeItem(SS_CSRF_KEY);
}

// ---- Types ---------------------------------------------------------------
export interface CapacityLimits {
  cpu_pct: number;
  gpu_pct: number;
  vram_mb: number;
  ram_mb: number;
  bandwidth_mbps: number;
}

export interface HardwareSpec {
  os_name: string;
  arch: string;
  cpu_model: string;
  cpu_cores: number;
  ram_total_mb: number;
  ram_free_mb: number;
  gpu_name: string | null;
  vram_total_mb: number;
  vram_free_mb: number;
  disk_free_gb: number;
  upload_mbps: number;
  download_mbps: number;
  latency_ms: number;
  benchmark_tps: number;
  hardware_fingerprint: string;
}

export interface Provider {
  provider_id: string;
  name: string;
  region: string;
  linked: boolean;
  online: boolean;
  paused: boolean;
  agent_version: string | null;
  active_job_id: string | null;
  benchmark_tps: number;
  hardware: HardwareSpec | null;
  limits: CapacityLimits | null;
  last_heartbeat_at: string | null;
  created_at: string | null;
}

export interface ProviderDetail extends Provider {
  recent_jobs: Job[];
}

export interface Job {
  job_id: string;
  model: string;
  status: string;
  provider_id: string | null;
  attempts: number;
  retries: number;
  prompt_tokens: number;
  completion_tokens: number;
  ttft_ms: number | null;
  total_ms: number | null;
  tokens_per_sec: number | null;
  billed_usd: number;
  estimated_cost_usd: number;
  failure_reason: string | null;
  created_at: string | null;
  completed_at: string | null;
}

export interface PerProviderStat {
  provider_id: string;
  name: string;
  region: string;
  online: boolean;
  paused: boolean;
  jobs_completed: number;
  jobs_failed: number;
  total_tokens: number;
  avg_tokens_per_sec: number;
  avg_ttft_ms: number;
}

export interface Phase1Report {
  phase: number;
  providers: {
    registered: number;
    online: number;
    paused: number;
    target_range: string;
  };
  jobs: {
    total: number;
    completed: number;
    failed: number;
    retried: number;
    failure_rate_pct: number;
    retry_rate_pct: number;
  };
  tokens: {
    prompt_tokens: number;
    completion_tokens: number;
    total_tokens: number;
  };
  performance: {
    avg_ttft_ms: number;
    avg_tokens_per_sec: number;
    avg_total_latency_ms: number;
  };
  economics: {
    commercial_baseline_per_1m_usd: number;
    effective_price_per_1m_usd: number;
    estimated_provider_cost_per_1m_usd: number;
    total_billed_usd: number;
    total_estimated_cost_usd: number;
    savings_vs_baseline_pct: number;
  };
  exit_gate: {
    target_savings_pct: number;
    beats_baseline_by_30_pct: boolean;
  };
  per_provider: PerProviderStat[];
}

export interface Model {
  id: string;
  display_name: string;
  max_context_tokens: number;
  min_vram_mb: number;
  min_ram_mb: number;
  quantization: string;
  tasks: string[];
  price_per_1m_usd: number;
}

export interface CreateProviderPayload {
  name: string;
  region: string;
  contact?: string;
  notes?: string;
}

export interface CreateProviderResponse {
  provider_id: string;
  name: string;
  region: string;
  one_time_code: string;
  code_expires_at: string;
}

export interface LinkCodeResponse {
  provider_id: string;
  one_time_code: string;
  expires_at: string;
}

// Provider Self-Onboarding & Auth Types
export interface UserAccount {
  id: string;
  email: string;
  role: "provider" | "operator";
  status: "active" | "pending" | "rejected";
  created_at: string;
  csrf_token: string;
}

export interface ApiKeyItem {
  id: string;
  name: string;
  key_prefix: string;
  last_used_at: string | null;
  created_at: string;
}

export interface ApiKeyCreateResponse extends ApiKeyItem {
  raw_key: string;
}

export interface DeviceListItem {
  id: string;
  name: string;
  os_target?: string | null;
  online: boolean;
  paused: boolean;
  hardware_fingerprint?: string | null;
  last_heartbeat_at?: string | null;
  agent_version?: string | null;
  benchmark_tps: number;
  active_jobs: number;
  is_linked: boolean;
  created_at: string;
}

export interface RecentJobItem {
  job_id: string;
  tokens: number;
  tokens_per_sec?: number | null;
  status: string;
  duration_ms?: number | null;
}

export interface DeviceDetail {
  id: string;
  name: string;
  os_target?: string | null;
  online: boolean;
  paused: boolean;
  hardware_fingerprint?: string | null;
  last_heartbeat_at?: string | null;
  agent_version?: string | null;
  hardware?: HardwareSpec | null;
  limits: CapacityLimits;
  recent_jobs: RecentJobItem[];
  created_at: string;
  is_linked: boolean;
}

export interface DeviceCreateResponse {
  id: string;
  name: string;
  os_target: string;
  one_time_code: string;
  code_expires_at: string;
  install_command: string;
  install_script_sha256: string;
  server_url: string;
}

export interface LinkCodeRegenerateResponse {
  one_time_code: string;
  code_expires_at: string;
  install_command: string;
  install_script_sha256: string;
  server_url: string;
}

export interface ModelRequirementItem {
  id: string;
  display_name: string;
  min_ram_mb: number;
  min_vram_mb: number;
  tier: string;
}

export interface OnboardingOsContent {
  os: string;
  supported: boolean;
  status_badge?: string | null;
  headline: string;
  requirements_checklist: string[];
  troubleshooting_tips: string[];
  security_notice: string;
  catalog_models: ModelRequirementItem[];
  doctor_command: string;
  install_command_template: string;
  script_url: string;
  script_sha256: string;
}

// ---- Client factory -------------------------------------------------------
class ApiError extends Error {
  constructor(
    public status: number,
    message: string
  ) {
    super(message);
    this.name = "ApiError";
  }
}

function buildClient(creds: Credentials) {
  const base = creds.baseUrl.replace(/\/$/, "");

  async function req<T>(
    method: string,
    path: string,
    opts: { admin?: boolean; user?: boolean; body?: unknown; csrf?: boolean } = {}
  ): Promise<T> {
    const headers: Record<string, string> = { "Content-Type": "application/json" };
    if (opts.user) headers["Authorization"] = `Bearer ${creds.apiKey}`;
    if (opts.csrf) {
      const token = loadCsrfToken();
      if (token) headers["x-csrf-token"] = token;
    }

    const res = await fetch(`${base}${path}`, {
      method,
      headers,
      credentials: "include",
      body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
    });
    if (!res.ok) {
      let detail = res.statusText;
      try {
        const j = (await res.json()) as { detail?: string };
        if (j.detail) detail = j.detail;
      } catch {
        // ignore parse error
      }
      throw new ApiError(res.status, detail);
    }
    return res.json() as Promise<T>;
  }

  return {
    // Health
    healthz: () => req<{ status: string; phase: string }>("GET", "/healthz"),

    // Providers (Admin)
    listProviders: () =>
      req<{ providers: Provider[] }>("GET", "/admin/providers", { admin: true }),
    getProvider: (id: string) =>
      req<ProviderDetail>("GET", `/admin/providers/${id}`, { admin: true }),
    createProvider: (payload: CreateProviderPayload) =>
      req<CreateProviderResponse>("POST", "/admin/providers", { admin: true, body: payload }),
    pauseProvider: (id: string) =>
      req<{ provider_id: string; paused: boolean }>("POST", `/admin/providers/${id}/pause`, {
        admin: true,
      }),
    resumeProvider: (id: string) =>
      req<{ provider_id: string; paused: boolean }>("POST", `/admin/providers/${id}/resume`, {
        admin: true,
      }),
    issueLinkCode: (id: string) =>
      req<LinkCodeResponse>("POST", `/admin/providers/${id}/link-code`, { admin: true }),

    listPendingAccounts: () =>
      req<{ accounts: { id: string; email: string; status: string; created_at?: string }[] }>(
        "GET",
        "/admin/accounts/pending",
        { admin: true }
      ),
    approveAccount: (id: string) =>
      req<{ status: string }>("POST", `/admin/accounts/${id}/approve`, { admin: true }),
    rejectAccount: (id: string) =>
      req<{ status: string }>("POST", `/admin/accounts/${id}/reject`, { admin: true }),

    // Jobs
    listJobs: (limit = 50, providerId?: string) => {
      const qs = new URLSearchParams({ limit: String(limit) });
      if (providerId) qs.set("provider_id", providerId);
      return req<{ jobs: Job[] }>("GET", `/admin/jobs?${qs}`, { admin: true });
    },

    // Report
    phase1Report: () =>
      req<Phase1Report>("GET", "/admin/metrics/phase1-report", { admin: true }),

    // Models
    listModels: () => req<{ data: Model[] }>("GET", "/v1/models", { user: true }),

    // Streaming chat
    chatCompletionStream: (payload: {
      model: string;
      messages: { role: string; content: string }[];
      max_tokens: number;
      temperature: number;
      system?: string;
    }) => {
      const messages = payload.system
        ? [{ role: "system", content: payload.system }, ...payload.messages]
        : payload.messages;
      return fetch(`${base}/v1/chat/completions`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${creds.apiKey}`,
        },
        body: JSON.stringify({ ...payload, messages, stream: true }),
      });
    },

    // Provider Auth Routes
    signup: async (email: string, password: string): Promise<UserAccount> => {
      const res = await req<UserAccount>("POST", "/api/v1/auth/signup", { body: { email, password } });
      if (res.csrf_token) saveCsrfToken(res.csrf_token);
      return res;
    },
    login: async (email: string, password: string): Promise<UserAccount> => {
      const res = await req<UserAccount>("POST", "/api/v1/auth/login", { body: { email, password } });
      if (res.csrf_token) saveCsrfToken(res.csrf_token);
      return res;
    },
    logout: async (): Promise<void> => {
      await req<{ status: string }>("POST", "/api/v1/auth/logout", { csrf: true });
      clearCredentials();
    },
    me: async (): Promise<UserAccount> => {
      const res = await req<UserAccount>("GET", "/api/v1/auth/me");
      if (res.csrf_token) saveCsrfToken(res.csrf_token);
      return res;
    },
    listApiKeys: () => req<ApiKeyItem[]>("GET", "/api/v1/auth/api-keys"),
    createApiKey: (name: string) =>
      req<ApiKeyCreateResponse>("POST", "/api/v1/auth/api-keys", { body: { name }, csrf: true }),
    revokeApiKey: (id: string) =>
      req<{ status: string }>("DELETE", `/api/v1/auth/api-keys/${id}`, { csrf: true }),

    // Provider Device Routes
    getOnboardingContent: (os: string) =>
      req<OnboardingOsContent>("GET", `/api/v1/provider/onboarding/${os}`),
    listDevices: () =>
      req<DeviceListItem[]>("GET", "/api/v1/provider/devices"),
    createDevice: (payload: { os: string; nickname?: string }) =>
      req<DeviceCreateResponse>("POST", "/api/v1/provider/devices", { body: payload, csrf: true }),
    getDevice: (id: string) =>
      req<DeviceDetail>("GET", `/api/v1/provider/devices/${id}`),
    regenerateDeviceCode: (id: string) =>
      req<LinkCodeRegenerateResponse>("POST", `/api/v1/provider/devices/${id}/link-code`, { csrf: true }),
    updateDeviceLimits: (id: string, limits: Partial<CapacityLimits>) =>
      req<{ status: string }>("PATCH", `/api/v1/provider/devices/${id}/limits`, { body: limits, csrf: true }),
    pauseDevice: (id: string) =>
      req<{ paused: boolean }>("POST", `/api/v1/provider/devices/${id}/pause`, { csrf: true }),
    resumeDevice: (id: string) =>
      req<{ paused: boolean }>("POST", `/api/v1/provider/devices/${id}/resume`, { csrf: true }),
    deleteDevice: (id: string) =>
      req<{ status: string }>("DELETE", `/api/v1/provider/devices/${id}`, { csrf: true }),
  };
}

export type ApiClient = ReturnType<typeof buildClient>;
export { buildClient, ApiError };
