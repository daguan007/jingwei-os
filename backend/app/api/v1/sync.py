"""增量同步、对账与主题注册端点（admin）。

同步/对账默认保持同步返回以兼容既有调用；传 ``background=true`` 时改为
后台任务，立即返回 run_id，通过 ``/sync/jobs/{run_id}`` 轮询状态。
两类任务共用单飞锁，杜绝并发全量任务。
"""

from __future__ import annotations

import json
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from ...audit import write_audit
from ...config import get_settings, relativize_archive_path
from ...database import get_knowledge_session
from ...deps import CurrentUser, require_admin, require_viewer
from ...domain.extraction.persons import RosterIndex
from ...domain.sync import SyncService
from ...ratelimit import limiter
from ...repositories.archive import ArchiveRepository
from ...repositories.knowledge import KnowledgeRepository
from ...services.jobs import job_manager

router = APIRouter()


class SyncRequest(BaseModel):
    themes: list[str] = Field(default_factory=list)
    dry_run: bool = False
    background: bool = False


class ThemeRegisterRequest(BaseModel):
    theme: str
    name: str = ""
    adapter: str = "generic"
    enabled: bool = False
    evidence_tier: str = "S"


class EvidenceTierRequest(BaseModel):
    theme: str
    evidence_tier: str


def _build_service(session: AsyncSession, *, dry_run: bool = False) -> SyncService:
    settings = get_settings()
    roster_path = (
        settings.archive_root / "事件关联研究" / "export" / "roster_unified.csv"
    )
    return SyncService(
        ArchiveRepository(),
        KnowledgeRepository(session),
        RosterIndex(roster_path),
        settings,
        dry_run=dry_run,
    )


@router.post("/sync/run")
@limiter.limit("6/minute")
async def run_sync(
    request: Request,
    payload: SyncRequest,
    session: AsyncSession = Depends(get_knowledge_session),
    user: CurrentUser = Depends(require_admin),
) -> dict:
    if job_manager.busy:
        raise HTTPException(status_code=409, detail="已有同步或对账任务正在运行")

    if payload.background:
        record = job_manager.submit_sync(
            themes=payload.themes or None, dry_run=payload.dry_run
        )
        await write_audit(
            session, user_id=user.user_id, action="sync", target="submit",
            detail={"run_id": record.run_id, "dry_run": payload.dry_run},
        )
        await session.commit()
        return {
            "code": 0, "message": "ok",
            "data": {
                "run_id": record.run_id,
                "status": "accepted",
                "poll": f"/api/v1/sync/jobs/{record.run_id}",
            },
        }

    async with job_manager.lock:
        service = _build_service(session, dry_run=payload.dry_run)
        report = await service.sync(payload.themes or None)
        await write_audit(
            session, user_id=user.user_id, action="sync", target="incremental",
            detail={"dry_run": payload.dry_run, "totals": report.as_dict()["totals"]},
        )
        await session.commit()
        return {"code": 0, "message": "ok", "data": report.as_dict()}


@router.get("/sync/jobs")
async def list_jobs(
    _user: CurrentUser = Depends(require_admin),
) -> dict:
    return {
        "code": 0, "message": "ok",
        "data": {"items": [item.as_dict() for item in job_manager.list()]},
    }


@router.get("/sync/jobs/{run_id}")
async def get_job(
    run_id: str,
    _user: CurrentUser = Depends(require_admin),
) -> dict:
    record = job_manager.get(run_id)
    if not record:
        raise HTTPException(status_code=404, detail="任务不存在")
    return {"code": 0, "message": "ok", "data": record.as_dict()}


@router.post("/sync/jobs/{run_id}/cancel")
@limiter.limit("10/minute")
async def cancel_job(
    request: Request,
    run_id: str,
    session: AsyncSession = Depends(get_knowledge_session),
    user: CurrentUser = Depends(require_admin),
) -> dict:
    """请求协作式取消摘要生成任务。

    推理线程中的 ``model.generate`` 无法安全抢占；取消标志会在当前文档推理
    完成后由生成循环的下一个检查点响应，任务最终标记为 ``cancelled``。
    """
    if not job_manager.cancel(run_id):
        raise HTTPException(
            status_code=400,
            detail="任务不存在、已结束或该任务类型不支持取消",
        )
    await write_audit(
        session, user_id=user.user_id, action="llm", target="generate_cancel",
        detail={"run_id": run_id},
    )
    await session.commit()
    return {
        "code": 0, "message": "ok",
        "data": {"run_id": run_id, "status": "cancel_requested"},
    }


