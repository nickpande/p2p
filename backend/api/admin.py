from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import desc, select

from backend.api.auth import generate_one_time_code, get_db, get_settings, hash_token, require_admin
from backend.config import BackendSettings
from backend.coordinator.engine import Coordinator
from backend.db import AccountRecord, Database, JobRecord, LinkCodeRecord, ProviderRecord
from backend.metrics.reporter import build_phase1_report


router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_admin)])


class CreateProviderRequest(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    region: str = Field(default="ap-south", max_length=64)
    contact: str = Field(default="", max_length=128)
    notes: str = Field(default="", max_length=500)


class LinkCodeIssueResponse(BaseModel):
    provider_id: str
    one_time_code: str
    expires_at: str


def _get_coordinator(request: Request) -> Coordinator:
    return request.app.state.coordinator


async def _issue_code(db: Database, provider_id: str, ttl_minutes: int = 15) -> LinkCodeIssueResponse:
    raw_code = generate_one_time_code()
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=ttl_minutes)
    async with db.session_factory() as session:
        session.add(
            LinkCodeRecord(
                code_hash=hash_token(raw_code),
                provider_id=provider_id,
                expires_at=expires_at,
            )
        )
        await session.commit()
    return LinkCodeIssueResponse(
        provider_id=provider_id,
        one_time_code=raw_code,
        expires_at=expires_at.isoformat(),
    )


@router.post("/providers", status_code=status.HTTP_201_CREATED)
async def create_provider(
    body: CreateProviderRequest,
    db: Database = Depends(get_db),
) -> dict[str, Any]:
    """Manually onboard a Phase 1 Provider and generate a one-time linking code."""
    provider_id = f"prov_{uuid4().hex[:10]}"
    async with db.session_factory() as session:
        session.add(
            ProviderRecord(
                id=provider_id,
                name=body.name,
                region=body.region,
                contact=body.contact,
                notes=body.notes,
            )
        )
        await session.commit()

    code_info = await _issue_code(db, provider_id)
    return {
        "provider_id": provider_id,
        "name": body.name,
        "region": body.region,
        "one_time_code": code_info.one_time_code,
        "code_expires_at": code_info.expires_at,
    }


@router.post("/providers/{provider_id}/link-code")
async def issue_link_code(
    provider_id: str,
    db: Database = Depends(get_db),
) -> LinkCodeIssueResponse:
    async with db.session_factory() as session:
        prov = await session.get(ProviderRecord, provider_id)
        if prov is None:
            raise HTTPException(status_code=404, detail="Provider not found")
    return await _issue_code(db, provider_id)


def _serialize_provider(row: ProviderRecord, live_state: dict[str, Any] | None = None) -> dict[str, Any]:
    online = live_state["online"] if live_state is not None else row.online
    paused = live_state["paused"] if live_state is not None else row.paused
    agent_version = live_state.get("agent_version") if live_state is not None else row.agent_version
    tps = live_state.get("benchmark_tps", 0.0) if live_state is not None else 0.0
    active_jobs = 1 if (live_state and live_state.get("active_job_id")) else 0

    hw = None
    if live_state is not None and live_state.get("hardware"):
        hw = live_state["hardware"]
    elif row.hardware_json and row.hardware_json != "{}" and row.hardware_json != "null":
        try:
            parsed = json.loads(row.hardware_json)
            if parsed and isinstance(parsed, dict) and len(parsed) > 0:
                hw = parsed
        except Exception:
            hw = None

    limits = None
    if live_state is not None and live_state.get("limits"):
        limits = live_state["limits"]
    elif row.limits_json and row.limits_json != "{}" and row.limits_json != "null":
        try:
            parsed_limits = json.loads(row.limits_json)
            if parsed_limits and isinstance(parsed_limits, dict) and len(parsed_limits) > 0:
                limits = parsed_limits
        except Exception:
            limits = None

    return {
        "id": row.id,
        "provider_id": row.id,
        "account_id": row.account_id,
        "name": row.name,
        "os_target": row.os_target,
        "region": row.region,
        "contact": row.contact,
        "notes": row.notes,
        "online": online,
        "paused": paused,
        "agent_version": agent_version,
        "benchmark_tps": tps,
        "active_jobs": active_jobs,
        "last_heartbeat_at": row.last_heartbeat_at.isoformat() if row.last_heartbeat_at else None,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "hardware": hw,
        "limits": limits,
    }


