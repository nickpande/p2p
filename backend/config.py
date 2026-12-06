from __future__ import annotations

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class BackendSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="P2P_", extra="ignore")

    host: str = "0.0.0.0"
    port: int = 8000
    database_url: str = "sqlite+aiosqlite:///./p2p_phase1.db"
    admin_secret: str = "dev-admin-secret"
    api_keys_csv: str = "user-key-1"
    cors_origins_csv: str = "http://localhost:5173,http://127.0.0.1:5173"
    public_base_url: str = ""

    # Self-onboarding & device protections
    operator_emails_csv: str = ""
    require_provider_approval: bool = False
    max_devices_per_account: int = 3
    max_active_link_codes_per_account: int = 3
    session_lifetime_days: int = 30
    rate_limit_auth_window_s: int = 60
    rate_limit_auth_max_requests: int = 15

    min_agent_version: str = "0.1.0"
    heartbeat_interval_s: int = 3
    heartbeat_timeout_s: float = 10.0
    stall_timeout_s: float = 90.0
    queue_wait_timeout_s: float = 20.0
    max_job_attempts: int = 3

    # Phase 1 economics baselines (USD per 1M tokens)
    commercial_baseline_per_1m_usd: float = Field(default=0.15, gt=0.0)
    estimated_provider_cost_per_1m_usd: float = Field(default=0.04, gt=0.0)
    platform_price_per_1m_usd: float = Field(default=0.07, gt=0.0)

    @property
    def api_keys(self) -> set[str]:
        return {k.strip() for k in self.api_keys_csv.split(",") if k.strip()}

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.cors_origins_csv.split(",") if o.strip()]

    @property
    def operator_emails(self) -> set[str]:
        return {e.strip().lower() for e in self.operator_emails_csv.split(",") if e.strip()}
