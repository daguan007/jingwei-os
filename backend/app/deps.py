"""FastAPI 依赖注入：当前用户与 RBAC。"""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import Depends, HTTPException, Request
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from .audit import commit_audit, write_audit
from .database import get_knowledge_session
from .models import RevokedToken, User
from .security import ACCESS_COOKIE, decode_access_token

oauth2_scheme = OAuth2PasswordBearer(
    tokenUrl="/api/v1/auth/login", auto_error=False
)

ROLE_ORDER = {"anonymous": -1, "viewer": 0, "editor": 1, "admin": 2}

@dataclass(frozen=True)
class CurrentUser:
    user_id: str | None
    username: str
    role: str
    jti: str | None = None
    feedback_submit_only: bool = False


# 公开模块的匿名身份：user_id 为 None，审计日志可安全写入
ANONYMOUS = CurrentUser(user_id=None, username="匿名访客", role="anonymous")


async def get_current_user(
    request: Request,
    token: str | None = Depends(oauth2_scheme),
    session: AsyncSession = Depends(get_knowledge_session),
) -> CurrentUser:
    """解析当前用户。

    ``request.state.module_public`` 由功能开关中间件设置：模块被管理员设为
    「免登录公开」时，无令牌请求返回匿名身份而不是 401。该状态只影响
    viewer 级模块，editor/admin 模块在 admin 写入时禁止设为 public。
    """
    # 浏览器优先使用 HttpOnly Cookie；API 客户端仍可用 Authorization 头
    token = token or request.cookies.get(ACCESS_COOKIE)
    if not token:
        if getattr(request.state, "module_public", False):
            return ANONYMOUS
        raise HTTPException(status_code=401, detail="未登录")
    payload = decode_access_token(token)
    if not payload or not payload.get("sub"):
        if getattr(request.state, "module_public", False):
            return ANONYMOUS
        raise HTTPException(status_code=401, detail="令牌无效或已过期")

    jti = payload.get("jti")
    # 一条查询同时取用户与撤销状态，避免每次鉴权两次往返
    row = (
        await session.execute(
            text(
                "SELECT u.user_id, u.username, u.role, u.disabled, u.token_version, "
                "u.feedback_submit_only, "
                "CASE WHEN r.jti IS NULL THEN 0 ELSE 1 END AS revoked "
                "FROM users u LEFT JOIN revoked_tokens r ON r.jti = :jti "
                "WHERE u.user_id = :uid"
            ),
            {"jti": jti or "", "uid": payload["sub"]},
        )
    ).first()
    if row and row[6]:
        raise HTTPException(status_code=401, detail="令牌已失效")
    if not row or row[3]:
        raise HTTPException(status_code=401, detail="用户不可用")
    if int(payload.get("ver", 0) or 0) != int(row[4] or 0):
        raise HTTPException(status_code=401, detail="会话已失效，请重新登录")

    # 角色以数据库为准，避免旧令牌携带已降级角色提权
    return CurrentUser(
        user_id=row[0], username=row[1], role=row[2], jti=jti,
        feedback_submit_only=bool(row[5] or 0),
    )


async def get_optional_user(
    request: Request,
    token: str | None = Depends(oauth2_scheme),
    session: AsyncSession = Depends(get_knowledge_session),
) -> CurrentUser:
    """供 /features 等公开配置端点使用：有令牌则解析，无令牌返回匿名。"""
    token = token or request.cookies.get(ACCESS_COOKIE)
    if not token:
        return ANONYMOUS
    try:
        return await get_current_user(request, token, session)
    except HTTPException:
        return ANONYMOUS


def require_role(*roles: str):
    """生成角色校验依赖；满足任一角色即可。"""
    allowed = {ROLE_ORDER[r] for r in roles if r in ROLE_ORDER}

    async def checker(
        request: Request,
        user: CurrentUser = Depends(get_current_user),
    ) -> CurrentUser:
        # 匿名放行仅限 viewer 级端点；admin/editor 端点永不因开关而放行
        if (
            user.role == "anonymous"
            and getattr(request.state, "module_public", False)
            and allowed
            and min(allowed) <= ROLE_ORDER["viewer"]
        ):
            return user
        # 角色是有序层级：满足其中最低要求即放行（editor 同时放行 admin）
        if allowed and ROLE_ORDER.get(user.role, -1) < min(allowed):
            raise HTTPException(status_code=403, detail="权限不足")
        return user

    return checker


require_viewer = require_role("viewer")
require_editor = require_role("editor")
require_admin = require_role("admin")


def audit_action(action: str, target: str = ""):
    """在鉴权后写审计日志；FastAPI 会缓存上游依赖，不会重复解析令牌。"""

    async def dependency(
        user: CurrentUser = Depends(get_current_user),
        session: AsyncSession = Depends(get_knowledge_session),
    ) -> CurrentUser:
        await write_audit(
            session, user_id=user.user_id, action=action, target=target
        )
        # 该依赖只写审计，不含业务数据；锁竞争时降级告警，
        # 避免 /api/search 等只读接口在长任务期间返回 500。
        await commit_audit(session)
        return user

    return dependency
