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
from backend.db import Database, JobRecord, LinkCodeRecord, ProviderRecord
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


def _safe_json_obj(raw: str | None) -> dict[str, Any] | None:
    if not raw or raw == "{}":
        return None
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) and parsed else None
    except Exception:
        return None


def _serialize_provider(r: ProviderRecord, live_info: dict[str, Any] | None) -> dict[str, Any]:
    hardware = live_info["hardware"] if live_info else _safe_json_obj(r.hardware_json)
    limits = live_info["limits"] if live_info else _safe_json_obj(r.limits_json)
    benchmark_tps = (
        live_info["benchmark_tps"]
        if live_info
        else float((hardware or {}).get("benchmark_tps", 0.0))
    )
    return {
        "provider_id": r.id,
        "name": r.name,
        "region": r.region,
        "linked": r.token_hash is not None,
        "online": live_info["online"] if live_info else False,
        "paused": live_info["paused"] if live_info else r.paused,
        "agent_version": live_info["agent_version"] if live_info else r.agent_version,
        "active_job_id": live_info["active_job_id"] if live_info else None,
        "benchmark_tps": benchmark_tps,
        "hardware": hardware,
        "limits": limits,
        "last_heartbeat_at": r.last_heartbeat_at.isoformat() if r.last_heartbeat_at else None,
        "created_at": r.created_at.isoformat() if r.created_at else None,
    }


def _serialize_job(j: JobRecord) -> dict[str, Any]:
    return {
        "job_id": j.id,
        "model": j.model,
        "status": j.status,
        "provider_id": j.provider_id,
        "attempts": j.attempts,
        "retries": j.retries,
        "prompt_tokens": j.prompt_tokens,
        "completion_tokens": j.completion_tokens,
        "ttft_ms": j.ttft_ms,
        "total_ms": j.total_ms,
        "tokens_per_sec": j.tokens_per_sec,
        "billed_usd": j.billed_usd,
        "estimated_cost_usd": j.estimated_cost_usd,
        "failure_reason": j.failure_reason,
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
        rows = (await session.execute(select(ProviderRecord).order_by(ProviderRecord.created_at))).scalars().all()

    items = [_serialize_provider(r, live.get(r.id)) for r in rows]
    return {"providers": items}


@router.get("/providers/{provider_id}")
async def get_provider_detail(
    provider_id: str,
    request: Request,
    jobs_limit: int = 20,
    db: Database = Depends(get_db),
) -> dict[str, Any]:
    coordinator = _get_coordinator(request)
    live = coordinator.get_live_states()
    async with db.session_factory() as session:
        row = await session.get(ProviderRecord, provider_id)
        if row is None:
            raise HTTPException(status_code=404, detail="Provider not found")
        job_rows = (
            await session.execute(
                select(JobRecord)
                .where(JobRecord.provider_id == provider_id)
                .order_by(desc(JobRecord.created_at))
                .limit(min(max(1, jobs_limit), 100))
            )
        ).scalars().all()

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
