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
from agent.src.config import AgentConfig, get_agent_home, load_config, save_config
from agent.src.doctor import run_doctor
from agent.src.hardware_detect import detect_hardware
from agent.src.model_runner import (
    check_runner_image_exists,
    detect_container_engine,
    download_model,
    pull_or_build_runner_image,
)
from agent.src.tunnel import AgentTunnel
from backend.catalog.models import PHASE1_MODELS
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
        "runner_backend": cfg.runner_backend,
        "container_engine": cfg.container_engine,
        "vetted_models_dir": cfg.vetted_models_dir,
        "runner_image": cfg.runner_image,
    }
    print(json.dumps(data, indent=2))
    return 0


def cmd_setup(args: argparse.Namespace) -> int:
    """All-in-one automated setup: detect engine, pull image, download models."""
    agent_home = Path(args.home) if args.home else None
    cfg = load_config(agent_home)

    print("=" * 60)
    print("  P2P AI Provider — Automated Setup")
    print("=" * 60)

    # Step 1: Detect container engine
    print("\n🔍 Step 1/4: Detecting container engine...")
    engine = detect_container_engine()
    if engine:
        print(f"   ✅ Found: {engine}")
        cfg.container_engine = engine
        cfg.runner_backend = "docker"
    else:
        print("   ⚠️  No container engine found (Docker/Podman)")
        print("   Will use simulated runner (install Docker or Podman for real inference)")
        cfg.runner_backend = "simulated"
        cfg.container_engine = ""

    # Step 2: Pull/build runner image
    if engine:
        print(f"\n🐳 Step 2/4: Setting up runner image...")
        image_tag = cfg.runner_image or "p2p-ai-runner:phase1"
        if check_runner_image_exists(engine, image_tag):
            print(f"   ✅ Runner image already available: {image_tag}")
        else:
            if pull_or_build_runner_image(engine, image_tag):
                cfg.runner_image = image_tag
            else:
                print("   ⚠️  Could not pull/build runner image.")
                print("   Falling back to simulated runner.")
                cfg.runner_backend = "simulated"
    else:
        print("\n⏭️  Step 2/4: Skipping runner image (no container engine)")

    # Step 3: Set up models directory
    print(f"\n📁 Step 3/4: Setting up models directory...")
    if not cfg.vetted_models_dir:
        home = agent_home or get_agent_home()
        models_dir = home / "models"
        cfg.vetted_models_dir = str(models_dir)
    models_dir = Path(cfg.vetted_models_dir)
    models_dir.mkdir(parents=True, exist_ok=True)
    print(f"   Models dir: {models_dir}")

    # Step 4: Download default model (smallest one)
    model_id = args.model or "llama-3.2-3b-instruct-q4"
    print(f"\n📥 Step 4/4: Downloading model: {model_id}")
    try:
        model_path = download_model(model_id, models_dir, progress=True)
        print(f"   ✅ Model ready: {model_path.name}")
    except Exception as exc:
        print(f"   ⚠️  Download failed: {exc}")
        print("   You can retry later with: p2p-agent download-model --model <MODEL_ID>")

    # Save config
    save_config(cfg, agent_home)

    print("\n" + "=" * 60)
    print("  ✅ Setup Complete!")
    print("=" * 60)
    print(f"\n  Container engine: {engine or 'none (simulated mode)'}")
    print(f"  Runner backend:   {cfg.runner_backend}")
    print(f"  Models directory: {cfg.vetted_models_dir}")
    if cfg.is_linked:
        runner_flag = f"--runner {cfg.runner_backend}" if cfg.runner_backend != "simulated" else ""
        print(f"\n  Start serving with:")
        print(f"    p2p-agent run {runner_flag}".rstrip())
    else:
        print(f"\n  Next: Link your device:")
        print(f"    p2p-agent link --server <PLATFORM_URL> --code <ONE_TIME_CODE>")
        print(f"  Then start serving:")
        print(f"    p2p-agent run --runner {cfg.runner_backend}")
    print()
    return 0


def cmd_download_model(args: argparse.Namespace) -> int:
    """Download a specific model by ID."""
    agent_home = Path(args.home) if args.home else None
    cfg = load_config(agent_home)

    model_id = args.model
    if model_id not in PHASE1_MODELS:
        print(f"Unknown model: {model_id}", file=sys.stderr)
        print("Available models:", file=sys.stderr)
        for mid, spec in PHASE1_MODELS.items():
            print(f"  {mid}: {spec.display_name} (~{spec.file_size_mb} MB)", file=sys.stderr)
        return 1

    if not cfg.vetted_models_dir:
        home = agent_home or get_agent_home()
        models_dir = home / "models"
        cfg.vetted_models_dir = str(models_dir)
        save_config(cfg, agent_home)

    models_dir = Path(cfg.vetted_models_dir)
    try:
        download_model(model_id, models_dir, progress=True)
        print(f"\n✅ Model {model_id} is ready.")
        return 0
    except Exception as exc:
        print(f"\n❌ Download failed: {exc}", file=sys.stderr)
        return 1


def cmd_list_models(args: argparse.Namespace) -> int:
    """List all available models in the catalog."""
    agent_home = Path(args.home) if args.home else None
    cfg = load_config(agent_home)
    models_dir = Path(cfg.vetted_models_dir) if cfg.vetted_models_dir else None

    print("\nAvailable Models:")
    print("-" * 70)
    for mid, spec in PHASE1_MODELS.items():
        downloaded = "✅" if (models_dir and (models_dir / f"{mid}.gguf").exists()) else "⬜"
        ram_info = f"RAM≥{spec.min_ram_mb}MB"
        vram_info = f"VRAM≥{spec.min_vram_mb}MB" if spec.min_vram_mb > 0 else "CPU OK"
        print(f"  {downloaded} {mid}")
        print(f"     {spec.display_name} | {ram_info} | {vram_info} | ~{spec.file_size_mb} MB")
    print("-" * 70)
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    agent_home = Path(args.home) if args.home else None

    # Auto-detect runner if not explicitly specified
    runner_backend = args.runner
    if runner_backend == "auto":
        cfg = load_config(agent_home)
        if cfg.runner_backend and cfg.runner_backend != "simulated":
            runner_backend = cfg.runner_backend
        elif detect_container_engine():
            runner_backend = "docker"
        else:
            runner_backend = "simulated"
        print(f"Auto-detected runner: {runner_backend}")

    tunnel = AgentTunnel(
        agent_home=agent_home,
        runner_backend=runner_backend,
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

    # Setup command — all-in-one automated setup
    p_setup = sub.add_parser("setup", help="All-in-one automated setup: detect engine, pull image, download models")
    p_setup.add_argument(
        "--model",
        default="llama-3.2-3b-instruct-q4",
        help="Model to download during setup (default: llama-3.2-3b-instruct-q4)",
    )

    # Download model command
    p_dl = sub.add_parser("download-model", help="Download a specific model by ID")
    p_dl.add_argument("--model", required=True, help="Model ID to download")

    # List models command
    sub.add_parser("models", help="List all available models and their download status")

    p_run = sub.add_parser("run", help="Connect outbound to the platform Relay and serve jobs")
    p_run.add_argument(
        "--runner",
        choices=["auto", "simulated", "docker", "subprocess"],
        default="auto",
        help="Runner backend (default: auto-detect)",
    )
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
    if args.command == "setup":
        return cmd_setup(args)
    if args.command == "download-model":
        return cmd_download_model(args)
    if args.command == "models":
        return cmd_list_models(args)
    if args.command == "run":
        return cmd_run(args)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