@router.get("/sync/report")
async def get_sync_report(
    _user: CurrentUser = Depends(require_viewer),
) -> dict:
    settings = get_settings()
    path = settings.exports_dir / "sync_report.json"
    if not path.is_file():
        return {"code": 0, "message": "ok", "data": None}
    return {
        "code": 0,
        "message": "ok",
        "data": json.loads(path.read_text(encoding="utf-8")),
    }


@router.post("/sync/reconcile")
@limiter.limit("3/minute")
async def reconcile(
    request: Request,
    background: bool = False,
    session: AsyncSession = Depends(get_knowledge_session),
    user: CurrentUser = Depends(require_admin),
) -> dict:
    if job_manager.busy:
        raise HTTPException(status_code=409, detail="已有同步或对账任务正在运行")
    if background:
        record = job_manager.submit_reconcile()
        await write_audit(
            session, user_id=user.user_id, action="sync", target="reconcile_submit",
            detail={"run_id": record.run_id},
        )
        await session.commit()
        return {
            "code": 0, "message": "ok",
            "data": {
                "run_id": record.run_id,
                "status": "accepted",
                "poll": f"/api/v1/sync/jobs/{record.run_id}",
            },
        }
    async with job_manager.lock:
        service = _build_service(session)
        try:
            result = await service.reconcile()
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        await write_audit(
            session, user_id=user.user_id, action="sync", target="reconcile",
            detail=result,
        )
        await session.commit()
        return {"code": 0, "message": "ok", "data": result}


@router.post("/themes/register")
async def register_theme(
    payload: ThemeRegisterRequest,
    session: AsyncSession = Depends(get_knowledge_session),
    user: CurrentUser = Depends(require_admin),
) -> dict:
    import re

    if not re.fullmatch(r"[A-Za-z0-9_\u4e00-\u9fa5-]+", payload.theme):
        raise HTTPException(status_code=400, detail="主题名包含非法字符")
    settings = get_settings()
    repository = KnowledgeRepository(session)
    db_path = settings.archives_root / payload.theme / "db"
    if not db_path.resolve().is_relative_to(settings.archive_root.resolve()):
        raise HTTPException(status_code=400, detail="主题路径越界")
    candidates = sorted(db_path.glob("*.sqlite3"))
    registered_path = relativize_archive_path(
        candidates[0] if candidates else db_path, settings
    )
    await repository.register_theme(
        payload.theme,
        payload.name or payload.theme,
        registered_path,
        payload.adapter,
        enabled=payload.enabled,
        evidence_tier=payload.evidence_tier,
    )
    await write_audit(
        session, user_id=user.user_id, action="sync", target="theme_register",
        detail={"theme": payload.theme, "enabled": payload.enabled},
    )
    await session.commit()
    return {"code": 0, "message": "ok", "data": {"theme": payload.theme}}


@router.post("/themes/evidence-tier")
@limiter.limit("30/minute")
async def update_evidence_tier(
    request: Request,
    payload: EvidenceTierRequest,
    session: AsyncSession = Depends(get_knowledge_session),
    user: CurrentUser = Depends(require_admin),
) -> dict:
    """仅修改主题证据级，并把新级别下推到该主题已有来源记录。"""
    tier = payload.evidence_tier.strip().upper()
    if tier not in {"S", "A", "B", "C"}:
        raise HTTPException(status_code=400, detail="证据级只能是 S / A / B / C")
    theme = payload.theme.strip()
    if not await KnowledgeRepository(session).update_evidence_tier(theme, tier):
        raise HTTPException(status_code=404, detail="主题未注册")
    await write_audit(
        session, user_id=user.user_id, action="sync", target="evidence_tier",
        detail={"theme": theme, "evidence_tier": tier},
    )
    await session.commit()
    return {
        "code": 0, "message": "ok",
        "data": {"theme": theme, "evidence_tier": tier},
    }


@router.get("/themes/registry")
async def theme_registry(
    session: AsyncSession = Depends(get_knowledge_session),
    _user: CurrentUser = Depends(require_viewer),
) -> dict:
    items = await KnowledgeRepository(session).list_themes()
    return {"code": 0, "message": "ok", "data": {"items": items}}
