"""管理员 LLM 摘要配置、预览与批量生成端点。"""
from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from ...audit import write_audit
from ...config import get_settings
from ...database import get_knowledge_session
from ...deps import CurrentUser, require_admin
from ...ratelimit import limiter
from ...repositories.archive import ArchiveRepository
from ...repositories.knowledge import KnowledgeRepository
from ...services.jobs import job_manager
from ...services.llm import (
    LLMError, LLMService, PROMPT_TEMPLATE, PROVIDER_LABELS, PROVIDERS,
)
from ...services.summary import SummaryGenerationService
from ...domain.extraction.persons import RosterIndex

router = APIRouter()


class LLMConfigRequest(BaseModel):
    provider: str = ""
    ollama_url: str = ""
    ollama_model: str = ""
    deepseek_api_key: str = ""
    deepseek_model: str = ""
    qwen_model: str = ""
    temperature: float | None = None
    max_input_chars: int | None = None
    timeout_seconds: int | None = None


class PreviewRequest(BaseModel):
    event_id: str
    provider: str = ""
    model_id: str = ""
    prompt_profile: str = ""


class GenerateRequest(BaseModel):
    limit: int = Field(default=100, ge=1, le=20000)
    provider: str = ""
    model_id: str = ""
    only_missing: bool = True
    importance: str = ""
    dry_run: bool = False
    background: bool = True
    theme_slugs: list[str] = Field(default_factory=list)
    prompt_profile: str = "auto"
    regenerate_policy: str = "missing_or_changed"
    existing_models: list[str] = Field(default_factory=list)


class UnloadRequest(BaseModel):
    model_path: str = ""


def _mask(value: str) -> str:
    if not value:
        return ""
    return value[:4] + "****" + value[-4:] if len(value) > 8 else "****"


def _public_config(config: dict[str, Any]) -> dict[str, Any]:
    return {
        **config,
        "deepseek_api_key": _mask(str(config.get("deepseek_api_key") or "")),
        "provider_labels": PROVIDER_LABELS,
        "providers": list(PROVIDERS),
    }


@router.get("/admin/llm/config")
async def get_config(
    session: AsyncSession = Depends(get_knowledge_session),
    _user: CurrentUser = Depends(require_admin),
) -> dict:
    config = await KnowledgeRepository(session).get_llm_config()
    return {"code": 0, "message": "ok", "data": _public_config(config)}


@router.post("/admin/llm/config")
@limiter.limit("20/minute")
async def update_config(
    request: Request,
    payload: LLMConfigRequest,
    session: AsyncSession = Depends(get_knowledge_session),
    user: CurrentUser = Depends(require_admin),
) -> dict:
    changes = {
        key: value for key, value in payload.model_dump(exclude_unset=True).items()
        if value not in (None, "")
    }
    if "provider" in changes and changes["provider"] not in PROVIDERS:
        raise HTTPException(status_code=400, detail="不支持的模型后端")
    if changes.get("deepseek_api_key") == "****":
        changes.pop("deepseek_api_key")  # 掩码代表保持原值
    repository = KnowledgeRepository(session)
    config = await repository.update_llm_config(changes, user.username or user.user_id)
    await write_audit(
        session, user_id=user.user_id, action="llm", target="config",
        detail={"provider": config.get("provider"), "fields": list(changes)},
    )
    await session.commit()
    return {"code": 0, "message": "ok", "data": _public_config(config)}


@router.get("/admin/llm/coverage")
async def summary_coverage(
    basis: str = "document",
    session: AsyncSession = Depends(get_knowledge_session),
    _user: CurrentUser = Depends(require_admin),
) -> dict:
    """按主题/模型披露摘要覆盖；basis=document|event。"""
    if basis not in ("document", "event"):
        basis = "document"
    data = await KnowledgeRepository(session).summary_coverage(basis)
    return {"code": 0, "message": "ok", "data": data}


