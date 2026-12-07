"""登录 / 登出 / 会话恢复端点。"""
from __future__ import annotations

import logging
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ...audit import write_audit
from ...database import get_knowledge_session
from ...deps import CurrentUser, get_optional_user, require_viewer
from ...models import RevokedToken, User
from ...ratelimit import limiter
from ...schemas import APIResponse, LoginRequest, TokenData
from ...security import ACCESS_COOKIE, create_access_token, verify_password

router = APIRouter()
logger = logging.getLogger(__name__)


async def _commit_audit(session: AsyncSession) -> None:
    """提交审计事务；失败只告警，绝不把已成功的登录变成 500。

    审计表与业务表共用 SQLite 库。批量任务持写锁时（历史上每 10 条摘要才
    提交一次），登录写审计会抛 ``database is locked``，用户侧表现为「密码
    正确却登不进去」。审计是旁路信息，丢失一条不应阻断认证。
    """
    try:
        await session.commit()
    except Exception as exc:  # noqa: BLE001 - 审计失败必须降级而非中断
        logger.warning("登录审计提交失败（已忽略）：%s: %s", type(exc).__name__, exc)
        try:
            await session.rollback()
        except Exception:
            pass


@router.post("/auth/login", response_model=APIResponse[TokenData])
@limiter.limit("10/minute")
async def login(
    request: Request,
    payload: LoginRequest,
    response: Response,
    session: AsyncSession = Depends(get_knowledge_session),
):
    user = (
        await session.execute(select(User).where(User.username == payload.username))
    ).scalar_one_or_none()
    if not user or user.disabled or not verify_password(payload.password, user.password_hash):
        # 失败也写审计，便于追踪暴力破解
        await write_audit(
            session,
            user_id=user.user_id if user else None,
            action="login_failed",
            target="auth",
            detail={
                "username": payload.username[:64],
                "ip": request.client.host if request.client else "",
            },
        )
        await _commit_audit(session)
        raise HTTPException(status_code=401, detail="用户名或密码错误")

    token, jti, expires_in = create_access_token(
        subject=user.user_id, role=user.role, username=user.username,
        token_version=getattr(user, "token_version", 0) or 0,
    )
    await write_audit(
        session, user_id=user.user_id, action="login", target="auth",
        detail={"username": user.username, "jti": jti},
    )
    await _commit_audit(session)
    # HttpOnly：JS 无法读取；SameSite=Lax 提供基础 CSRF 防护
    response.set_cookie(
        ACCESS_COOKIE, token, max_age=expires_in, httponly=True,
        samesite="lax", path="/", secure=False,
    )
    return {
        "code": 0,
        "message": "ok",
        "data": {
            "access_token": token,
            "token_type": "bearer",
            "role": user.role,
            "expires_in": expires_in,
            "feedback_submit_only": bool(getattr(user, "feedback_submit_only", 0) or 0),
        },
    }


@router.post("/auth/logout", response_model=APIResponse[dict])
async def logout(
    response: Response,
    user: CurrentUser = Depends(require_viewer),
    session: AsyncSession = Depends(get_knowledge_session),
):
    if user.jti:
        session.add(
            RevokedToken(
                jti=user.jti,
                user_id=user.user_id,
                expires_at="",
                revoked_at=datetime.now().isoformat(timespec="seconds"),
            )
        )
    await write_audit(
        session, user_id=user.user_id, action="logout", target="auth",
        detail={"jti": user.jti or ""},
    )
    await session.commit()
    response.delete_cookie(ACCESS_COOKIE, path="/")
    return {"code": 0, "message": "ok", "data": {}}


@router.get("/auth/me")
async def current_session(
    request: Request,
    user: CurrentUser = Depends(get_optional_user),
) -> dict:
    """刷新页面后从 HttpOnly Cookie 恢复会话；匿名返回 401。"""
    if user.role == "anonymous":
        raise HTTPException(status_code=401, detail="未登录")
    return {
        "code": 0, "message": "ok",
        "data": {
            "user_id": user.user_id,
            "username": user.username,
            "role": user.role,
            "feedback_submit_only": user.feedback_submit_only,
        },
    }
