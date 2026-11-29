from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field


AGENT_PROTOCOL_VERSION = "0.1.0"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class CapacityLimits(BaseModel):
    """Fixed resource caps in Phase 1; each dimension is enforced independently."""

    cpu_pct: float = Field(default=50.0, ge=5.0, le=100.0)
    gpu_pct: float = Field(default=50.0, ge=0.0, le=100.0)
    vram_mb: int = Field(default=4096, ge=0)
    ram_mb: int = Field(default=4096, ge=512)
    bandwidth_mbps: float = Field(default=25.0, ge=1.0)


class HardwareSpec(BaseModel):
    """Hardware and benchmark profile reported by the Provider Agent."""

    os_name: str
    arch: str
    cpu_model: str
    cpu_cores: int = Field(ge=1)
    ram_total_mb: int = Field(ge=1)
    ram_free_mb: int = Field(ge=0)
    gpu_name: str | None = None
    vram_total_mb: int = Field(default=0, ge=0)
    vram_free_mb: int = Field(default=0, ge=0)
    disk_free_gb: float = Field(ge=0.0)
    upload_mbps: float = Field(default=0.0, ge=0.0)
    download_mbps: float = Field(default=0.0, ge=0.0)
    latency_ms: float = Field(default=0.0, ge=0.0)
    benchmark_tps: float = Field(default=0.0, ge=0.0)
    hardware_fingerprint: str = Field(min_length=8)


class LinkRequest(BaseModel):
    one_time_code: str = Field(min_length=4)
    agent_version: str = Field(default=AGENT_PROTOCOL_VERSION)
    hardware: HardwareSpec
    limits: CapacityLimits = Field(default_factory=CapacityLimits)


class LinkResponse(BaseModel):
    provider_id: str
    provider_name: str
    agent_token: str
    min_agent_version: str
    heartbeat_interval_s: int


class ChatMessage(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str


class JobDispatch(BaseModel):
    type: Literal["job_dispatch"] = "job_dispatch"
    job_id: str
    attempt: int = 1
    model: str
    messages: list[ChatMessage]
    max_tokens: int = Field(default=256, ge=1, le=8192)
    temperature: float = Field(default=0.7, ge=0.0, le=2.0)
    stream: bool = False
    max_context_tokens: int = 8192


class JobCancel(BaseModel):
    type: Literal["job_cancel"] = "job_cancel"
    job_id: str
    reason: str = "cancelled"


class ControlCommand(BaseModel):
    type: Literal["pause", "resume"]
    reason: str = "operator"


class HeartbeatMessage(BaseModel):
    type: Literal["heartbeat"] = "heartbeat"
    agent_version: str = AGENT_PROTOCOL_VERSION
    paused: bool = False
    cpu_used_pct: float = 0.0
    gpu_used_pct: float = 0.0
    ram_free_mb: int = 0
    vram_free_mb: int = 0
    active_job_id: str | None = None
    limits: CapacityLimits
    benchmark_tps: float = 0.0
    timestamp: str = Field(default_factory=utc_now_iso)


class JobTokenMessage(BaseModel):
    type: Literal["job_token"] = "job_token"
    job_id: str
    attempt: int
    token: str
    seq: int


class JobCompleteMessage(BaseModel):
    type: Literal["job_complete"] = "job_complete"
    job_id: str
    attempt: int
    prompt_tokens: int
    completion_tokens: int
    ttft_ms: float
    total_ms: float
    tokens_per_sec: float


class JobErrorMessage(BaseModel):
    type: Literal["job_error"] = "job_error"
    job_id: str
    attempt: int
    error: str
    retryable: bool = True


class PauseAckMessage(BaseModel):
    type: Literal["pause_ack"] = "pause_ack"
    paused: bool
    timestamp: str = Field(default_factory=utc_now_iso)


class JobStatus(str, Enum):
    QUEUED = "queued"
    DISPATCHED = "dispatched"
    STREAMING = "streaming"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


def parse_ws_payload(data: dict[str, Any]) -> BaseModel:
    msg_type = data.get("type")
    mapping: dict[str, type[BaseModel]] = {
        "heartbeat": HeartbeatMessage,
        "job_dispatch": JobDispatch,
        "job_cancel": JobCancel,
        "job_token": JobTokenMessage,
        "job_complete": JobCompleteMessage,
        "job_error": JobErrorMessage,
        "pause": ControlCommand,
        "resume": ControlCommand,
        "pause_ack": PauseAckMessage,
    }
    cls = mapping.get(str(msg_type))
    if cls is None:
        raise ValueError(f"Unknown message type: {msg_type}")
    return cls.model_validate(data)
