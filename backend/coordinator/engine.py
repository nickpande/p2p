from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, AsyncIterator
from uuid import uuid4

from sqlalchemy import select

from backend.catalog.models import ModelSpec, estimate_prompt_tokens, provider_fits_model
from backend.config import BackendSettings
from backend.db import Database, JobRecord, ProviderRecord
from backend.relay.hub import RelayHub
from shared.protocol import (
    CapacityLimits,
    ChatMessage,
    ControlCommand,
    HardwareSpec,
    HeartbeatMessage,
    JobCancel,
    JobCompleteMessage,
    JobDispatch,
    JobErrorMessage,
    JobStatus,
    JobTokenMessage,
)


def _parse_semver(version: str | None) -> tuple[int, ...]:
    if not version:
        return (0,)
    parts: list[int] = []
    for piece in version.split("."):
        digits = "".join(ch for ch in piece if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts) or (0,)


@dataclass
class LiveProviderState:
    provider_id: str
    name: str
    region: str
    hardware: HardwareSpec
    limits: CapacityLimits
    agent_version: str
    connection_epoch: int
    paused: bool = False
    online: bool = True
    last_heartbeat_mono: float = field(default_factory=time.monotonic)
    ram_free_mb: int = 0
    vram_free_mb: int = 0
    cpu_used_pct: float = 0.0
    gpu_used_pct: float = 0.0
    benchmark_tps: float = 0.0
    active_job_id: str | None = None


@dataclass
class JobStreamEvent:
    kind: str  # "token" | "done" | "error" | "reconnecting"
    token: str = ""
    completion: JobCompleteMessage | None = None
    error: str = ""


@dataclass
class AttemptState:
    attempt: int
    provider_id: str
    connection_epoch: int
    done_event: asyncio.Event = field(default_factory=asyncio.Event)
    last_activity_mono: float = field(default_factory=time.monotonic)
    outcome: str | None = None  # "complete" | "retry" | "fatal"
    error_reason: str = ""
    completion: JobCompleteMessage | None = None


@dataclass
class ActiveJob:
    job_id: str
    model_spec: ModelSpec
    messages: list[ChatMessage]
    max_tokens: int
    temperature: float
    stream: bool
    prompt_tokens_est: int
    event_queue: asyncio.Queue[JobStreamEvent] = field(default_factory=asyncio.Queue)
    attempts: int = 0
    retries: int = 0
    excluded_sessions: set[tuple[str, int]] = field(default_factory=set)
    current_attempt: AttemptState | None = None
    served_provider_id: str | None = None
    served_provider_name: str | None = None
    accumulated_text: str = ""
    emitted_tokens: int = 0
    created_mono: float = field(default_factory=time.monotonic)
    task: asyncio.Task[None] | None = None