def _serialize_job(j: JobRecord) -> dict[str, Any]:
    return {
        "id": j.id,
        "model": j.model,
        "status": j.status,
        "provider_id": j.provider_id,
        "attempts": j.attempts,
        "retries": j.retries,
        "tokens": j.prompt_tokens + j.completion_tokens,
        "prompt_tokens": j.prompt_tokens,
        "completion_tokens": j.completion_tokens,
        "ttft_ms": j.ttft_ms,
        "tokens_per_sec": j.tokens_per_sec,
        "duration_ms": j.total_ms,
        "created_at": j.created_at.isoformat() if j.created_at else None,
        "completed_at": j.completed_at.isoformat() if j.completed_at else None,
    }


@router.get("/providers")
async def list_providers(
    request: Request,
    db: Database = Depends(get_db),
) -> dict[str, Any]:
    coordinator = _get_coordinator(request)
    live = coordinator.get_live_states()

    async with db.session_factory() as session:
        result = await session.execute(select(ProviderRecord).order_by(desc(ProviderRecord.created_at)))
        rows = result.scalars().all()

    return {"providers": [_serialize_provider(r, live.get(r.id)) for r in rows]}


@router.get("/providers/{provider_id}")
async def get_provider(
    provider_id: str,
    request: Request,
    db: Database = Depends(get_db),
) -> dict[str, Any]:
    coordinator = _get_coordinator(request)
    live = coordinator.get_live_states()

    async with db.session_factory() as session:
        row = await session.get(ProviderRecord, provider_id)
        if row is None:
            raise HTTPException(status_code=404, detail="Provider not found")

        job_result = await session.execute(
            select(JobRecord)
            .where(JobRecord.provider_id == provider_id)
            .order_by(desc(JobRecord.created_at))
            .limit(10)
        )
        job_rows = job_result.scalars().all()

    detail = _serialize_provider(row, live.get(row.id))
    detail["recent_jobs"] = [_serialize_job(j) for j in job_rows]
    return detail


@router.post("/providers/{provider_id}/pause")
async def pause_provider(
    provider_id: str,
    request: Request,
) -> dict[str, Any]:
    coordinator = _get_coordinator(request)
    found = await coordinator.set_provider_paused(provider_id, True, reason="admin_pause")
    if not found:
        raise HTTPException(status_code=404, detail="Provider not found")
    return {"provider_id": provider_id, "paused": True}


@router.post("/providers/{provider_id}/resume")
async def resume_provider(
    provider_id: str,
    request: Request,
) -> dict[str, Any]:
    coordinator = _get_coordinator(request)
    found = await coordinator.set_provider_paused(provider_id, False, reason="admin_resume")
    if not found:
        raise HTTPException(status_code=404, detail="Provider not found")
    return {"provider_id": provider_id, "paused": False}


@router.get("/jobs")
async def list_jobs(
    limit: int = 50,
    provider_id: str | None = None,
    db: Database = Depends(get_db),
) -> dict[str, Any]:
    stmt = select(JobRecord)
    if provider_id:
        stmt = stmt.where(JobRecord.provider_id == provider_id)
    stmt = stmt.order_by(desc(JobRecord.created_at)).limit(min(max(1, limit), 200))
    async with db.session_factory() as session:
        rows = (await session.execute(stmt)).scalars().all()
    return {"jobs": [_serialize_job(j) for j in rows]}


@router.get("/metrics/phase1-report")
async def get_phase1_report(
    db: Database = Depends(get_db),
    settings: BackendSettings = Depends(get_settings),
) -> dict[str, Any]:
    return await build_phase1_report(db, settings)


# Provider Account Approval Endpoints (when P2P_REQUIRE_PROVIDER_APPROVAL is enabled)
@router.get("/accounts/pending")
async def list_pending_accounts(
    db: Database = Depends(get_db),
) -> dict[str, Any]:
    async with db.session_factory() as session:
        res = await session.execute(
            select(AccountRecord)
            .where(AccountRecord.status == "pending")
            .order_by(desc(AccountRecord.created_at))
        )
        accounts = res.scalars().all()
    return {
        "accounts": [
            {
                "id": a.id,
                "email": a.email,
                "status": a.status,
                "created_at": a.created_at.isoformat() if a.created_at else None,
            }
            for a in accounts
        ]
    }


@router.post("/accounts/{account_id}/approve")
async def approve_account(
    account_id: str,
    db: Database = Depends(get_db),
) -> dict[str, str]:
    async with db.session_factory() as session:
        account = await session.get(AccountRecord, account_id)
        if account is None:
            raise HTTPException(status_code=404, detail="Account not found")
        account.status = "active"
        await session.commit()
    return {"status": "approved"}


@router.post("/accounts/{account_id}/reject")
async def reject_account(
    account_id: str,
    db: Database = Depends(get_db),
) -> dict[str, str]:
    async with db.session_factory() as session:
        account = await session.get(AccountRecord, account_id)
        if account is None:
            raise HTTPException(status_code=404, detail="Account not found")
        account.status = "rejected"
        await session.commit()
    return {"status": "rejected"}
