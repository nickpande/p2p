from __future__ import annotations

from typing import Any

from sqlalchemy import select

from backend.config import BackendSettings
from backend.db import Database, JobRecord, ProviderRecord
from shared.protocol import JobStatus


async def build_phase1_report(db: Database, settings: BackendSettings) -> dict[str, Any]:
    """Compute Phase 1 cost, speed, reliability, and exit-gate comparison."""
    async with db.session_factory() as session:
        jobs = (await session.execute(select(JobRecord))).scalars().all()
        providers = (await session.execute(select(ProviderRecord))).scalars().all()

    total_jobs = len(jobs)
    completed = [j for j in jobs if j.status == JobStatus.COMPLETED.value]
    failed = [j for j in jobs if j.status == JobStatus.FAILED.value]
    retried = [j for j in jobs if j.retries > 0]

    total_prompt_tokens = sum(j.prompt_tokens for j in completed)
    total_completion_tokens = sum(j.completion_tokens for j in completed)
    total_tokens = total_prompt_tokens + total_completion_tokens

    ttft_values = [j.ttft_ms for j in completed if j.ttft_ms is not None]
    tps_values = [j.tokens_per_sec for j in completed if j.tokens_per_sec is not None]
    lat_values = [j.total_ms for j in completed if j.total_ms is not None]

    avg_ttft_ms = round(sum(ttft_values) / len(ttft_values), 2) if ttft_values else 0.0
    avg_tps = round(sum(tps_values) / len(tps_values), 2) if tps_values else 0.0
    avg_total_ms = round(sum(lat_values) / len(lat_values), 2) if lat_values else 0.0

    total_est_cost = sum(j.estimated_cost_usd for j in completed)
    total_billed = sum(j.billed_usd for j in completed)

    if total_tokens > 0:
        effective_price_per_1m = (total_billed / total_tokens) * 1_000_000.0
        effective_cost_per_1m = (total_est_cost / total_tokens) * 1_000_000.0
    else:
        effective_price_per_1m = settings.platform_price_per_1m_usd
        effective_cost_per_1m = settings.estimated_provider_cost_per_1m_usd

    baseline = settings.commercial_baseline_per_1m_usd
    savings_pct = ((baseline - effective_price_per_1m) / baseline) * 100.0 if baseline > 0 else 0.0

    failure_rate_pct = (len(failed) / total_jobs * 100.0) if total_jobs > 0 else 0.0
    retry_rate_pct = (len(retried) / total_jobs * 100.0) if total_jobs > 0 else 0.0

    per_provider: list[dict[str, Any]] = []
    for p in providers:
        p_jobs = [j for j in jobs if j.provider_id == p.id]
        p_completed = [j for j in p_jobs if j.status == JobStatus.COMPLETED.value]
        p_failed = [j for j in p_jobs if j.status == JobStatus.FAILED.value]
        p_tps = [j.tokens_per_sec for j in p_completed if j.tokens_per_sec is not None]
        p_ttft = [j.ttft_ms for j in p_completed if j.ttft_ms is not None]
        p_tokens = sum(j.prompt_tokens + j.completion_tokens for j in p_completed)
        per_provider.append(
            {
                "provider_id": p.id,
                "name": p.name,
                "region": p.region,
                "online": p.online,
                "paused": p.paused,
                "jobs_completed": len(p_completed),
                "jobs_failed": len(p_failed),
                "total_tokens": p_tokens,
                "avg_tokens_per_sec": round(sum(p_tps) / len(p_tps), 2) if p_tps else 0.0,
                "avg_ttft_ms": round(sum(p_ttft) / len(p_ttft), 2) if p_ttft else 0.0,
            }
        )

    return {
        "phase": 1,
        "providers": {
            "registered": len(providers),
            "online": sum(1 for p in providers if p.online),
            "paused": sum(1 for p in providers if p.paused),
            "target_range": "3-10",
        },
        "jobs": {
            "total": total_jobs,
            "completed": len(completed),
            "failed": len(failed),
            "retried": len(retried),
            "failure_rate_pct": round(failure_rate_pct, 2),
            "retry_rate_pct": round(retry_rate_pct, 2),
        },
        "tokens": {
            "prompt_tokens": total_prompt_tokens,
            "completion_tokens": total_completion_tokens,
            "total_tokens": total_tokens,
        },
        "performance": {
            "avg_ttft_ms": avg_ttft_ms,
            "avg_tokens_per_sec": avg_tps,
            "avg_total_latency_ms": avg_total_ms,
        },
        "economics": {
            "commercial_baseline_per_1m_usd": round(baseline, 4),
            "effective_price_per_1m_usd": round(effective_price_per_1m, 4),
            "estimated_provider_cost_per_1m_usd": round(effective_cost_per_1m, 4),
            "total_billed_usd": round(total_billed, 6),
            "total_estimated_cost_usd": round(total_est_cost, 6),
            "savings_vs_baseline_pct": round(savings_pct, 2),
        },
        "exit_gate": {
            "target_savings_pct": 30.0,
            "beats_baseline_by_30_pct": savings_pct >= 30.0 and len(completed) > 0,
        },
        "per_provider": per_provider,
    }
