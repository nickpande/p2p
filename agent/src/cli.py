from __future__ import annotations

import argparse
import asyncio
import json
import signal
import sys
from pathlib import Path

import httpx

from agent.src.benchmark import run_benchmark
from agent.src.config import AgentConfig, load_config, save_config
from agent.src.hardware_detect import detect_hardware
from agent.src.tunnel import AgentTunnel
from shared.protocol import AGENT_PROTOCOL_VERSION, CapacityLimits, LinkRequest, LinkResponse


def cmd_link(args: argparse.Namespace) -> int:
    agent_home = Path(args.home) if args.home else None
    cfg = load_config(agent_home)
    cfg.server_url = args.server.rstrip("/")

    hw = detect_hardware(cfg.server_url)
    hw.benchmark_tps = run_benchmark(hw)
    cfg.hardware = hw

    req = LinkRequest(
        one_time_code=args.code.strip().upper(),
        agent_version=AGENT_PROTOCOL_VERSION,
        hardware=hw,
        limits=cfg.limits,
    )
    with httpx.Client(timeout=10.0) as client:
        resp = client.post(f"{cfg.server_url}/api/v1/agents/link", json=req.model_dump())
        if resp.status_code >= 400:
            print(f"Link failed ({resp.status_code}): {resp.text}", file=sys.stderr)
            return 1
        data = LinkResponse.model_validate(resp.json())

    cfg.provider_id = data.provider_id
    cfg.provider_name = data.provider_name
    cfg.agent_token = data.agent_token
    cfg.heartbeat_interval_s = data.heartbeat_interval_s
    path = save_config(cfg, agent_home)

    print(
        json.dumps(
            {
                "linked": True,
                "provider_id": cfg.provider_id,
                "provider_name": cfg.provider_name,
                "config_path": str(path),
                "benchmark_tps": hw.benchmark_tps,
            },
            indent=2,
        )
    )
    return 0


def cmd_scan(args: argparse.Namespace) -> int:
    agent_home = Path(args.home) if args.home else None
    cfg = load_config(agent_home)
    server = args.server.rstrip("/") if args.server else cfg.server_url
    hw = detect_hardware(server)
    hw.benchmark_tps = run_benchmark(hw)
    cfg.hardware = hw
    save_config(cfg, agent_home)
    print(hw.model_dump_json(indent=2))
    return 0


def cmd_limits(args: argparse.Namespace) -> int:
    agent_home = Path(args.home) if args.home else None
    cfg = load_config(agent_home)
    limits = cfg.limits.model_copy()

    if args.cpu_pct is not None:
        limits.cpu_pct = args.cpu_pct
    if args.gpu_pct is not None:
        limits.gpu_pct = args.gpu_pct
    if args.vram_mb is not None:
        limits.vram_mb = args.vram_mb
    if args.ram_mb is not None:
        limits.ram_mb = args.ram_mb
    if args.bandwidth_mbps is not None:
        limits.bandwidth_mbps = args.bandwidth_mbps

    # Validate bounds via Pydantic
    cfg.limits = CapacityLimits.model_validate(limits.model_dump())
    save_config(cfg, agent_home)
    print(cfg.limits.model_dump_json(indent=2))
    return 0


def cmd_pause(args: argparse.Namespace, paused: bool) -> int:
    agent_home = Path(args.home) if args.home else None
    cfg = load_config(agent_home)
    cfg.paused = paused
    save_config(cfg, agent_home)
    print(json.dumps({"paused": cfg.paused, "provider_id": cfg.provider_id}))
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    agent_home = Path(args.home) if args.home else None
    cfg: AgentConfig = load_config(agent_home)
    print(
        json.dumps(
            {
                "linked": cfg.is_linked,
                "provider_id": cfg.provider_id,
                "provider_name": cfg.provider_name,
                "server_url": cfg.server_url,
                "paused": cfg.paused,
                "limits": cfg.limits.model_dump(),
                "hardware": cfg.hardware.model_dump() if cfg.hardware else None,
            },
            indent=2,
        )
    )
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    agent_home = Path(args.home) if args.home else None
    tunnel = AgentTunnel(
        agent_home=agent_home,
        runner_backend=args.runner,
        token_delay_s=args.token_delay,
    )

    async def _runner() -> None:
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                loop.add_signal_handler(sig, tunnel.stop)
            except NotImplementedError:
                pass
        await tunnel.run_forever()

    asyncio.run(_runner())
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="p2p-agent", description="P2P AI Compute Provider Agent (Phase 1)")
    parser.add_argument("--home", help="Override agent config directory (default ~/.p2p-ai-agent)")
    sub = parser.add_subparsers(dest="command", required=True)

    p_link = sub.add_parser("link", help="Link this Agent using a one-time code")
    p_link.add_argument("--server", required=True, help="Platform base URL, e.g. http://127.0.0.1:8000")
    p_link.add_argument("--code", required=True, help="One-time linking code issued on the platform")

    p_scan = sub.add_parser("scan", help="Auto-detect hardware and run short benchmark")
    p_scan.add_argument("--server", help="Optional platform URL for network speedtest")

    p_limits = sub.add_parser("limits", help="Set or show fixed capacity caps")
    p_limits.add_argument("--cpu-pct", type=float)
    p_limits.add_argument("--gpu-pct", type=float)
    p_limits.add_argument("--vram-mb", type=int)
    p_limits.add_argument("--ram-mb", type=int)
    p_limits.add_argument("--bandwidth-mbps", type=float)

    sub.add_parser("pause", help="Instantly pause sharing")
    sub.add_parser("resume", help="Resume sharing")
    sub.add_parser("status", help="Show local Agent status, hardware, and limits")

    p_run = sub.add_parser("run", help="Connect outbound to the platform Relay and serve jobs")
    p_run.add_argument("--runner", choices=["simulated", "docker", "subprocess"], default="simulated")
    p_run.add_argument("--token-delay", type=float, default=0.01)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "link":
        return cmd_link(args)
    if args.command == "scan":
        return cmd_scan(args)
    if args.command == "limits":
        return cmd_limits(args)
    if args.command == "pause":
        return cmd_pause(args, paused=True)
    if args.command == "resume":
        return cmd_pause(args, paused=False)
    if args.command == "status":
        return cmd_status(args)
    if args.command == "run":
        return cmd_run(args)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
