"""安全状态管理端点（admin）：封禁列表与当前防护配置。"""
from __future__ import annotations

import time

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from ...audit import write_audit
from ...config import get_settings
from ...database import get_knowledge_session
from ...deps import CurrentUser, require_admin
from ...middleware import security_state
from ...services.security_config import (
    SecurityConfigService,
    ValidationError,
)

router = APIRouter()
_config = SecurityConfigService.instance()


class UnblockRequest(BaseModel):
    ip: str


class SettingsUpdate(BaseModel):
    items: dict[str, str]


@router.get("/admin/security")
async def security_status(
    _user: CurrentUser = Depends(require_admin),
) -> dict:
    settings = get_settings()
    now = time.monotonic()
    blocked = [
        {"ip": ip, "remaining_seconds": int(until - now)}
        for ip, until in security_state.blocked.items() if until > now
    ]
    top_downloads = sorted(
        (
            {"ip": ip, "last_hour": len(hits)}
            for ip, hits in security_state.downloads.items() if hits
        ),
        key=lambda item: item["last_hour"], reverse=True,
    )[:20]
    return {
        "code": 0, "message": "ok",
        "data": {
            "blocked": blocked,
            "top_downloads": top_downloads,
            "config": {
                "app_host": settings.app_host,
                "app_port": settings.app_port,
                "allowed_client_ips": _config.get_str("allowed_client_ips"),
                "trusted_proxy_ips": _config.get_str("trusted_proxy_ips"),
                "download_alert_threshold": _config.get_int("download_alert_threshold"),
                "download_block_minutes": _config.get_int("download_block_minutes"),
                "file_signature_ttl": _config.get_int("file_signature_ttl"),
                "file_public_fallback": settings.file_public_fallback,
            },
            # 可编辑项（含规格与当前值），供管理页直接渲染
            "settings": _config.public_items(),
            # 启动期配置：只读，需修改 .env 并重启
            "readonly": {
                "app_host": settings.app_host,
                "app_port": settings.app_port,
            },
        },
    }


@router.post("/admin/security/settings")
async def update_security_settings(
    payload: SettingsUpdate,
    session: AsyncSession = Depends(get_knowledge_session),
    user: CurrentUser = Depends(require_admin),
) -> dict:
    """修改安全与反爬运行时配置；保存后下一个请求即生效。"""
    try:
        items = _config.update(payload.items, user.username or user.user_id or "admin")
    except ValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await write_audit(
        session,
        user_id=user.user_id,
        action="security_settings",
        target="update",
        detail={"changes": payload.items},
    )
    await session.commit()
    return {
        "code": 0, "message": "ok",
        "data": {"settings": _config.public_items(), "values": items},
    }


@router.post("/admin/security/settings/reset")
async def reset_security_settings(
    session: AsyncSession = Depends(get_knowledge_session),
    user: CurrentUser = Depends(require_admin),
) -> dict:
    """恢复出厂配置（初值来自 .env 默认值）。"""
    _config.reset(user.username or user.user_id or "admin")
    await write_audit(
        session, user_id=user.user_id,
        action="security_settings", target="reset", detail={},
    )
    await session.commit()
    return {"code": 0, "message": "ok", "data": {"settings": _config.public_items()}}


@router.post("/admin/security/unblock")
async def unblock_ip(
    payload: UnblockRequest,
    session: AsyncSession = Depends(get_knowledge_session),
    user: CurrentUser = Depends(require_admin),
) -> dict:
    if payload.ip not in security_state.blocked:
        raise HTTPException(status_code=404, detail="该 IP 未被封禁")
    security_state.blocked.pop(payload.ip, None)
    await write_audit(
        session, user_id=user.user_id, action="security", target="unblock",
        detail={"ip": payload.ip},
    )
    await session.commit()
    return {"code": 0, "message": "ok", "data": {"ip": payload.ip}}
