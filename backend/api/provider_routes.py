from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from backend.api.auth import (
    check_rate_limit,
    generate_one_time_code,
    get_db,
    get_settings,
    hash_token,
    require_provider_account,
    verify_csrf_token,
)
from backend.catalog.models import PHASE1_MODELS
from backend.config import BackendSettings
from backend.coordinator.engine import Coordinator
from backend.db import AccountRecord, Database, JobRecord, LinkCodeRecord, ProviderRecord
from shared.protocol import CapacityLimits, HardwareSpec


router = APIRouter(prefix="/api/v1/provider", tags=["provider"])


class CreateDeviceRequest(BaseModel):
    os: str = Field(pattern="^(windows|macos|linux)$")
    nickname: str | None = Field(default=None, max_length=128)


class DeviceCreateResponse(BaseModel):
    id: str
    name: str
    os_target: str
    one_time_code: str
    code_expires_at: datetime
    install_command: str
    install_script_sha256: str
    server_url: str


class LinkCodeRegenerateResponse(BaseModel):
    one_time_code: str
    code_expires_at: datetime
    install_command: str
    install_script_sha256: str
    server_url: str


class UpdateLimitsRequest(BaseModel):
    cpu_pct: float | None = Field(default=None, ge=5.0, le=100.0)
    gpu_pct: float | None = Field(default=None, ge=0.0, le=100.0)
    vram_mb: int | None = Field(default=None, ge=0)
    ram_mb: int | None = Field(default=None, ge=512)
    bandwidth_mbps: float | None = Field(default=None, ge=1.0)


class RecentJobItem(BaseModel):
    job_id: str
    tokens: int
    tokens_per_sec: float | None
    status: str
    duration_ms: float | None


class DeviceDetailResponse(BaseModel):
    id: str
    name: str
    os_target: str | None
    online: bool
    paused: bool
    hardware_fingerprint: str | None
    last_heartbeat_at: datetime | None
    agent_version: str | None
    hardware: HardwareSpec | None
    limits: CapacityLimits
    recent_jobs: list[RecentJobItem]
    created_at: datetime
    is_linked: bool


class DeviceListItem(BaseModel):
    id: str
    name: str
    os_target: str | None
    online: bool
    paused: bool
    hardware_fingerprint: str | None
    last_heartbeat_at: datetime | None
    agent_version: str | None
    benchmark_tps: float
    active_jobs: int
    is_linked: bool
    created_at: datetime


class ModelRequirementItem(BaseModel):
    id: str
    display_name: str
    min_ram_mb: int
    min_vram_mb: int
    tier: str


class OnboardingOsContentResponse(BaseModel):
    os: str
    supported: bool
    status_badge: str | None  # e.g. "Experimental, CPU only" or "Coming Soon"
    headline: str
    requirements_checklist: list[str]
    troubleshooting_tips: list[str]
    security_notice: str
    catalog_models: list[ModelRequirementItem]
    doctor_command: str
    install_command_template: str
    script_url: str
    script_sha256: str


def _get_public_server_url(request: Request, settings: BackendSettings) -> str:
    if settings.public_base_url:
        return settings.public_base_url.rstrip("/")
    # Derive from request url
    base = str(request.base_url).rstrip("/")
    # If client accessed through proxy, check x-forwarded-proto/host
    proto = request.headers.get("x-forwarded-proto", request.url.scheme)
    host = request.headers.get("x-forwarded-host", request.headers.get("host", ""))
    if host:
        return f"{proto}://{host}".rstrip("/")
    return base


def _compute_script_sha256(script_path: Path) -> str:
    if not script_path.exists():
        return ""
    h = hashlib.sha256()
    h.update(script_path.read_bytes())
    return h.hexdigest()


