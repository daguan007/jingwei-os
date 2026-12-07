"""系统控制面 API：功能开关、公开范围、资料访问日志与可视化统计。

* ``GET /api/v1/features`` 为公开配置端点（无令牌也可调用），前端据此
  动态生成导航并决定哪些路由免登录；返回内容已按当前身份过滤。
* ``/api/v1/admin/*`` 系列一律要求 admin 角色，并受功能开关中间件约束。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from ...audit import write_audit
from ...database import get_knowledge_session
from ...deps import CurrentUser, get_optional_user, require_admin
from ...services.features import FeatureService, as_public

router = APIRouter()
_service = FeatureService.instance()


def _ok(data: object) -> dict:
    return {"code": 0, "message": "ok", "data": data}


class FeatureUpdate(BaseModel):
    module_key: str = Field(min_length=1)
    visible: bool | None = None
    public: bool | None = None
    log_access: bool | None = None
    required_role: str | None = None
    sort_order: int | None = None


class FeatureUpdateRequest(BaseModel):
    items: list[FeatureUpdate] = Field(default_factory=list)


@router.get("/features")
async def public_features(
    user: CurrentUser = Depends(get_optional_user),
) -> dict:
    """按身份返回可见模块；匿名仅可见被设为「免登录公开」的模块。"""
    items = [
        as_public(item) for item in _service.visible_for(user.role)
    ]
    return _ok({
        "items": items,
        "role": user.role,
        "authenticated": user.role != "anonymous",
        "username": user.username,
    })


@router.get("/admin/features")
async def admin_features(
    _user: CurrentUser = Depends(require_admin),
) -> dict:
    items = [as_public(item) for item in _service.get_all()]
    return _ok({"items": items, "total": len(items)})


@router.post("/admin/features")
async def update_features(
    payload: FeatureUpdateRequest,
    user: CurrentUser = Depends(require_admin),
    session: AsyncSession = Depends(get_knowledge_session),
) -> dict:
    updates = [
        {k: v for k, v in item.model_dump(exclude_unset=True).items() if v is not None}
        for item in payload.items
    ]
    try:
        items = _service.update(updates, user.username or user.user_id or "admin")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await write_audit(
        session,
        user_id=user.user_id,
        action="feature_flags",
        target="update",
        detail={"count": len(updates), "changes": updates},
    )
    await session.commit()
    return _ok({"items": [as_public(item) for item in items]})


@router.post("/admin/features/reset")
async def reset_features(
    user: CurrentUser = Depends(require_admin),
    session: AsyncSession = Depends(get_knowledge_session),
) -> dict:
    """恢复默认模块配置，用于误配置后的一键回滚。"""
    items = _service.reset_defaults(user.username or user.user_id or "admin")
    await write_audit(
        session, user_id=user.user_id, action="feature_flags", target="reset",
        detail={"count": len(items)},
    )
    await session.commit()
    return _ok({"items": [as_public(item) for item in items]})


@router.get("/admin/access-logs")
async def access_logs(
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    module: str = "",
    status: str = "",
    keyword: str = "",
    anonymous: str = "",
    _user: CurrentUser = Depends(require_admin),
) -> dict:
    return _ok(_service.access_logs(
        page=page, size=size, module=module, status=status,
        keyword=keyword, anonymous=anonymous,
    ))


@router.get("/admin/access-stats")
async def access_stats(
    days: int = Query(14, ge=1, le=90),
    _user: CurrentUser = Depends(require_admin),
) -> dict:
    return _ok(_service.access_stats(days))


@router.post("/admin/access-logs/prune")
async def prune_access_logs(
    keep_days: int = Query(30, ge=1, le=3650),
    user: CurrentUser = Depends(require_admin),
    session: AsyncSession = Depends(get_knowledge_session),
) -> dict:
    """按保留天数清理访问日志（只作用于衍生日志表，不动归档库）。"""
    removed = _service.prune(keep_days)
    await write_audit(
        session, user_id=user.user_id, action="access_logs", target="prune",
        detail={"keep_days": keep_days, "removed": removed},
    )
    await session.commit()
    return _ok({"removed": removed, "keep_days": keep_days})
