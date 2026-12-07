"""登录 / 登出 / 会话恢复端点。"""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select

from ...audit import commit_audit, write_audit
from ...database import get_knowledge_session
from ...deps import CurrentUser, get_optional_user, require_viewer
from ...models import RevokedToken, User
from ...ratelimit import limiter
from ...schemas import APIResponse, LoginRequest, TokenData
from ...security import ACCESS_COOKIE, create_access_token, verify_password

router = APIRouter()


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
        await commit_audit(session)
        raise HTTPException(status_code=401, detail="用户名或密码错误")

    token, jti, expires_in = create_access_token(
        subject=user.user_id, role=user.role, username=user.username,
        token_version=getattr(user, "token_version", 0) or 0,
    )
    await write_audit(
        session, user_id=user.user_id, action="login", target="auth",
        detail={"username": user.username, "jti": jti},
    )
    await commit_audit(session)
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
    # 撤销令牌是业务写入，必须严格提交——失败不能静默返回成功，
    # 否则用户以为已登出而令牌仍然有效。
    await session.commit()
    # 审计放在业务提交之后：此时会话已不在事务中，write_audit 会独立提交
    # 并在锁竞争时降级告警，不再把登出变成 500。
    await write_audit(
        session, user_id=user.user_id, action="logout", target="auth",
        detail={"jti": user.jti or ""},
    )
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