@router.get("/onboarding/{os_name}", response_model=OnboardingOsContentResponse)
async def get_onboarding_content(
    os_name: str,
    request: Request,
    settings: BackendSettings = Depends(get_settings),
) -> OnboardingOsContentResponse:
    target_os = os_name.lower().strip()
    if target_os not in ("windows", "macos", "linux"):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unsupported OS")

    server_url = _get_public_server_url(request, settings)
    models_list = [
        ModelRequirementItem(
            id=m.id,
            display_name=m.display_name,
            min_ram_mb=m.min_ram_mb,
            min_vram_mb=m.min_vram_mb,
            tier=m.tier,
        )
        for m in PHASE1_MODELS.values()
    ]

    base_dir = Path(__file__).resolve().parent.parent.parent
    linux_script_path = base_dir / "agent" / "installers" / "install.sh"
    win_script_path = base_dir / "agent" / "installers" / "install.ps1"

    if target_os == "linux":
        sha = _compute_script_sha256(linux_script_path)
        script_url = f"{server_url}/install/linux.sh"
        cmd = f"bash <(curl -sSf {script_url})"
        return OnboardingOsContentResponse(
            os="linux",
            supported=True,
            status_badge=None,
            headline="Linux x86_64 (Ubuntu, Debian, Fedora, Arch)",
            requirements_checklist=[
                "64-bit x86_64 architecture with Linux kernel 5.10+",
                "Python 3.11+ installed",
                "Minimum 4 GB RAM (8 GB+ recommended for medium models)",
                "Docker or Podman installed if running in isolated container mode",
                "NVIDIA driver (535+) & NVIDIA Container Toolkit if sharing GPU compute",
                "Outbound internet connectivity (no incoming ports needed)",
            ],
            troubleshooting_tips=[
                "Permission denied: ensure your user is in the 'docker' group if using container isolation",
                "SELinux: run 'setsebool -P container_manage_cgroup 1' on Fedora/RHEL if container fails",
                "Firewall: only outbound HTTPS/WSS (port 443/80) is required; no firewall holes needed",
            ],
            security_notice="The agent runs unprivileged, makes only outbound reverse tunnel connections, runs inference in sandboxes with zero access to your personal files, and can be paused anytime.",
            catalog_models=models_list,
            doctor_command=f"p2p-agent doctor --server {server_url}",
            install_command_template=cmd,
            script_url=script_url,
            script_sha256=sha,
        )
    elif target_os == "windows":
        sha = _compute_script_sha256(win_script_path)
        script_url = f"{server_url}/install/windows.ps1"
        cmd = f"irm {script_url} | iex"
        return OnboardingOsContentResponse(
            os="windows",
            supported=True,
            status_badge=None,
            headline="Windows 10 / 11 (64-bit)",
            requirements_checklist=[
                "64-bit Windows 10 (version 2004+) or Windows 11",
                "PowerShell 5.1+ and Python 3.11+ in PATH",
                "Minimum 4 GB RAM (8 GB+ recommended)",
                "Docker Desktop with WSL2 backend if using container sandbox mode",
                "NVIDIA driver if offering GPU",
                "Keep PC awake while sharing compute",
            ],
            troubleshooting_tips=[
                "Execution policy error: run 'Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass' in PowerShell",
                "Antivirus prompt: allow python and p2p-agent in Windows Defender",
                "WSL2: run 'wsl --update' in an Administrator PowerShell if Docker fails",
            ],
            security_notice="Your machine initiates all connections outward. User prompt inputs and outputs are never stored on your disk and user code cannot access your private directories.",
            catalog_models=models_list,
            doctor_command=f"p2p-agent doctor --server {server_url}",
            install_command_template=cmd,
            script_url=script_url,
            script_sha256=sha,
        )
    else:  # macos
        # Honest check: Agent works on macOS via Python + simulated/llama.cpp CPU runner, but NO NVIDIA GPU
        return OnboardingOsContentResponse(
            os="macos",
            supported=True,
            status_badge="Experimental, CPU only",
            headline="macOS (Apple Silicon & Intel)",
            requirements_checklist=[
                "macOS 12.0 (Monterey) or later",
                "Python 3.11+ installed (via Homebrew or python.org)",
                "Minimum 8 GB Unified Memory or RAM",
                "Note: NVIDIA GPU detection is not supported on macOS (CPU only)",
            ],
            troubleshooting_tips=[
                "Homebrew Python: run 'brew install python@3.11' if python3 is missing",
                "App Nap / Sleep: configure Energy Saver to avoid sleeping while running as a provider",
            ],
            security_notice="Agent runs in user-space with restricted file isolation and outbound-only WebSocket relay.",
            catalog_models=[m for m in models_list if m.min_vram_mb == 0],
            doctor_command=f"p2p-agent doctor --server {server_url}",
            install_command_template=f"bash <(curl -sSf {server_url}/install/linux.sh)",
            script_url=f"{server_url}/install/linux.sh",
            script_sha256=_compute_script_sha256(linux_script_path),
        )


