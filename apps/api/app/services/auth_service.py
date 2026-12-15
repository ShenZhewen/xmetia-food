from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.core.security import (
    create_access_token,
    generate_refresh_token,
    hash_password,
    hash_token,
    verify_password,
)
from app.db.uuid7 import generate_uuid7
from app.models.auth import RefreshToken, User, UserIdentity
from app.models.user_features import UserCollection


class AuthService:
    def __init__(self, db: AsyncSession, settings: Settings | None = None) -> None:
        self.db = db
        self.settings = settings or get_settings()

    async def register_account(
        self,
        *,
        phone: str | None = None,
        email: str | None = None,
        password: str,
        display_name: str,
        user_agent: str | None = None,
        ip_address: str | None = None,
    ) -> tuple[User, str, int, str]:
        clean_phone = (phone or "").strip() or None
        normalized_email = (email or "").strip().lower() if email else ""

        if clean_phone:
            existing_phone = await self.db.execute(
                select(User).where(User.phone == clean_phone)
            )
            if existing_phone.scalar_one_or_none() is not None:
                raise AppError("PHONE_EXISTS", "该手机号已注册，请直接登录", status_code=409)
            if not normalized_email:
                normalized_email = f"{clean_phone}@phone.xmetai-food.cn"

        existing_email = await self.db.execute(select(User).where(User.email == normalized_email))
        if existing_email.scalar_one_or_none() is not None:
            raise AppError("EMAIL_EXISTS", "该邮箱已注册，请直接登录", status_code=409)

        user = User(
            email=normalized_email,
            phone=clean_phone,
            password_hash=hash_password(password),
            display_name=display_name.strip(),
            role="user",
            status="active",
            last_login_at=datetime.now(timezone.utc),
        )
        self.db.add(user)
        await self.db.flush()

        identity = UserIdentity(
            user_id=user.id,
            provider="phone" if clean_phone else "email",
            provider_uid=clean_phone or normalized_email,
            meta={},
        )
        default_collection = UserCollection(
            user_id=user.id,
            name="默认收藏",
            description="我喜欢的菜谱",
            is_default=True,
        )
        self.db.add_all([identity, default_collection])
        access_token, expires_in, raw_refresh = await self._issue_tokens(
            user, user_agent=user_agent, ip_address=ip_address
        )
        await self.db.commit()
        await self.db.refresh(user)
        return user, access_token, expires_in, raw_refresh

    async def login_account(
        self,
        *,
        account: str,
        password: str,
        user_agent: str | None = None,
        ip_address: str | None = None,
    ) -> tuple[User, str, int, str]:
        ident = account.strip()
        ident_lower = ident.lower()
        result = await self.db.execute(
            select(User).where(
                or_(User.phone == ident, User.email == ident_lower),
                User.deleted_at.is_(None),
            )
        )
        user = result.scalar_one_or_none()
        if user is None or not user.password_hash or not verify_password(password, user.password_hash):
            raise AppError("INVALID_CREDENTIALS", "手机号/邮箱或密码不正确", status_code=401)
        if user.status != "active":
            raise AppError("ACCOUNT_INACTIVE", "账号已被暂停或禁用", status_code=403)

        user.last_login_at = datetime.now(timezone.utc)
        access_token, expires_in, raw_refresh = await self._issue_tokens(
            user, user_agent=user_agent, ip_address=ip_address
        )
        await self.db.commit()
        return user, access_token, expires_in, raw_refresh

    async def rotate_refresh_token(
        self,
        *,
        raw_refresh_token: str,
        user_agent: str | None = None,
        ip_address: str | None = None,
    ) -> tuple[User, str, int, str]:
        token_digest = hash_token(raw_refresh_token)
        result = await self.db.execute(
            select(RefreshToken).where(RefreshToken.token_hash == token_digest)
        )
        token_row = result.scalar_one_or_none()
        now = datetime.now(timezone.utc)

        if token_row is None:
            raise AppError("INVALID_REFRESH_TOKEN", "登录状态已失效，请重新登录", status_code=401)

        if token_row.revoked_at is not None:
            # Possible token replay attack: revoke entire family
            await self.db.execute(
                update(RefreshToken)
                .where(RefreshToken.family_id == token_row.family_id)
                .values(revoked_at=now)
            )
            await self.db.commit()
            raise AppError("TOKEN_REUSE_DETECTED", "检测到异常会话，请重新登录", status_code=401)

        expires_at = token_row.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if expires_at <= now:
            raise AppError("REFRESH_EXPIRED", "登录已过期，请重新登录", status_code=401)

        user_res = await self.db.execute(
            select(User).where(User.id == token_row.user_id, User.status == "active")
        )
        user = user_res.scalar_one_or_none()
        if user is None:
            raise AppError("UNAUTHORIZED", "用户不存在或已禁用", status_code=401)

        token_row.revoked_at = now
        access_token, expires_in, new_raw_refresh = await self._issue_tokens(
            user,
            family_id=token_row.family_id,
            user_agent=user_agent,
            ip_address=ip_address,
        )
        await self.db.commit()
        return user, access_token, expires_in, new_raw_refresh

    async def revoke_refresh_token(self, raw_refresh_token: str | None) -> None:
        if not raw_refresh_token:
            return
        token_digest = hash_token(raw_refresh_token)
        await self.db.execute(
            update(RefreshToken)
            .where(RefreshToken.token_hash == token_digest)
            .values(revoked_at=datetime.now(timezone.utc))
        )
        await self.db.commit()

    async def _issue_tokens(
        self,
        user: User,
        *,
        family_id: uuid.UUID | None = None,
        user_agent: str | None = None,
        ip_address: str | None = None,
    ) -> tuple[str, int, str]:
        access_token, expires_in = create_access_token(user.id, user.role, self.settings)
        raw_refresh = generate_refresh_token()
        refresh_row = RefreshToken(
            user_id=user.id,
            token_hash=hash_token(raw_refresh),
            family_id=family_id or generate_uuid7(),
            user_agent=(user_agent or "")[:255] or None,
            ip_address=(ip_address or "")[:64] or None,
            expires_at=datetime.now(timezone.utc)
            + timedelta(days=self.settings.jwt_refresh_expire_days),
        )
        self.db.add(refresh_row)
        return access_token, expires_in, raw_refresh
