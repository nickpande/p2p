from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any

from fastapi import WebSocket


@dataclass
class AgentConnection:
    provider_id: str
    websocket: WebSocket
    send_lock: asyncio.Lock = field(default_factory=asyncio.Lock)


class RelayHub:
    """Manages outbound WebSocket connections from Provider Agents."""

    def __init__(self) -> None:
        self._connections: dict[str, AgentConnection] = {}
        self._lock = asyncio.Lock()

    async def register(self, provider_id: str, websocket: WebSocket) -> AgentConnection:
        async with self._lock:
            existing = self._connections.get(provider_id)
            if existing is not None:
                try:
                    await existing.websocket.close(code=1000, reason="superseded")
                except Exception:
                    pass
            conn = AgentConnection(provider_id=provider_id, websocket=websocket)
            self._connections[provider_id] = conn
            return conn

    async def unregister(self, provider_id: str, conn: AgentConnection | None = None) -> None:
        async with self._lock:
            current = self._connections.get(provider_id)
            if current is None:
                return
            if conn is None or current is conn:
                self._connections.pop(provider_id, None)

    def is_connected(self, provider_id: str) -> bool:
        return provider_id in self._connections

    def connected_ids(self) -> list[str]:
        return list(self._connections.keys())

    async def send_json(self, provider_id: str, payload: dict[str, Any]) -> bool:
        conn = self._connections.get(provider_id)
        if conn is None:
            return False
        async with conn.send_lock:
            try:
                await conn.websocket.send_json(payload)
                return True
            except Exception:
                await self.unregister(provider_id, conn)
                return False
