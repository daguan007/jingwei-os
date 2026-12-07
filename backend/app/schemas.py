"""Pydantic v2 请求/响应模型。v1 端点统一 {code, message, data}。"""

from __future__ import annotations

from typing import Any, Generic, Literal, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class APIResponse(BaseModel, Generic[T]):
    code: int = 0
    message: str = "ok"
    data: T | None = None


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class TokenData(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: str
    expires_in: int
    feedback_submit_only: bool = False


class DecisionRequest(BaseModel):
    decision: Literal["accepted", "rejected"]
    role: str = ""
    role_tier: str = ""
