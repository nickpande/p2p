from __future__ import annotations

import hashlib
import secrets
from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy import select

from backend.config import BackendSettings
from backend.db import Database, ProviderRecord


def hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def generate_one_time_code() -> str:
    # Readable 8-char uppercase code (e.g. A1B2C3D4)
    return secrets.token_hex(4).upper()


def generate_agent_token() -> str:
    return f"p2p_agt_{secrets.token_urlsafe(32)}"


def get_settings(request: Request) -> BackendSettings:
    return request.app.state.settings


def get_db(request: Request) -> Database:
    return request.app.state.db


async def require_admin(
    x_admin_secret: Annotated[str | None, Header()] = None,
    settings: BackendSettings = Depends(get_settings),
) -> None:
    if not x_admin_secret or not secrets.compare_digest(x_admin_secret, settings.admin_secret):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing admin secret",
        )


async def require_user_api_key(
    authorization: Annotated[str | None, Header()] = None,
    settings: BackendSettings = Depends(get_settings),
) -> str:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing Bearer API key",
        )
    token = authorization.split(" ", 1)[1].strip()
    if token not in settings.api_keys:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid API key",
        )
    return token


async def authenticate_agent_token(db: Database, raw_token: str) -> ProviderRecord | None:
    token_digest = hash_token(raw_token)
    async with db.session_factory() as session:
        result = await session.execute(
            select(ProviderRecord).where(ProviderRecord.token_hash == token_digest)
        )
        return result.scalar_one_or_none()
