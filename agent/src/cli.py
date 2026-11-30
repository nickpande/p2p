from __future__ import annotations

import argparse
import asyncio
from dataclasses import asdict
import json
from pathlib import Path
import signal
import sys

import httpx

from agent.src.benchmark import run_benchmark
from agent.src.config import AgentConfig, load_config, save_config
from agent.src.doctor import run_doctor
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


def cmd_doctor(args: argparse.Namespace) -> int:
    server_url = args.server.rstrip("/") if args.server else None
    report = run_doctor(server_url)

    if args.json:
        data = {
            "os_name": report.os_name,
            "arch": report.arch,
            "all_passed": report.all_passed,
            "checks": [asdict(c) for c in report.checks],
            "recommended_models": report.recommended_models,
        }
        print(json.dumps(data, indent=2))
        return 0 if report.all_passed else 1

    print("\n--- P2P Agent System Doctor ---")
    for c in report.checks:
        mark = "✓" if c.passed else "✗"
        status_text = "PASS" if c.passed else "FAIL"
        print(f"[{mark}] {c.name:<25} : {c.details}")
        if not c.passed and c.remedy:
            print(f"    ↳ Action required: {c.remedy}")

    print("\nSupported Model Tiers on this Machine:")
    for m in report.recommended_models:
        print(f"  • {m}")

    print("--------------------------------")
    return 0 if report.all_passed else 1


def cmd_scan(args: argparse.Namespace) -> int:
    hw = detect_hardware(args.server.rstrip("/") if args.server else None)
    hw.benchmark_tps = run_benchmark(hw)
    print(hw.model_dump_json(indent=2))
    return 0


def cmd_limits(args: argparse.Namespace) -> int:
    agent_home = Path(args.home) if args.home else None
    cfg = load_config(agent_home)

    changed = False
    new_limits = cfg.limits.model_copy()
    if args.cpu_pct is not None:
        new_limits.cpu_pct = args.cpu_pct
        changed = True
    if args.gpu_pct is not None:
        new_limits.gpu_pct = args.gpu_pct
        changed = True
    if args.vram_mb is not None:
        new_limits.vram_mb = args.vram_mb
        changed = True
    if args.ram_mb is not None:
        new_limits.ram_mb = args.ram_mb
        changed = True
    if args.bandwidth_mbps is not None:
        new_limits.bandwidth_mbps = args.bandwidth_mbps
        changed = True

    if changed:
        cfg.limits = new_limits
        save_config(cfg, agent_home)
    print(cfg.limits.model_dump_json(indent=2))
    return 0


def cmd_pause(args: argparse.Namespace, paused: bool) -> int:
    agent_home = Path(args.home) if args.home else None
    cfg = load_config(agent_home)
    cfg.paused = paused
    save_config(cfg, agent_home)
    print(json.dumps({"paused": paused, "provider_id": cfg.provider_id}))
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    agent_home = Path(args.home) if args.home else None
    cfg = load_config(agent_home)
    data = {
        "provider_id": cfg.provider_id,
        "provider_name": cfg.provider_name,
        "server_url": cfg.server_url,
        "paused": cfg.paused,
        "limits": cfg.limits.model_dump(),
        "hardware": cfg.hardware.model_dump() if cfg.hardware else None,
    }
    print(json.dumps(data, indent=2))
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    agent_home = Path(args.home) if args.home else None
    tunnel = AgentTunnel(
        agent_home=agent_home,
        runner_backend=args.runner,
        token_delay_s=args.token_delay,
    )

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    def _sig_handler() -> None:
        tunnel.stop()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, _sig_handler)
        except (NotImplementedError, RuntimeError):
            pass

    try:
        loop.run_until_complete(tunnel.run_forever())
    finally:
        loop.close()
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="p2p-agent", description="P2P AI Compute Platform Provider Agent")
    parser.add_argument("--home", help="Custom agent configuration directory path")

    sub = parser.add_subparsers(dest="command", required=True)

    p_link = sub.add_parser("link", help="Link this Agent using a one-time code")
    p_link.add_argument("--server", required=True, help="Platform base URL, e.g. http://127.0.0.1:8000")
    p_link.add_argument("--code", required=True, help="One-time linking code issued on the platform")

    p_doc = sub.add_parser("doctor", help="Inspect system, memory, GPU, and connectivity requirements")
    p_doc.add_argument("--server", help="Optional platform URL for connectivity check")
    p_doc.add_argument("--json", action="store_true", help="Output doctor report as JSON")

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
    if args.command == "doctor":
        return cmd_doctor(args)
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