@router.get("/devices", response_model=list[DeviceListItem])
async def list_devices(
    request: Request,
    db: Database = Depends(get_db),
    account: AccountRecord = Depends(require_provider_account),
) -> list[DeviceListItem]:
    coordinator: Coordinator = request.app.state.coordinator
    live_states = coordinator.get_live_states()
    async with db.session_factory() as session:
        result = await session.execute(
            select(ProviderRecord)
            .where(ProviderRecord.account_id == account.id)
            .order_by(ProviderRecord.created_at.desc())
        )
        providers = result.scalars().all()

    items: list[DeviceListItem] = []
    for p in providers:
        live = live_states.get(p.id)
        online = live["online"] if live else p.online
        paused = live["paused"] if live else p.paused
        tps = live["benchmark_tps"] if live else 0.0
        active_jobs = 1 if (live and live.get("active_job_id")) else 0

        # Check if hardware spec has been linked
        is_linked = bool(p.token_hash or (p.hardware_json and p.hardware_json != "{}"))

        items.append(
            DeviceListItem(
                id=p.id,
                name=p.name,
                os_target=p.os_target,
                online=online,
                paused=paused,
                hardware_fingerprint=p.hardware_fingerprint,
                last_heartbeat_at=p.last_heartbeat_at,
                agent_version=p.agent_version,
                benchmark_tps=tps,
                active_jobs=active_jobs,
                is_linked=is_linked,
                created_at=p.created_at,
            )
        )
    return items


@router.post("/devices", response_model=DeviceCreateResponse)
async def create_device(
    body: CreateDeviceRequest,
    request: Request,
    db: Database = Depends(get_db),
    settings: BackendSettings = Depends(get_settings),
    account: AccountRecord = Depends(require_provider_account),
    _csrf: None = Depends(verify_csrf_token),
) -> DeviceCreateResponse:
    # 1. Device count cap per account
    async with db.session_factory() as session:
        count_res = await session.execute(
            select(func.count()).select_from(ProviderRecord).where(ProviderRecord.account_id == account.id)
        )
        current_count = count_res.scalar() or 0
        if current_count >= settings.max_devices_per_account:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Device cap reached ({settings.max_devices_per_account} devices per account).",
            )

        # 2. Check active unused link codes cap
        active_codes_res = await session.execute(
            select(func.count())
            .select_from(LinkCodeRecord)
            .join(ProviderRecord, LinkCodeRecord.provider_id == ProviderRecord.id)
            .where(
                ProviderRecord.account_id == account.id,
                LinkCodeRecord.used_at.is_(None),
                LinkCodeRecord.expires_at > datetime.now(timezone.utc),
            )
        )
        active_codes = active_codes_res.scalar() or 0
        if active_codes >= settings.max_active_link_codes_per_account:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many pending unlinked devices. Please link or remove existing ones.",
            )

        # Create device
        provider_id = f"prov_{uuid4().hex[:10]}"
        device_name = (body.nickname or f"{body.os}-machine-{current_count + 1}").strip()
        provider = ProviderRecord(
            id=provider_id,
            account_id=account.id,
            name=device_name,
            os_target=body.os,
            region="ap-south",
            contact=account.email,
        )
        session.add(provider)

        # Generate single-use link code (15 minutes)
        one_time_code = generate_one_time_code()
        code_digest = hash_token(one_time_code)
        expires_at = datetime.now(timezone.utc) + timedelta(minutes=15)
        link_rec = LinkCodeRecord(
            code_hash=code_digest,
            provider_id=provider_id,
            expires_at=expires_at,
        )
        session.add(link_rec)
        await session.commit()

    server_url = _get_public_server_url(request, settings)
    base_dir = Path(__file__).resolve().parent.parent.parent
    if body.os == "windows":
        sha = _compute_script_sha256(base_dir / "agent" / "installers" / "install.ps1")
        cmd = f"irm {server_url}/install/windows.ps1 | iex; p2p-agent setup; p2p-agent link --server {server_url} --code {one_time_code}; p2p-agent run"
    else:
        sha = _compute_script_sha256(base_dir / "agent" / "installers" / "install.sh")
        cmd = f"bash <(curl -sSf {server_url}/install/linux.sh) && p2p-agent setup && p2p-agent link --server {server_url} --code {one_time_code} && p2p-agent run"

    return DeviceCreateResponse(
        id=provider_id,
        name=device_name,
        os_target=body.os,
        one_time_code=one_time_code,
        code_expires_at=expires_at,
        install_command=cmd,
        install_script_sha256=sha,
        server_url=server_url,
    )


