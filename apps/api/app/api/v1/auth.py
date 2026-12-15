from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.deps import client_ip, get_current_user, rate_limit
from app.core.errors import AppError
from app.db.session import get_db
from app.models.auth import User
from app.schemas.auth import AuthResponse, LoginRequest, RegisterRequest, UserProfile
from app.services.auth_service import AuthService

router = APIRouter(prefix="/auth", tags=["auth"])

ACCESS_COOKIE = "xmetai_access_token"
REFRESH_COOKIE = "xmetai_refresh_token"


def _set_auth_cookies(
    response: Response,
    access_token: str,
    access_max_age: int,
    refresh_token: str,
    settings: Settings,
) -> None:
    response.set_cookie(
        key=ACCESS_COOKIE,
        value=access_token,
        max_age=access_max_age,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,  # type: ignore[arg-type]
        path="/",
    )
    response.set_cookie(
        key=REFRESH_COOKIE,
        value=refresh_token,
        max_age=settings.jwt_refresh_expire_days * 86400,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,  # type: ignore[arg-type]
        path="/api/v1/auth",
    )


def _to_profile(user: User) -> UserProfile:
    return UserProfile(
        id=user.id,
        email=user.email,
        phone=user.phone,
        display_name=user.display_name,
        role=user.role,
        status=user.status,
        created_at=user.created_at,
    )


@router.post(
    "/register",
    response_model=AuthResponse,
    status_code=201,
    dependencies=[Depends(rate_limit("auth_register", guest_limit=10, user_limit=10, window_seconds=900))],
)
async def register(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthResponse:
    service = AuthService(db, settings)
    user, access_token, expires_in, raw_refresh = await service.register_account(
        phone=payload.phone,
        email=payload.email,
        password=payload.password,
        display_name=payload.display_name,
        user_agent=request.headers.get("User-Agent"),
        ip_address=client_ip(request),
    )
    _set_auth_cookies(response, access_token, expires_in, raw_refresh, settings)
    return AuthResponse(user=_to_profile(user), access_token=access_token, expires_in=expires_in)


@router.post(
    "/login",
    response_model=AuthResponse,
    dependencies=[Depends(rate_limit("auth_login", guest_limit=15, user_limit=15, window_seconds=900))],
)
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthResponse:
    service = AuthService(db, settings)
    user, access_token, expires_in, raw_refresh = await service.login_account(
        account=payload.account or "",
        password=payload.password,
        user_agent=request.headers.get("User-Agent"),
        ip_address=client_ip(request),
    )
    _set_auth_cookies(response, access_token, expires_in, raw_refresh, settings)
    return AuthResponse(user=_to_profile(user), access_token=access_token, expires_in=expires_in)


@router.post("/refresh", response_model=AuthResponse)
async def refresh(
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthResponse:
    raw_refresh = request.cookies.get(REFRESH_COOKIE)
    if not raw_refresh:
        raise AppError("MISSING_REFRESH_TOKEN", "缺少刷新凭证，请重新登录", status_code=401)
    service = AuthService(db, settings)
    user, access_token, expires_in, new_refresh = await service.rotate_refresh_token(
        raw_refresh_token=raw_refresh,
        user_agent=request.headers.get("User-Agent"),
        ip_address=client_ip(request),
    )
    _set_auth_cookies(response, access_token, expires_in, new_refresh, settings)
    return AuthResponse(user=_to_profile(user), access_token=access_token, expires_in=expires_in)


@router.post("/logout")
async def logout(
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> dict[str, bool]:
    service = AuthService(db)
    await service.revoke_refresh_token(request.cookies.get(REFRESH_COOKIE))
    response.delete_cookie(ACCESS_COOKIE, path="/")
    response.delete_cookie(REFRESH_COOKIE, path="/api/v1/auth")
    return {"ok": True}


@router.get("/me", response_model=UserProfile)
async def me(user: User = Depends(get_current_user)) -> UserProfile:
    return _to_profile(user)
