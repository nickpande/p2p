from __future__ import annotations

from datetime import datetime, timedelta, timezone
import re
import secrets
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select

from backend.api.auth import (
    CSRF_HEADER_NAME,
    SESSION_COOKIE_NAME,
    check_rate_limit,
    get_current_session_and_account,
    get_db,
    get_settings,
    hash_password,
    hash_token,
    verify_csrf_token,
    verify_password,
)
from backend.config import BackendSettings
from backend.db import AccountRecord, ApiKeyRecord, Database, SessionRecord


router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


class SignupRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class UserResponse(BaseModel):
    id: str
    email: str
    role: str = "provider"
    status: str
    created_at: datetime
    csrf_token: str


def _set_session_cookie(response: Response, session_id: str, lifetime_days: int) -> None:
    max_age = lifetime_days * 86400
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=session_id,
        max_age=max_age,
        httponly=True,
        samesite="lax",
        secure=False,  # Can work on http dev as well as https behind reverse proxy
        path="/",
    )


@router.post("/signup", response_model=UserResponse)
async def signup(
    body: SignupRequest,
    request: Request,
    response: Response,
    db: Database = Depends(get_db),
    settings: BackendSettings = Depends(get_settings),
) -> UserResponse:
    # Rate limit by client IP
    client_ip = request.client.host if request.client else "unknown"
    check_rate_limit(
        f"signup:{client_ip}",
        max_requests=settings.rate_limit_auth_max_requests,
        window_s=settings.rate_limit_auth_window_s,
    )

    clean_email = body.email.strip().lower()
    async with db.session_factory() as session:
        existing = await session.execute(
            select(AccountRecord).where(AccountRecord.email == clean_email)
        )
        if existing.scalar_one_or_none() is not None:
            # Generic message to avoid email enumeration
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Unable to create account. Please check your details or log in.",
            )

        account_role = "operator" if clean_email in settings.operator_emails else "provider"
        account_status = "active" if account_role == "operator" else ("pending" if settings.require_provider_approval else "active")
        account_id = f"acc_{uuid4().hex[:12]}"
        account = AccountRecord(
            id=account_id,
            email=clean_email,
            password_hash=hash_password(body.password),
            role=account_role,
            status=account_status,
        )
        session.add(account)

        # Create session
        if clean_email in settings.operator_emails and account.role != "operator":
            account.role = "operator"
            account.status = "active"

        session_id = f"sess_{uuid4().hex}"
        csrf_token = secrets.token_hex(24)
        expires_at = datetime.now(timezone.utc) + timedelta(days=settings.session_lifetime_days)
        sess = SessionRecord(
            id=session_id,
            account_id=account_id,
            csrf_token=csrf_token,
            expires_at=expires_at,
        )
        session.add(sess)
        await session.commit()

    _set_session_cookie(response, session_id, settings.session_lifetime_days)
    return UserResponse(
        id=account.id,
        email=account.email,
        role=account.role,
        status=account.status,
        created_at=account.created_at,
        csrf_token=csrf_token,
    )


@router.post("/login", response_model=UserResponse)
async def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    db: Database = Depends(get_db),
    settings: BackendSettings = Depends(get_settings),
) -> UserResponse:
    client_ip = request.client.host if request.client else "unknown"
    check_rate_limit(
        f"login:{client_ip}",
        max_requests=settings.rate_limit_auth_max_requests,
        window_s=settings.rate_limit_auth_window_s,
    )

    clean_email = body.email.strip().lower()
    async with db.session_factory() as session:
        res = await session.execute(
            select(AccountRecord).where(AccountRecord.email == clean_email)
        )
        account = res.scalar_one_or_none()
        if account is None or not verify_password(body.password, account.password_hash):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid email or password",
            )

        if account.status == "rejected":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Account has been rejected by administrator",
            )

        if clean_email in settings.operator_emails and account.role != "operator":
            account.role = "operator"
            account.status = "active"

        session_id = f"sess_{uuid4().hex}"
        csrf_token = secrets.token_hex(24)
        expires_at = datetime.now(timezone.utc) + timedelta(days=settings.session_lifetime_days)
        sess = SessionRecord(
            id=session_id,
            account_id=account.id,
            csrf_token=csrf_token,
            expires_at=expires_at,
        )
        session.add(sess)
        await session.commit()

    _set_session_cookie(response, session_id, settings.session_lifetime_days)
    return UserResponse(
        id=account.id,
        email=account.email,
        role=account.role,
        status=account.status,
        created_at=account.created_at,
        csrf_token=csrf_token,
    )


