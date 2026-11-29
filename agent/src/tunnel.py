from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import websockets

from agent.src.benchmark import run_benchmark
from agent.src.config import AgentConfig, load_config, save_config
from agent.src.hardware_detect import detect_hardware
from agent.src.model_runner import RunCompletion, SandboxedModelRunner
from agent.src.scheduler import LocalScheduler
from shared.protocol import (
    AGENT_PROTOCOL_VERSION,
    ControlCommand,
    HeartbeatMessage,
    JobCancel,
    JobCompleteMessage,
    JobDispatch,
    JobErrorMessage,
    JobTokenMessage,
    PauseAckMessage,
    parse_ws_payload,
)


def _to_ws_url(server_url: str) -> str:
    clean = server_url.rstrip("/")
    if clean.startswith("https://"):
        return "wss://" + clean[len("https://") :] + "/ws/agent"
    if clean.startswith("http://"):
        return "ws://" + clean[len("http://") :] + "/ws/agent"
    return clean + "/ws/agent"


class AgentTunnel:
    """Maintains an outbound WebSocket connection to the platform Relay."""

    def __init__(
        self,
        agent_home: Path | None = None,
        runner_backend: str = "simulated",
        token_delay_s: float = 0.01,
    ) -> None:
        self.agent_home = agent_home
        self.cfg: AgentConfig = load_config(agent_home)
        if not self.cfg.is_linked:
            raise RuntimeError("Agent is not linked yet. Run 'p2p-agent link' first.")

        if self.cfg.hardware is None:
            hw = detect_hardware(self.cfg.server_url)
            hw.benchmark_tps = run_benchmark(hw)
            self.cfg.hardware = hw
            save_config(self.cfg, agent_home)

        self.scheduler = LocalScheduler(
            limits=self.cfg.limits,
            hardware=self.cfg.hardware,
            paused=self.cfg.paused,
        )
        self.runner = SandboxedModelRunner(
            backend=runner_backend,
            vetted_models_dir=self.cfg.vetted_models_dir,
            runner_image=self.cfg.runner_image,
            token_delay_s=token_delay_s,
        )
        self._stop_event = asyncio.Event()
        self._active_cancel_event: asyncio.Event | None = None
        self._active_job_task: asyncio.Task[None] | None = None
        self._send_lock = asyncio.Lock()

    def stop(self) -> None:
        self._stop_event.set()
        if self._active_cancel_event is not None:
            self._active_cancel_event.set()

    async def _send_json(self, ws: Any, payload: dict[str, Any]) -> None:
        async with self._send_lock:
            await ws.send(json.dumps(payload))

    def _build_heartbeat(self) -> HeartbeatMessage:
        cpu_pct, gpu_pct, ram_free_mb, vram_free_mb = self.scheduler.live_usage()
        assert self.cfg.hardware is not None
        return HeartbeatMessage(
            agent_version=AGENT_PROTOCOL_VERSION,
            paused=self.scheduler.paused,
            cpu_used_pct=cpu_pct,
            gpu_used_pct=gpu_pct,
            ram_free_mb=ram_free_mb,
            vram_free_mb=vram_free_mb,
            active_job_id=self.scheduler.active_job_id,
            limits=self.scheduler.limits,
            benchmark_tps=self.cfg.hardware.benchmark_tps,
        )

    async def _heartbeat_and_config_loop(self, ws: Any) -> None:
        last_hb = 0.0
        while not self._stop_event.is_set():
            # Poll local config changes (e.g. `p2p-agent pause` / `limits`) every 0.3s
            latest = load_config(self.agent_home)
            changed = False
            if latest.paused != self.scheduler.paused:
                self.scheduler.set_paused(latest.paused)
                changed = True
                if latest.paused and self._active_cancel_event is not None:
                    self._active_cancel_event.set()
            if latest.limits != self.scheduler.limits:
                self.scheduler.update_limits(latest.limits)
                changed = True
            self.cfg.paused = latest.paused
            self.cfg.limits = latest.limits

            now = asyncio.get_running_loop().time()
            if changed or (now - last_hb) >= max(1, self.cfg.heartbeat_interval_s):
                await self._send_json(ws, self._build_heartbeat().model_dump())
                last_hb = now

            await asyncio.sleep(0.3)

    async def _execute_job(self, ws: Any, job: JobDispatch) -> None:
        ok, reason = self.scheduler.can_accept_job(job.model)
        if not ok:
            await self._send_json(
                ws,
                JobErrorMessage(
                    job_id=job.job_id,
                    attempt=job.attempt,
                    error=reason,
                    retryable=True,
                ).model_dump(),
            )
            return

        assert self.cfg.hardware is not None
        cancel_ev = asyncio.Event()
        self._active_cancel_event = cancel_ev
        self.scheduler.active_job_id = job.job_id

        try:
            seq = 0
            async for item in self.runner.stream_generate(
                job=job,
                limits=self.scheduler.limits,
                hardware_cores=self.cfg.hardware.cpu_cores,
                cancel_event=cancel_ev,
            ):
                if isinstance(item, RunCompletion):
                    await self._send_json(
                        ws,
                        JobCompleteMessage(
                            job_id=job.job_id,
                            attempt=job.attempt,
                            prompt_tokens=item.prompt_tokens,
                            completion_tokens=item.completion_tokens,
                            ttft_ms=item.ttft_ms,
                            total_ms=item.total_ms,
                            tokens_per_sec=item.tokens_per_sec,
                        ).model_dump(),
                    )
                else:
                    seq += 1
                    await self._send_json(
                        ws,
                        JobTokenMessage(
                            job_id=job.job_id,
                            attempt=job.attempt,
                            token=item,
                            seq=seq,
                        ).model_dump(),
                    )
        except asyncio.CancelledError:
            await self._send_json(
                ws,
                JobErrorMessage(
                    job_id=job.job_id,
                    attempt=job.attempt,
                    error="cancelled_or_paused",
                    retryable=True,
                ).model_dump(),
            )
        except Exception as exc:
            await self._send_json(
                ws,
                JobErrorMessage(
                    job_id=job.job_id,
                    attempt=job.attempt,
                    error=str(exc),
                    retryable=True,
                ).model_dump(),
            )
        finally:
            self.scheduler.active_job_id = None
            self._active_cancel_event = None

    async def _receive_loop(self, ws: Any) -> None:
        async for raw_text in ws:
            if self._stop_event.is_set():
                break
            msg = parse_ws_payload(json.loads(raw_text))
            if isinstance(msg, JobDispatch):
                self._active_job_task = asyncio.create_task(self._execute_job(ws, msg))
            elif isinstance(msg, JobCancel):
                if self.scheduler.active_job_id == msg.job_id and self._active_cancel_event is not None:
                    self._active_cancel_event.set()
            elif isinstance(msg, ControlCommand):
                is_paused = msg.type == "pause"
                self.scheduler.set_paused(is_paused)
                self.cfg.paused = is_paused
                save_config(self.cfg, self.agent_home)
                if is_paused and self._active_cancel_event is not None:
                    self._active_cancel_event.set()
                await self._send_json(ws, PauseAckMessage(paused=is_paused).model_dump())
                await self._send_json(ws, self._build_heartbeat().model_dump())

    async def run_forever(self, max_reconnect_delay_s: float = 10.0) -> None:
        ws_url = _to_ws_url(self.cfg.server_url)
        headers = {"Authorization": f"Bearer {self.cfg.agent_token}"}
        backoff = 0.5

        while not self._stop_event.is_set():
            try:
                async with websockets.connect(ws_url, additional_headers=headers) as ws:
                    backoff = 0.5
                    await self._send_json(ws, self._build_heartbeat().model_dump())
                    hb_task = asyncio.create_task(self._heartbeat_and_config_loop(ws))
                    rx_task = asyncio.create_task(self._receive_loop(ws))
                    done, pending = await asyncio.wait(
                        {hb_task, rx_task},
                        return_when=asyncio.FIRST_COMPLETED,
                    )
                    for task in pending:
                        task.cancel()
                    for task in done:
                        exc = task.exception()
                        if exc and not isinstance(exc, asyncio.CancelledError):
                            raise exc
            except asyncio.CancelledError:
                break
            except Exception:
                if self._stop_event.is_set():
                    break
                await asyncio.sleep(backoff)
                backoff = min(max_reconnect_delay_s, backoff * 2.0)