@router.get("/devices/{device_id}", response_model=DeviceDetailResponse)
async def get_device(
    device_id: str,
    request: Request,
    db: Database = Depends(get_db),
    account: AccountRecord = Depends(require_provider_account),
) -> DeviceDetailResponse:
    coordinator: Coordinator = request.app.state.coordinator
    async with db.session_factory() as session:
        result = await session.execute(
            select(ProviderRecord).where(
                ProviderRecord.id == device_id,
                ProviderRecord.account_id == account.id,
            )
        )
        p = result.scalar_one_or_none()
        if p is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Device not found")

        # Recent jobs
        jobs_res = await session.execute(
            select(JobRecord)
            .where(JobRecord.provider_id == device_id)
            .order_by(JobRecord.created_at.desc())
            .limit(10)
        )
        recent_records = jobs_res.scalars().all()

    live_states = coordinator.get_live_states()
    live = live_states.get(p.id)
    online = live["online"] if live else p.online
    paused = live["paused"] if live else p.paused

    hw: HardwareSpec | None = None
    if live and live.get("hardware"):
        try:
            hw = HardwareSpec.model_validate(live["hardware"])
        except Exception:
            pass
    elif p.hardware_json and p.hardware_json != "{}":
        try:
            hw = HardwareSpec.model_validate_json(p.hardware_json)
        except Exception:
            pass

    limits = (
        CapacityLimits.model_validate_json(p.limits_json)
        if (p.limits_json and p.limits_json != "{}")
        else CapacityLimits()
    )

    recent_jobs = [
        RecentJobItem(
            job_id=j.id,
            tokens=j.prompt_tokens + j.completion_tokens,
            tokens_per_sec=j.tokens_per_sec,
            status=j.status,
            duration_ms=j.total_ms,
        )
        for j in recent_records
    ]

    is_linked = bool(p.token_hash or (p.hardware_json and p.hardware_json != "{}"))

    return DeviceDetailResponse(
        id=p.id,
        name=p.name,
        os_target=p.os_target,
        online=online,
        paused=paused,
        hardware_fingerprint=p.hardware_fingerprint,
        last_heartbeat_at=p.last_heartbeat_at,
        agent_version=p.agent_version,
        hardware=hw,
        limits=limits,
        recent_jobs=recent_jobs,
        created_at=p.created_at,
        is_linked=is_linked,
    )


