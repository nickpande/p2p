from __future__ import annotations

import json
import os
from pathlib import Path

from pydantic import BaseModel, Field

from shared.protocol import CapacityLimits, HardwareSpec


def get_agent_home() -> Path:
    custom = os.environ.get("P2P_AGENT_HOME")
    if custom:
        return Path(custom).expanduser()
    return Path.home() / ".p2p-ai-agent"


class AgentConfig(BaseModel):
    server_url: str = "http://127.0.0.1:8000"
    provider_id: str | None = None
    provider_name: str | None = None
    agent_token: str | None = None
    heartbeat_interval_s: int = 3
    paused: bool = False
    limits: CapacityLimits = Field(default_factory=CapacityLimits)
    hardware: HardwareSpec | None = None
    vetted_models_dir: str = ""
    runner_image: str = "p2p-ai-runner:phase1"
    runner_backend: str = "simulated"
    container_engine: str = ""

    @property
    def is_linked(self) -> bool:
        return bool(self.provider_id and self.agent_token)


def config_path(agent_home: Path | None = None) -> Path:
    home = agent_home or get_agent_home()
    return home / "config.json"


def load_config(agent_home: Path | None = None) -> AgentConfig:
    path = config_path(agent_home)
    if not path.exists():
        return AgentConfig()
    data = json.loads(path.read_text(encoding="utf-8"))
    return AgentConfig.model_validate(data)


def save_config(cfg: AgentConfig, agent_home: Path | None = None) -> Path:
    path = config_path(agent_home)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(".json.tmp")
    tmp_path.write_text(cfg.model_dump_json(indent=2), encoding="utf-8")
    tmp_path.replace(path)
    return path
