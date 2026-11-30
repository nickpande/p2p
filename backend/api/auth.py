from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
import hashlib
import re
import secrets
import time
from typing import Annotated

import bcrypt
from fastapi import Cookie, Depends, Header, HTTPException, Request, Response, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import delete, select

from backend.config import BackendSettings
from backend.db import AccountRecord, Database, ProviderRecord, SessionRecord


SESSION_COOKIE_NAME = "p2p_session"
CSRF_HEADER_NAME = "x-csrf-token"


# In-memory sliding window rate limiter
_rate_limits: dict[str, list[float]] = defaultdict(list)


def check_rate_limit(key: str, max_requests: int = 15, window_s: int = 60) -> None:
    now = time.monotonic()
    timestamps = _rate_limits[key]
    # Prune old timestamps
    cutoff = now - window_s
    _rate_limits[key] = [t for t in timestamps if t > cutoff]
    if len(_rate_limits[key]) >= max_requests:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many requests. Please wait before trying again.",
        )
    _rate_limits[key].append(now)


def hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def generate_one_time_code() -> str:
    # Readable 8-char uppercase code (e.g. A1B2C3D4)
    return secrets.token_hex(4).upper()


def generate_agent_token() -> str:
    return f"p2p_agt_{secrets.token_urlsafe(32)}"


def hash_password(password: str) -> str:
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8"), hashed_password.encode("utf-8"))
    except Exception:
        return False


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


# Provider session authentication
async def get_current_session_and_account(
    request: Request,
    db: Database = Depends(get_db),
) -> tuple[SessionRecord, AccountRecord]:
    session_id = request.cookies.get(SESSION_COOKIE_NAME)
    if not session_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")

    now = datetime.now(timezone.utc)
    async with db.session_factory() as session:
        result = await session.execute(
            select(SessionRecord).where(SessionRecord.id == session_id)
        )
        session_rec = result.scalar_one_or_none()
        if session_rec is None:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid session")

        expires_at = session_rec.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)

        if expires_at < now:
            await session.delete(session_rec)
            await session.commit()
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired")

        account = await session.get(AccountRecord, session_rec.account_id)
        if account is None or account.status == "rejected":
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Account unavailable")

        return session_rec, account


async def require_provider_account(
    session_and_account: tuple[SessionRecord, AccountRecord] = Depends(get_current_session_and_account),
) -> AccountRecord:
    _, account = session_and_account
    if account.status == "pending":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account pending operator approval.",
        )
    return account


async def verify_csrf_token(
    request: Request,
    session_and_account: tuple[SessionRecord, AccountRecord] = Depends(get_current_session_and_account),
) -> None:
    # State-changing methods require CSRF token matching session
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        session_rec, _ = session_and_account
        csrf_header = request.headers.get(CSRF_HEADER_NAME)
        if not csrf_header or not secrets.compare_digest(csrf_header, session_rec.csrf_token):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Invalid or missing CSRF token",
            )