@router.post("/devices/{device_id}/link-code", response_model=LinkCodeRegenerateResponse)
async def regenerate_link_code(
    device_id: str,
    request: Request,
    db: Database = Depends(get_db),
    settings: BackendSettings = Depends(get_settings),
    account: AccountRecord = Depends(require_provider_account),
    _csrf: None = Depends(verify_csrf_token),
) -> LinkCodeRegenerateResponse:
    async with db.session_factory() as session:
        result = await session.execute(
            select(ProviderRecord).where(
                ProviderRecord.id == device_id,
                ProviderRecord.account_id == account.id,
            )
        )
        p = result.scalar_one_or_none()
        if p is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Device not found")

        # Only allow while unlinked
        if p.token_hash or (p.hardware_json and p.hardware_json != "{}"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Device is already linked.",
            )

        # Invalidate old unexpired codes
        old_codes = await session.execute(
            select(LinkCodeRecord).where(
                LinkCodeRecord.provider_id == device_id,
                LinkCodeRecord.used_at.is_(None),
            )
        )
        for c in old_codes.scalars():
            c.used_at = datetime.now(timezone.utc)

        one_time_code = generate_one_time_code()
        code_digest = hash_token(one_time_code)
        expires_at = datetime.now(timezone.utc) + timedelta(minutes=15)
        link_rec = LinkCodeRecord(
            code_hash=code_digest,
            provider_id=device_id,
            expires_at=expires_at,
        )
        session.add(link_rec)
        await session.commit()

    server_url = _get_public_server_url(request, settings)
    base_dir = Path(__file__).resolve().parent.parent.parent
    os_target = p.os_target or "linux"
    if os_target == "windows":
        sha = _compute_script_sha256(base_dir / "agent" / "installers" / "install.ps1")
        cmd = f"irm {server_url}/install/windows.ps1 | iex; p2p-agent setup; p2p-agent link --server {server_url} --code {one_time_code}; p2p-agent run"
    else:
        sha = _compute_script_sha256(base_dir / "agent" / "installers" / "install.sh")
        cmd = f"bash <(curl -sSf {server_url}/install/linux.sh) && p2p-agent setup && p2p-agent link --server {server_url} --code {one_time_code} && p2p-agent run"

    return LinkCodeRegenerateResponse(
        one_time_code=one_time_code,
        code_expires_at=expires_at,
        install_command=cmd,
        install_script_sha256=sha,
        server_url=server_url,
    )


@router.patch("/devices/{device_id}/limits")
async def update_device_limits(
    device_id: str,
    body: UpdateLimitsRequest,
    db: Database = Depends(get_db),
    account: AccountRecord = Depends(require_provider_account),
    _csrf: None = Depends(verify_csrf_token),
) -> dict[str, str]:
    async with db.session_factory() as session:
        result = await session.execute(
            select(ProviderRecord).where(
                ProviderRecord.id == device_id,
                ProviderRecord.account_id == account.id,
            )
        )
        p = result.scalar_one_or_none()
        if p is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Device not found")

        current = (
            CapacityLimits.model_validate_json(p.limits_json)
            if (p.limits_json and p.limits_json != "{}")
            else CapacityLimits()
        )
        updated = current.model_copy(
            update={k: v for k, v in body.model_dump().items() if v is not None}
        )
        p.limits_json = updated.model_dump_json()
        await session.commit()

    return {"status": "updated"}


@router.post("/devices/{device_id}/pause")
async def pause_device(
    device_id: str,
    request: Request,
    db: Database = Depends(get_db),
    account: AccountRecord = Depends(require_provider_account),
    _csrf: None = Depends(verify_csrf_token),
) -> dict[str, bool]:
    async with db.session_factory() as session:
        result = await session.execute(
            select(ProviderRecord).where(
                ProviderRecord.id == device_id,
                ProviderRecord.account_id == account.id,
            )
        )
        p = result.scalar_one_or_none()
        if p is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Device not found")

    coordinator: Coordinator = request.app.state.coordinator
    await coordinator.set_provider_paused(device_id, True, reason="provider_self_pause")
    return {"paused": True}


@router.post("/devices/{device_id}/resume")
async def resume_device(
    device_id: str,
    request: Request,
    db: Database = Depends(get_db),
    account: AccountRecord = Depends(require_provider_account),
    _csrf: None = Depends(verify_csrf_token),
) -> dict[str, bool]:
    async with db.session_factory() as session:
        result = await session.execute(
            select(ProviderRecord).where(
                ProviderRecord.id == device_id,
                ProviderRecord.account_id == account.id,
            )
        )
        p = result.scalar_one_or_none()
        if p is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Device not found")

    coordinator: Coordinator = request.app.state.coordinator
    await coordinator.set_provider_paused(device_id, False, reason="provider_self_resume")
    return {"paused": False}


@router.delete("/devices/{device_id}")
async def delete_device(
    device_id: str,
    db: Database = Depends(get_db),
    account: AccountRecord = Depends(require_provider_account),
    _csrf: None = Depends(verify_csrf_token),
) -> dict[str, str]:
    async with db.session_factory() as session:
        result = await session.execute(
            select(ProviderRecord).where(
                ProviderRecord.id == device_id,
                ProviderRecord.account_id == account.id,
            )
        )
        p = result.scalar_one_or_none()
        if p is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Device not found")

        await session.delete(p)
        await session.commit()
    return {"status": "deleted"}