class Coordinator:
    """Matches incoming inference jobs to eligible Providers with queue + retry-on-drop."""

    def __init__(self, db: Database, relay: RelayHub, settings: BackendSettings) -> None:
        self.db = db
        self.relay = relay
        self.settings = settings
        self._providers: dict[str, LiveProviderState] = {}
        self._jobs: dict[str, ActiveJob] = {}
        self._state_changed = asyncio.Condition()
        self._epoch_counter = 0

    async def on_provider_connected(self, provider: ProviderRecord) -> int:
        hardware = HardwareSpec.model_validate_json(provider.hardware_json)
        limits = (
            CapacityLimits.model_validate_json(provider.limits_json)
            if provider.limits_json and provider.limits_json != "{}"
            else CapacityLimits()
        )
        async with self._state_changed:
            self._epoch_counter += 1
            epoch = self._epoch_counter
            self._providers[provider.id] = LiveProviderState(
                provider_id=provider.id,
                name=provider.name,
                region=provider.region,
                hardware=hardware,
                limits=limits,
                agent_version=provider.agent_version or "0.0.0",
                connection_epoch=epoch,
                paused=provider.paused,
                online=True,
                last_heartbeat_mono=time.monotonic(),
                ram_free_mb=hardware.ram_free_mb,
                vram_free_mb=hardware.vram_free_mb,
                benchmark_tps=hardware.benchmark_tps,
            )
            self._state_changed.notify_all()

        async with self.db.session_factory() as session:
            db_prov = await session.get(ProviderRecord, provider.id)
            if db_prov is not None:
                db_prov.online = True
                db_prov.last_heartbeat_at = datetime.now(timezone.utc)
                await session.commit()
        return epoch

    async def on_provider_disconnected(self, provider_id: str, epoch: int) -> None:
        affected_job: ActiveJob | None = None
        async with self._state_changed:
            state = self._providers.get(provider_id)
            if state is not None and state.connection_epoch == epoch:
                state.online = False
                if state.active_job_id:
                    affected_job = self._jobs.get(state.active_job_id)
                state.active_job_id = None
                self._state_changed.notify_all()

        async with self.db.session_factory() as session:
            db_prov = await session.get(ProviderRecord, provider_id)
            if db_prov is not None:
                db_prov.online = False
                await session.commit()

        if affected_job and affected_job.current_attempt:
            att = affected_job.current_attempt
            if att.provider_id == provider_id and att.connection_epoch == epoch and not att.done_event.is_set():
                att.outcome = "retry"
                att.error_reason = "provider_disconnected"
                att.done_event.set()

    async def on_heartbeat(self, provider_id: str, epoch: int, hb: HeartbeatMessage) -> None:
        paused_job: ActiveJob | None = None
        async with self._state_changed:
            state = self._providers.get(provider_id)
            if state is None or state.connection_epoch != epoch:
                return
            state.online = True
            state.last_heartbeat_mono = time.monotonic()
            state.paused = hb.paused
            state.agent_version = hb.agent_version
            state.cpu_used_pct = hb.cpu_used_pct
            state.gpu_used_pct = hb.gpu_used_pct
            state.ram_free_mb = hb.ram_free_mb
            state.vram_free_mb = hb.vram_free_mb
            state.limits = hb.limits
            if hb.benchmark_tps > 0:
                state.benchmark_tps = hb.benchmark_tps
            if hb.paused and state.active_job_id:
                paused_job = self._jobs.get(state.active_job_id)
            self._state_changed.notify_all()

        async with self.db.session_factory() as session:
            db_prov = await session.get(ProviderRecord, provider_id)
            if db_prov is not None:
                db_prov.online = True
                db_prov.paused = hb.paused
                db_prov.agent_version = hb.agent_version
                db_prov.limits_json = hb.limits.model_dump_json()
                db_prov.last_heartbeat_at = datetime.now(timezone.utc)
                await session.commit()

        if paused_job and paused_job.current_attempt:
            att = paused_job.current_attempt
            if att.provider_id == provider_id and not att.done_event.is_set():
                att.outcome = "retry"
                att.error_reason = "provider_paused"
                att.done_event.set()

    async def set_provider_paused(self, provider_id: str, paused: bool, reason: str = "operator") -> bool:
        affected_job: ActiveJob | None = None
        async with self._state_changed:
            state = self._providers.get(provider_id)
            if state is not None:
                state.paused = paused
                if paused and state.active_job_id:
                    affected_job = self._jobs.get(state.active_job_id)
                    state.active_job_id = None
                self._state_changed.notify_all()

        async with self.db.session_factory() as session:
            db_prov = await session.get(ProviderRecord, provider_id)
            if db_prov is None:
                return False
            db_prov.paused = paused
            await session.commit()

        cmd = ControlCommand(type="pause" if paused else "resume", reason=reason)
        await self.relay.send_json(provider_id, cmd.model_dump())

        if paused and affected_job and affected_job.current_attempt:
            att = affected_job.current_attempt
            if att.provider_id == provider_id and not att.done_event.is_set():
                att.outcome = "retry"
                att.error_reason = "provider_paused"
                att.done_event.set()

        return True

    async def on_job_token(self, provider_id: str, msg: JobTokenMessage) -> None:
        job = self._jobs.get(msg.job_id)
        if job is None or job.current_attempt is None:
            return
        att = job.current_attempt
        if att.provider_id != provider_id or att.attempt != msg.attempt or att.done_event.is_set():
            return
        att.last_activity_mono = time.monotonic()
        job.accumulated_text += msg.token
        job.emitted_tokens += 1
        await job.event_queue.put(JobStreamEvent(kind="token", token=msg.token))

    async def on_job_complete(self, provider_id: str, msg: JobCompleteMessage) -> None:
        job = self._jobs.get(msg.job_id)
        if job is None or job.current_attempt is None:
            return
        att = job.current_attempt
        if att.provider_id != provider_id or att.attempt != msg.attempt or att.done_event.is_set():
            return
        att.last_activity_mono = time.monotonic()
        att.outcome = "complete"
        att.completion = msg
        att.done_event.set()

    async def on_job_error(self, provider_id: str, msg: JobErrorMessage) -> None:
        job = self._jobs.get(msg.job_id)
        if job is None or job.current_attempt is None:
            return
        att = job.current_attempt
        if att.provider_id != provider_id or att.attempt != msg.attempt or att.done_event.is_set():
            return
        att.outcome = "retry" if msg.retryable else "fatal"
        att.error_reason = msg.error
        att.done_event.set()

    def _is_provider_eligible(
        self,
        state: LiveProviderState,
        model_spec: ModelSpec,
        excluded_sessions: set[tuple[str, int]],
    ) -> bool:
        if not state.online or state.paused:
            return False
        if not self.relay.is_connected(state.provider_id):
            return False
        if (state.provider_id, state.connection_epoch) in excluded_sessions:
            return False
        if state.active_job_id is not None:
            return False
        if (time.monotonic() - state.last_heartbeat_mono) > self.settings.heartbeat_timeout_s:
            return False
        if _parse_semver(state.agent_version) < _parse_semver(self.settings.min_agent_version):
            return False
        return provider_fits_model(
            model_spec,
            state.hardware,
            state.limits,
            ram_free_mb=state.ram_free_mb,
            vram_free_mb=state.vram_free_mb,
        )

    def _pick_best_provider_locked(
        self,
        model_spec: ModelSpec,
        excluded_sessions: set[tuple[str, int]],
    ) -> LiveProviderState | None:
        candidates = [
            s
            for s in self._providers.values()
            if self._is_provider_eligible(s, model_spec, excluded_sessions)
        ]
        if not candidates:
            return None
        # Phase 1 ranking: measured benchmark speed descending, then free RAM
        candidates.sort(key=lambda s: (s.benchmark_tps, s.ram_free_mb), reverse=True)
        return candidates[0]

    async def _acquire_provider(
        self,
        job: ActiveJob,
        deadline_mono: float,
    ) -> LiveProviderState | None:
        async with self._state_changed:
            while True:
                chosen = self._pick_best_provider_locked(job.model_spec, job.excluded_sessions)
                if chosen is not None:
                    chosen.active_job_id = job.job_id
                    return chosen
                remaining = deadline_mono - time.monotonic()
                if remaining <= 0:
                    return None
                try:
                    await asyncio.wait_for(self._state_changed.wait(), timeout=min(remaining, 1.0))
                except asyncio.TimeoutError:
                    if time.monotonic() >= deadline_mono:
                        return None

    async def _release_provider(self, provider_id: str, job_id: str) -> None:
        async with self._state_changed:
            state = self._providers.get(provider_id)
            if state is not None and state.active_job_id == job_id:
                state.active_job_id = None
                self._state_changed.notify_all()

    async def submit_job(
        self,
        model_spec: ModelSpec,
        messages: list[ChatMessage],
        max_tokens: int,
        temperature: float,
        stream: bool,
    ) -> ActiveJob:
        job_id = f"job_{uuid4().hex[:12]}"
        prompt_tokens_est = estimate_prompt_tokens(messages)
        job = ActiveJob(
            job_id=job_id,
            model_spec=model_spec,
            messages=messages,
            max_tokens=max_tokens,
            temperature=temperature,
            stream=stream,
            prompt_tokens_est=prompt_tokens_est,
        )
        self._jobs[job_id] = job

        async with self.db.session_factory() as session:
            session.add(
                JobRecord(
                    id=job_id,
                    model=model_spec.id,
                    status=JobStatus.QUEUED.value,
                    prompt_tokens=prompt_tokens_est,
                )
            )
            await session.commit()

        job.task = asyncio.create_task(self._run_job_lifecycle(job))
        return job

    def _build_dispatch_messages(self, job: ActiveJob) -> list[ChatMessage]:
        if not job.accumulated_text:
            return job.messages
        # Continuation prompt for mid-stream failover without losing delivered tokens
        return [
            *job.messages,
            ChatMessage(role="assistant", content=job.accumulated_text),
            ChatMessage(
                role="user",
                content="Continue directly from the end of your previous partial answer without repeating it.",
            ),
        ]

    async def _run_job_lifecycle(self, job: ActiveJob) -> None:
        queue_deadline = time.monotonic() + self.settings.queue_wait_timeout_s
        last_error = "no_eligible_provider_available"

        try:
            while job.attempts < self.settings.max_job_attempts:
                provider = await self._acquire_provider(job, queue_deadline)
                if provider is None:
                    break

                job.attempts += 1
                if job.attempts > 1:
                    job.retries += 1

                att = AttemptState(
                    attempt=job.attempts,
                    provider_id=provider.provider_id,
                    connection_epoch=provider.connection_epoch,
                )
                job.current_attempt = att

                async with self.db.session_factory() as session:
                    rec = await session.get(JobRecord, job.job_id)
                    if rec is not None:
                        rec.status = JobStatus.DISPATCHED.value
                        rec.provider_id = provider.provider_id
                        rec.attempts = job.attempts
                        rec.retries = job.retries
                        await session.commit()

                dispatch_msgs = self._build_dispatch_messages(job)
                remaining_tokens = max(1, job.max_tokens - job.emitted_tokens)
                payload = JobDispatch(
                    job_id=job.job_id,
                    attempt=att.attempt,
                    model=job.model_spec.id,
                    messages=dispatch_msgs,
                    max_tokens=remaining_tokens,
                    temperature=job.temperature,
                    stream=job.stream,
                    max_context_tokens=job.model_spec.max_context_tokens,
                )

                sent = await self.relay.send_json(provider.provider_id, payload.model_dump())
                if not sent:
                    job.excluded_sessions.add((provider.provider_id, provider.connection_epoch))
                    await self._release_provider(provider.provider_id, job.job_id)
                    last_error = "relay_send_failed"
                    continue

                # Wait for completion or stall timeout
                while not att.done_event.is_set():
                    idle_for = time.monotonic() - att.last_activity_mono
                    wait_for = max(0.05, self.settings.stall_timeout_s - idle_for)
                    try:
                        await asyncio.wait_for(att.done_event.wait(), timeout=wait_for)
                    except asyncio.TimeoutError:
                        if (time.monotonic() - att.last_activity_mono) >= self.settings.stall_timeout_s:
                            att.outcome = "retry"
                            att.error_reason = "provider_stalled_timeout"
                            await self.relay.send_json(
                                provider.provider_id,
                                JobCancel(job_id=job.job_id, reason="stall_timeout").model_dump(),
                            )
                            att.done_event.set()
                            break

                await self._release_provider(provider.provider_id, job.job_id)

                if att.outcome == "complete" and att.completion is not None:
                    comp = att.completion
                    job.served_provider_id = provider.provider_id
                    job.served_provider_name = provider.name
                    total_completion_tokens = max(comp.completion_tokens, job.emitted_tokens)
                    total_ms = (time.monotonic() - job.created_mono) * 1000.0
                    total_tokens = comp.prompt_tokens + total_completion_tokens
                    est_cost = (total_tokens / 1_000_000.0) * self.settings.estimated_provider_cost_per_1m_usd
                    billed = (total_tokens / 1_000_000.0) * job.model_spec.price_per_1m_usd

                    async with self.db.session_factory() as session:
                        rec = await session.get(JobRecord, job.job_id)
                        if rec is not None:
                            rec.status = JobStatus.COMPLETED.value
                            rec.provider_id = provider.provider_id
                            rec.attempts = job.attempts
                            rec.retries = job.retries
                            rec.prompt_tokens = comp.prompt_tokens
                            rec.completion_tokens = total_completion_tokens
                            rec.ttft_ms = comp.ttft_ms
                            rec.total_ms = total_ms
                            rec.tokens_per_sec = comp.tokens_per_sec
                            rec.estimated_cost_usd = est_cost
                            rec.billed_usd = billed
                            rec.completed_at = datetime.now(timezone.utc)
                            await session.commit()

                    await job.event_queue.put(JobStreamEvent(kind="done", completion=comp))
                    return

                last_error = att.error_reason or "attempt_failed"
                # If error was due to provider being paused, don't permanently exclude this session:
                # the provider may resume shortly and handle the job on the next attempt.
                if att.error_reason != "agent_paused" and att.error_reason != "provider_paused":
                    job.excluded_sessions.add((provider.provider_id, provider.connection_epoch))
                if att.outcome == "fatal":
                    break

            # All attempts exhausted or queue wait timed out
            async with self.db.session_factory() as session:
                rec = await session.get(JobRecord, job.job_id)
                if rec is not None:
                    rec.status = JobStatus.FAILED.value
                    rec.attempts = job.attempts
                    rec.retries = job.retries
                    rec.failure_reason = last_error
                    rec.completed_at = datetime.now(timezone.utc)
                    await session.commit()

            await job.event_queue.put(JobStreamEvent(kind="error", error=last_error))
        except Exception as exc:
            async with self.db.session_factory() as session:
                rec = await session.get(JobRecord, job.job_id)
                if rec is not None:
                    rec.status = JobStatus.FAILED.value
                    rec.failure_reason = str(exc)
                    rec.completed_at = datetime.now(timezone.utc)
                    await session.commit()
            await job.event_queue.put(JobStreamEvent(kind="error", error=str(exc)))

    async def wait_for_completion(self, job: ActiveJob) -> tuple[str, JobCompleteMessage]:
        """Collect all streamed tokens for a non-streaming caller."""
        while True:
            ev = await job.event_queue.get()
            if ev.kind == "token":
                continue
            if ev.kind == "done" and ev.completion is not None:
                return job.accumulated_text, ev.completion
            if ev.kind == "error":
                raise RuntimeError(ev.error or "job_failed")

    async def stream_events(self, job: ActiveJob) -> AsyncIterator[JobStreamEvent]:
        while True:
            ev = await job.event_queue.get()
            yield ev
            if ev.kind in ("done", "error"):
                break

    def get_live_states(self) -> dict[str, dict[str, Any]]:
        now = time.monotonic()
        out: dict[str, dict[str, Any]] = {}
        for pid, s in self._providers.items():
            out[pid] = {
                "provider_id": pid,
                "name": s.name,
                "region": s.region,
                "online": s.online and self.relay.is_connected(pid),
                "paused": s.paused,
                "agent_version": s.agent_version,
                "active_job_id": s.active_job_id,
                "heartbeat_age_s": round(now - s.last_heartbeat_mono, 2),
                "cpu_used_pct": s.cpu_used_pct,
                "gpu_used_pct": s.gpu_used_pct,
                "ram_free_mb": s.ram_free_mb,
                "vram_free_mb": s.vram_free_mb,
                "benchmark_tps": s.benchmark_tps,
                "limits": s.limits.model_dump(),
                "hardware": s.hardware.model_dump(),
            }
        return out