@router.get("/admin/llm/prompt")
async def get_prompt_template(
    profile_id: str = "school_event",
    session: AsyncSession = Depends(get_knowledge_session),
    _user: CurrentUser = Depends(require_admin),
) -> dict:
    """披露指定 prompt profile 的模板与生效配置；不返回 API Key。"""
    repository = KnowledgeRepository(session)
    config = await repository.get_llm_config()
    profiles = await repository.list_prompt_profiles()
    selected = next(
        (item for item in profiles if item["profile_id"] == profile_id), None
    )
    template = selected["template"] if selected else PROMPT_TEMPLATE
    return {
        "code": 0, "message": "ok",
        "data": {
            "profile_id": selected["profile_id"] if selected else "legacy",
            "profile_name": selected["name"] if selected else "旧版单份提示词",
            "profiles": [
                {"profile_id": item["profile_id"], "name": item["name"],
                 "domain": item["domain"], "version": item["version"]}
                for item in profiles
            ],
            "template": template,
            "provider": config.get("provider", ""),
            "provider_label": PROVIDER_LABELS.get(config.get("provider", ""), ""),
            "model": (
                config.get("ollama_model", "") if config.get("provider") == "ollama"
                else config.get("deepseek_model", "") if config.get("provider") == "deepseek"
                else config.get("qwen_model", "")
            ),
            "max_input_chars": config.get("max_input_chars", 1000),
            "temperature": config.get("temperature", 0.2),
        },
    }


@router.post("/admin/llm/preview")
@limiter.limit("10/minute")
async def preview_summary(
    request: Request,
    payload: PreviewRequest,
    session: AsyncSession = Depends(get_knowledge_session),
    _user: CurrentUser = Depends(require_admin),
) -> dict:
    repository = KnowledgeRepository(session)
    source = await repository.event_source(payload.event_id)
    if not source:
        raise HTTPException(status_code=404, detail="事件来源不存在")
    doc = await asyncio.to_thread(
        ArchiveRepository().get_document, source["theme"], source["article_id"]
    )
    if not doc:
        raise HTTPException(status_code=404, detail="原始文档不存在")
    config = await repository.get_llm_config()
    if payload.provider:
        config["provider"] = payload.provider
    if payload.model_id:
        key = {
            "ollama": "ollama_model", "deepseek": "deepseek_model",
            "qwen_local": "qwen_model",
        }.get(str(config.get("provider") or "qwen_local"), "qwen_model")
        config[key] = payload.model_id
    profile = None
    if payload.prompt_profile and payload.prompt_profile != "auto":
        profile = next(
            (item for item in await repository.list_prompt_profiles()
             if item["profile_id"] == payload.prompt_profile), None
        )
    try:
        result = await asyncio.to_thread(
            LLMService(config).summarize,
            doc.get("title") or "", doc.get("content_text") or "", profile,
        )
    except LLMError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"code": 0, "message": "ok", "data": result.as_dict()}


@router.post("/admin/llm/generate")
@limiter.limit("6/minute")
async def generate_summaries(
    request: Request,
    payload: GenerateRequest,
    session: AsyncSession = Depends(get_knowledge_session),
    user: CurrentUser = Depends(require_admin),
) -> dict:
    if payload.provider and payload.provider not in PROVIDERS:
        raise HTTPException(status_code=400, detail="不支持的模型后端")
    params = payload.model_dump()
    params["requested_by"] = user.username
    if payload.regenerate_policy not in ("missing_or_changed", "model_differs", "force_all"):
        raise HTTPException(status_code=400, detail="不支持的重生成策略")
    # 任务参数快照：记录本次提交时生效的模型配置，便于回溯提示词与参数
    active = await KnowledgeRepository(session).get_llm_config()
    params["config_snapshot"] = {
        key: active.get(key, "") for key in (
            "provider", "ollama_url", "ollama_model", "deepseek_model",
            "qwen_model", "temperature", "max_input_chars", "timeout_seconds",
        )
    }
    params["config_snapshot"]["provider_label"] = PROVIDER_LABELS.get(
        active.get("provider", ""), ""
    )
    if payload.background:
        if job_manager.busy:
            raise HTTPException(status_code=409, detail="已有同步或生成任务正在运行")
        record = job_manager.submit_summary(params)
        await write_audit(
            session, user_id=user.user_id, action="llm", target="generate_submit",
            detail={"run_id": record.run_id, "limit": payload.limit},
        )
        await session.commit()
        return {
            "code": 0, "message": "ok",
            "data": {
                "run_id": record.run_id, "status": "accepted",
                "poll": f"/api/v1/sync/jobs/{record.run_id}",
            },
        }

    settings = get_settings()
    roster_path = (
        settings.archive_root / "事件关联研究" / "export" / "roster_unified.csv"
    )
    service = SummaryGenerationService(
        ArchiveRepository(), KnowledgeRepository(session),
        RosterIndex(roster_path), settings,
    )
    try:
        result = await service.generate(**{
            key: params[key]
            for key in (
                "limit", "provider", "model_id", "only_missing", "importance",
                "dry_run", "theme_slugs", "prompt_profile", "regenerate_policy",
                "existing_models",
            )
            if key in params
        }, run_id="", created_by=user.username)
    except LLMError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await write_audit(
        session, user_id=user.user_id, action="llm", target="generate",
        detail={"limit": payload.limit, "generated": result.get("generated")},
    )
    await session.commit()
    return {"code": 0, "message": "ok", "data": result}


