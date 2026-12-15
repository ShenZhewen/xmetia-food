from __future__ import annotations

import re
import uuid
from datetime import datetime

from pydantic import BaseModel, EmailStr, Field, model_validator

CN_PHONE_RE = re.compile(r"^1[3-9]\d{9}$")


class RegisterRequest(BaseModel):
    phone: str | None = Field(default=None, max_length=32)
    email: EmailStr | None = None
    password: str = Field(min_length=8, max_length=128)
    display_name: str = Field(min_length=1, max_length=80)

    @model_validator(mode="after")
    def validate_phone_or_email(self) -> RegisterRequest:
        clean_phone = (self.phone or "").strip()
        if clean_phone:
            if not CN_PHONE_RE.match(clean_phone):
                raise ValueError("请输入正确的 11 位中国大陆手机号")
            self.phone = clean_phone
        else:
            self.phone = None

        if not self.phone and not self.email:
            raise ValueError("请填写手机号或邮箱")
        return self


class LoginRequest(BaseModel):
    account: str | None = Field(default=None, max_length=255)
    phone: str | None = Field(default=None, max_length=32)
    email: str | None = Field(default=None, max_length=255)
    password: str = Field(min_length=1, max_length=128)

    @model_validator(mode="after")
    def resolve_account(self) -> LoginRequest:
        ident = (self.account or self.phone or self.email or "").strip()
        if not ident:
            raise ValueError("请输入手机号或邮箱")
        self.account = ident
        return self


class UserProfile(BaseModel):
    id: uuid.UUID
    email: str
    phone: str | None = None
    display_name: str
    role: str
    status: str
    created_at: datetime


class AuthResponse(BaseModel):
    user: UserProfile
    access_token: str
    token_type: str = "bearer"
    expires_in: int
