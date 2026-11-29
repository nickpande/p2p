from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response, WebSocket, WebSocketDisconnect, status
from sqlalchemy import select

from backend.api.auth import (
    authenticate_agent_token,
    generate_agent_token,
    get_db,
    get_settings,
    hash_token,
)
from backend.config import BackendSettings
from backend.coordinator.engine import Coordinator
from backend.db import Database, LinkCodeRecord, ProviderRecord
from backend.relay.hub import RelayHub
from shared.protocol import (
    HeartbeatMessage,
    JobCompleteMessage,
    JobErrorMessage,
    JobTokenMessage,
    LinkRequest,
    LinkResponse,
    PauseAckMessage,
    parse_ws_payload,
)


router = APIRouter(tags=["agent"])

_SPEEDTEST_PAYLOAD = b"P2P_COMPUTE_SPEEDTEST_" * 16384  # ~352 KB chunk


@router.post("/api/v1/agents/link", response_model=LinkResponse)
async def link_agent(
    body: LinkRequest,
    db: Database = Depends(get_db),
    settings: BackendSettings = Depends(get_settings),
) -> LinkResponse:
    """Exchange a single-use one-time code for a persistent Agent token."""
    code_digest = hash_token(body.one_time_code.strip().upper())
    now = datetime.now(timezone.utc)

    async with db.session_factory() as session:
        link_rec = await session.get(LinkCodeRecord, code_digest)
        if link_rec is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invalid one-time code")
        if link_rec.used_at is not None:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="One-time code already used")

        expires_at = link_rec.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if expires_at < now:
            raise HTTPException(status_code=status.HTTP_410_GONE, detail="One-time code expired")

        provider = await session.get(ProviderRecord, link_rec.provider_id)
        if provider is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Provider not found")

        # Prevent same physical machine from registering across multiple Provider accounts
        dup_stmt = select(ProviderRecord).where(
            ProviderRecord.hardware_fingerprint == body.hardware.hardware_fingerprint,
            ProviderRecord.id != provider.id,
        )
        duplicate = (await session.execute(dup_stmt)).scalar_one_or_none()
        if duplicate is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Hardware fingerprint already registered to another Provider",
            )

        raw_token = generate_agent_token()
        link_rec.used_at = now
        provider.token_hash = hash_token(raw_token)
        provider.hardware_fingerprint = body.hardware.hardware_fingerprint
        provider.hardware_json = body.hardware.model_dump_json()
        provider.limits_json = body.limits.model_dump_json()
        provider.agent_version = body.agent_version
        await session.commit()

    return LinkResponse(
        provider_id=provider.id,
        provider_name=provider.name,
        agent_token=raw_token,
        min_agent_version=settings.min_agent_version,
        heartbeat_interval_s=settings.heartbeat_interval_s,
    )


@router.get("/api/v1/agents/speedtest/download")
async def speedtest_download() -> Response:
    return Response(content=_SPEEDTEST_PAYLOAD, media_type="application/octet-stream")


@router.post("/api/v1/agents/speedtest/upload")
async def speedtest_upload(request: Request) -> dict[str, int]:
    data = await request.body()
    return {"received_bytes": len(data)}


@router.websocket("/ws/agent")
async def agent_websocket(websocket: WebSocket) -> None:
    auth_header = websocket.headers.get("authorization", "")
    if not auth_header.lower().startswith("bearer "):
        await websocket.close(code=4401, reason="missing_bearer_token")
        return
    raw_token = auth_header.split(" ", 1)[1].strip()

    db: Database = websocket.app.state.db
    relay: RelayHub = websocket.app.state.relay
    coordinator: Coordinator = websocket.app.state.coordinator

    provider = await authenticate_agent_token(db, raw_token)
    if provider is None:
        await websocket.close(code=4401, reason="invalid_agent_token")
        return

    await websocket.accept()
    conn = await relay.register(provider.id, websocket)
    epoch = await coordinator.on_provider_connected(provider)

    try:
        while True:
            raw_msg = await websocket.receive_json()
            msg = parse_ws_payload(raw_msg)
            if isinstance(msg, HeartbeatMessage):
                await coordinator.on_heartbeat(provider.id, epoch, msg)
            elif isinstance(msg, JobTokenMessage):
                await coordinator.on_job_token(provider.id, msg)
            elif isinstance(msg, JobCompleteMessage):
                await coordinator.on_job_complete(provider.id, msg)
            elif isinstance(msg, JobErrorMessage):
                await coordinator.on_job_error(provider.id, msg)
            elif isinstance(msg, PauseAckMessage):
                pass
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        await relay.unregister(provider.id, conn)
        await coordinator.on_provider_disconnected(provider.id, epoch)