@router.post("/admin/llm/unload")
@limiter.limit("10/minute")
async def unload_llm_model(
    request: Request,
    payload: UnloadRequest,
    session: AsyncSession = Depends(get_knowledge_session),
    user: CurrentUser = Depends(require_admin),
) -> dict:
    """显式卸载共享模型缓存，尽力归还内存。

    建议在无生成任务运行时调用；卸载后下一次推理需重新加载权重（约 40 秒）。
    ``model_path`` 留空表示清空全部缓存。
    """
    removed = LLMService({}).unload(payload.model_path or None)
    await write_audit(
        session, user_id=user.user_id, action="llm", target="unload",
        detail={"model_path": payload.model_path or "", "removed": removed},
    )
    await session.commit()
    return {"code": 0, "message": "ok", "data": {"removed": removed}}


@router.get("/admin/llm/status")
async def llm_status(
    _user: CurrentUser = Depends(require_admin),
) -> dict:
    """查看共享模型缓存状态与空闲自动卸载配置。"""
    settings = get_settings()
    return {
        "code": 0,
        "message": "ok",
        "data": {
            "cache": LLMService.cache_status(),
            "idle_unload_seconds": settings.llm_idle_unload_seconds,
            "idle_check_seconds": settings.llm_idle_check_seconds,
        },
    }


@router.get("/admin/llm/summary-targets")
async def summary_targets(
    session: AsyncSession = Depends(get_knowledge_session),
    _user: CurrentUser = Depends(require_admin),
) -> dict:
    """批量生成可选主题与已有模型分布。"""
    data = await KnowledgeRepository(session).summary_targets()
    return {"code": 0, "message": "ok", "data": data}


@router.get("/admin/llm/prompt-profiles")
async def prompt_profiles(
    session: AsyncSession = Depends(get_knowledge_session),
    _user: CurrentUser = Depends(require_admin),
) -> dict:
    repository = KnowledgeRepository(session)
    return {"code": 0, "message": "ok", "data": {
        "items": await repository.list_prompt_profiles(),
        "rules": await repository.list_prompt_profile_rules(),
    }}


@router.get("/admin/llm/summary-versions/{event_id}")
async def summary_versions(
    event_id: str,
    session: AsyncSession = Depends(get_knowledge_session),
    _user: CurrentUser = Depends(require_admin),
) -> dict:
    items = await KnowledgeRepository(session).list_summary_versions(event_id)
    return {"code": 0, "message": "ok", "data": {"items": items}}


@router.post("/admin/llm/summary-versions/{version_id}/activate")
@limiter.limit("20/minute")
async def activate_summary_version(
    request: Request, version_id: str,
    session: AsyncSession = Depends(get_knowledge_session),
    user: CurrentUser = Depends(require_admin),
) -> dict:
    repository = KnowledgeRepository(session)
    item = await repository.activate_summary_version(version_id, user.username)
    if not item:
        raise HTTPException(status_code=404, detail="摘要版本不存在")
    await write_audit(
        session, user_id=user.user_id, action="llm", target="summary_activate",
        detail={"version_id": version_id, "event_id": item["event_id"]},
    )
    await session.commit()
    return {"code": 0, "message": "ok", "data": {"changed": 1}}
