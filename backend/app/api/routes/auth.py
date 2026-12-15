"""Authentication and user session endpoints (FR-M6-07, NFR-S-01)."""

from __future__ import annotations

from datetime import timedelta
from typing import cast

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_app_settings
from app.core.config import Settings
from app.core.exceptions import ForbiddenError, UnauthorizedError, ValidationAppError
from app.core.security import (
    create_token,
    decode_token,
    get_current_user,
    hash_password,
    record_audit_log,
    verify_password,
)
from app.db.session import get_db_session
from app.models.entities import User
from app.schemas.auth import (
    LoginRequest,
    RefreshRequest,
    RegisterRequest,
    TokenResponse,
    UserResponse,
)
from app.schemas.contracts import UserRole

router = APIRouter(prefix="/auth", tags=["Authentication"])


def _to_user_response(user: User) -> UserResponse:
    return UserResponse(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=cast(UserRole, user.role),
        is_active=user.is_active,
        created_at=user.created_at,
    )


def _issue_tokens(user: User, settings: Settings) -> TokenResponse:
    access = create_token(
        user_id=user.id,
        email=user.email,
        role=user.role,
        token_type="access",
        settings=settings,
        expires_delta=timedelta(minutes=settings.access_token_expire_minutes),
    )
    refresh = create_token(
        user_id=user.id,
        email=user.email,
        role=user.role,
        token_type="refresh",
        settings=settings,
        expires_delta=timedelta(days=settings.refresh_token_expire_days),
    )
    return TokenResponse(
        access_token=access,
        refresh_token=refresh,
        expires_in_seconds=settings.access_token_expire_minutes * 60,
        user=_to_user_response(user),
    )


@router.post(
    "/register",
    response_model=TokenResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new platform user",
)
async def register_user(
    payload: RegisterRequest,
    request: Request,
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_db_session),
) -> TokenResponse:
    """Register a user account. First user may register as admin; later admins require admin."""
    email_normalized = payload.email.strip().lower()
    existing = await session.execute(select(User).where(User.email == email_normalized))
    if existing.scalar_one_or_none() is not None:
        raise ValidationAppError("An account with this email already exists.")

    total_users = (await session.execute(select(func.count(User.id)))).scalar_one()
    if payload.role == "admin" and total_users > 0:
        raise ForbiddenError("Admin accounts cannot be self-registered after initial bootstrap.")

    user = User(
        email=email_normalized,
        hashed_password=hash_password(payload.password),
        full_name=payload.full_name.strip(),
        role=payload.role,
        is_active=True,
    )
    session.add(user)
    await session.flush()
    await record_audit_log(
        session,
        action="user.registered",
        resource_type="user",
        resource_id=user.id,
        user_id=user.id,
        details={"role": user.role},
        request=request,
    )
    await session.commit()
    await session.refresh(user)
    return _issue_tokens(user, settings)


@router.post(
    "/login",
    response_model=TokenResponse,
    summary="Authenticate with email and password",
)
async def login(
    payload: LoginRequest,
    request: Request,
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_db_session),
) -> TokenResponse:
    """Validate credentials and issue JWT access and refresh tokens."""
    email_normalized = payload.email.strip().lower()
    res = await session.execute(select(User).where(User.email == email_normalized))
    user = res.scalar_one_or_none()
    if user is None or not verify_password(payload.password, user.hashed_password):
        raise UnauthorizedError("Invalid email or password.")
    if not user.is_active:
        raise ForbiddenError("User account is disabled.")

    await record_audit_log(
        session,
        action="user.login",
        resource_type="user",
        resource_id=user.id,
        user_id=user.id,
        request=request,
    )
    await session.commit()
    return _issue_tokens(user, settings)


@router.post(
    "/refresh",
    response_model=TokenResponse,
    summary="Exchange a refresh token for a fresh token pair",
)
async def refresh_tokens(
    payload: RefreshRequest,
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_db_session),
) -> TokenResponse:
    """Validate refresh token and issue updated access/refresh tokens."""
    claims = decode_token(payload.refresh_token, settings, expected_type="refresh")
    user_id = str(claims["sub"])
    res = await session.execute(select(User).where(User.id == user_id))
    user = res.scalar_one_or_none()
    if user is None or not user.is_active:
        raise UnauthorizedError("User account not found or inactive.")
    return _issue_tokens(user, settings)


@router.get(
    "/me",
    response_model=UserResponse,
    summary="Return the currently authenticated user profile",
)
async def get_me(current_user: User = Depends(get_current_user)) -> UserResponse:
    """Return authenticated user details."""
    return _to_user_response(current_user)