@router.post("/logout")
async def logout(
    response: Response,
    db: Database = Depends(get_db),
    session_and_account: tuple[SessionRecord, AccountRecord] = Depends(get_current_session_and_account),
    _csrf: None = Depends(verify_csrf_token),
) -> dict[str, str]:
    session_rec, _ = session_and_account
    async with db.session_factory() as session:
        s = await session.get(SessionRecord, session_rec.id)
        if s:
            await session.delete(s)
            await session.commit()
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
    return {"status": "logged_out"}


@router.get("/me", response_model=UserResponse)
async def me(
    session_and_account: tuple[SessionRecord, AccountRecord] = Depends(get_current_session_and_account),
) -> UserResponse:
    session_rec, account = session_and_account
    return UserResponse(
        id=account.id,
        email=account.email,
        role=account.role,
        status=account.status,
        created_at=account.created_at,
        csrf_token=session_rec.csrf_token,
    )


class CreateApiKeyRequest(BaseModel):
    name: str = Field(min_length=1, max_length=128)


class ApiKeyItemResponse(BaseModel):
    id: str
    name: str
    key_prefix: str
    last_used_at: datetime | None
    created_at: datetime


class ApiKeyCreateResponse(ApiKeyItemResponse):
    raw_key: str


@router.get("/api-keys", response_model=list[ApiKeyItemResponse])
async def list_api_keys(
    db: Database = Depends(get_db),
    session_and_account: tuple[SessionRecord, AccountRecord] = Depends(get_current_session_and_account),
) -> list[ApiKeyItemResponse]:
    _, account = session_and_account
    async with db.session_factory() as session:
        res = await session.execute(
            select(ApiKeyRecord)
            .where(ApiKeyRecord.account_id == account.id, ApiKeyRecord.revoked_at.is_(None))
            .order_by(ApiKeyRecord.created_at.desc())
        )
        rows = res.scalars().all()
    return [
        ApiKeyItemResponse(
            id=r.id,
            name=r.name,
            key_prefix=r.key_prefix,
            last_used_at=r.last_used_at,
            created_at=r.created_at,
        )
        for r in rows
    ]


@router.post("/api-keys", response_model=ApiKeyCreateResponse)
async def create_api_key(
    body: CreateApiKeyRequest,
    request: Request,
    db: Database = Depends(get_db),
    settings: BackendSettings = Depends(get_settings),
    session_and_account: tuple[SessionRecord, AccountRecord] = Depends(get_current_session_and_account),
    _csrf: None = Depends(verify_csrf_token),
) -> ApiKeyCreateResponse:
    _, account = session_and_account
    check_rate_limit(
        f"apikey:{account.id}",
        max_requests=settings.rate_limit_auth_max_requests,
        window_s=settings.rate_limit_auth_window_s,
    )

    raw_key = f"p2p_{secrets.token_urlsafe(24)}"
    key_id = f"key_{uuid4().hex[:12]}"
    rec = ApiKeyRecord(
        id=key_id,
        account_id=account.id,
        name=body.name.strip(),
        key_hash=hash_token(raw_key),
        key_prefix=raw_key[:10],
    )
    async with db.session_factory() as session:
        session.add(rec)
        await session.commit()
        await session.refresh(rec)

    return ApiKeyCreateResponse(
        id=rec.id,
        name=rec.name,
        key_prefix=rec.key_prefix,
        last_used_at=rec.last_used_at,
        created_at=rec.created_at,
        raw_key=raw_key,
    )


@router.delete("/api-keys/{key_id}")
async def revoke_api_key(
    key_id: str,
    db: Database = Depends(get_db),
    session_and_account: tuple[SessionRecord, AccountRecord] = Depends(get_current_session_and_account),
    _csrf: None = Depends(verify_csrf_token),
) -> dict[str, str]:
    _, account = session_and_account
    async with db.session_factory() as session:
        res = await session.execute(
            select(ApiKeyRecord).where(
                ApiKeyRecord.id == key_id,
                ApiKeyRecord.account_id == account.id,
                ApiKeyRecord.revoked_at.is_(None),
            )
        )
        rec = res.scalar_one_or_none()
        if rec is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="API key not found")
        rec.revoked_at = datetime.now(timezone.utc)
        await session.commit()
    return {"status": "revoked"}
