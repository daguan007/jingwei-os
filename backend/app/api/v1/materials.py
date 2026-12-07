"""管理员单份材料可见性控制与材料结构统计。"""
from __future__ import annotations

import sqlite3
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from ...audit import write_audit
from ...database import get_knowledge_session
from ...deps import CurrentUser, require_admin
from ...ratelimit import limiter
from ...repositories.archive import ArchiveRepository
from ...repositories.knowledge import KnowledgeRepository
from ...services.retrieval import RetrievalService
from ...services.visibility import VISIBILITIES, VisibilityStore, normalize_record

router = APIRouter()
_archive = ArchiveRepository()
_visibility = VisibilityStore()
_retrieval = RetrievalService()


class VisibilityPayload(BaseModel):
    theme: str
    article_id: int = Field(ge=1)
    visibility: str
    note: str = ""
    user_ids: list[str] = Field(default_factory=list)


class VisibilityBatchPayload(BaseModel):
    items: list[VisibilityPayload]


class MaterialKey(BaseModel):
    theme: str
    article_id: int = Field(ge=1)


class ApplyPayload(BaseModel):
    keys: list[MaterialKey]
    visibility: str | None = None
    note: str | None = None
    user_ids: list[str] | None = None
    overwrite_users: bool = False


class ThemeVisibilityPayload(BaseModel):
    theme: str
    visible: bool
    note: str = ""


class ThemeApplyPayload(BaseModel):
    theme: str
    visibility: str
    note: str | None = None
    user_ids: list[str] | None = None
    overwrite_users: bool = False


def _check_visibility(value: str) -> None:
    if value not in VISIBILITIES:
        raise HTTPException(status_code=400, detail="不支持的可见性级别")


@router.get("/admin/materials/documents")
async def documents(
    theme: str = "",
    visibility: str = "",
    keyword: str = "",
    only_configured: bool = False,
    page: int = 1,
    size: int = 50,
    session: AsyncSession = Depends(get_knowledge_session),
    user: CurrentUser = Depends(require_admin),
) -> dict:
    """全量材料清单：默认派生 authenticated，支持筛选与分页。"""
    repository = KnowledgeRepository(session)
    page = max(1, page)
    size = min(200, max(1, size))

    if only_configured:
        configured = await repository.list_material_visibility(theme=theme, limit=10000)
        records = [item for item in configured if not visibility or item["visibility"] == visibility]
        if keyword:
            needle = keyword.lower()
            records = [item for item in records if needle in str(item["article_id"])]
        total = len(records)
        sliced = records[(page - 1) * size: page * size]
        items = []
        for item in sliced:
            article = _archive.get_article(
                _archive.find_theme(item["theme"]), int(item["article_id"])
            ) if _archive.find_theme(item["theme"]) else None
            items.append({
                "theme": item["theme"], "article_id": item["article_id"],
                "title": (article or {}).get("title") or "",
                "visibility": item["visibility"],
                "visibility_note": item["visibility_note"] or "",
                "allowed_users": normalize_record(item)["allowed_users"],
                "updated_at": item.get("updated_at") or "",
                "updated_by": item.get("updated_by") or "",
            })
        return {"code": 0, "message": "ok", "data": {
            "items": items, "total": total, "page": page, "size": size,
        }}

    excluded_by_theme: dict[str, set[int]] = {}
    if visibility:
        for archive_theme in _archive.list_themes():
            if theme and archive_theme.slug != theme:
                continue
            excluded_by_theme[archive_theme.slug] = {
                article_id for article_id, record
                in _visibility.records_for_theme(archive_theme.slug).items()
                if record["visibility"] != visibility
            }
    result = _retrieval.search(
        q=keyword, theme=theme, page=page, size=size, user=user,
        excluded_by_theme=excluded_by_theme,
    )
    enriched = []
    for item in result["items"]:
        item_theme = item.get("theme") or theme
        record = _visibility.get(item_theme, int(item["id"]))
        enriched.append({
            "theme": item_theme, "article_id": item["id"],
            "title": item.get("title") or "",
            "publish_time": item.get("publish_time") or "",
            "visibility": record["visibility"],
            "theme_visible": bool(_visibility.get_theme(item_theme).get("visible", 1)),
            "visibility_note": record["visibility_note"],
            "allowed_users": record["allowed_users"],
            "updated_at": record["updated_at"],
            "updated_by": record["updated_by"],
        })
    return {"code": 0, "message": "ok", "data": {
        "items": enriched, "total": result["total"],
        "page": page, "size": size,
    }}


@router.get("/admin/materials/visibility")
async def get_visibility(
    theme: str = "", article_id: int = 0,
    session: AsyncSession = Depends(get_knowledge_session),
    _user: CurrentUser = Depends(require_admin),
) -> dict:
    repository = KnowledgeRepository(session)
    if theme and article_id:
        record = await repository.get_material_visibility(theme, article_id)
        resolved = {**normalize_record(record), "theme": theme, "article_id": article_id}
        return {"code": 0, "message": "ok", "data": {"item": resolved}}
    items = await repository.list_material_visibility(theme=theme, limit=200)
    for item in items:
        item["allowed_users"] = normalize_record(item)["allowed_users"]
    return {"code": 0, "message": "ok", "data": {"items": items}}


@router.post("/admin/materials/visibility")
@limiter.limit("30/minute")
async def set_visibility(
    request: Request, payload: VisibilityPayload,
    session: AsyncSession = Depends(get_knowledge_session),
    user: CurrentUser = Depends(require_admin),
) -> dict:
    _check_visibility(payload.visibility)
    repository = KnowledgeRepository(session)
    await repository.set_material_visibility(
        theme=payload.theme, article_id=payload.article_id,
        visibility=payload.visibility, note=payload.note,
        allowed_users=payload.user_ids, updated_by=user.username,
    )
    await write_audit(
        session, user_id=user.user_id, action="materials", target="visibility",
        detail={"theme": payload.theme, "article_id": payload.article_id,
                "visibility": payload.visibility, "users": payload.user_ids},
    )
    await session.commit()
    return {"code": 0, "message": "ok", "data": {"changed": 1}}


@router.post("/admin/materials/visibility/batch")
@limiter.limit("10/minute")
async def batch_visibility(
    request: Request, payload: VisibilityBatchPayload,
    session: AsyncSession = Depends(get_knowledge_session),
    user: CurrentUser = Depends(require_admin),
) -> dict:
    for item in payload.items:
        _check_visibility(item.visibility)
    repository = KnowledgeRepository(session)
    for item in payload.items:
        await repository.set_material_visibility(
            theme=item.theme, article_id=item.article_id,
            visibility=item.visibility, note=item.note,
            allowed_users=item.user_ids, updated_by=user.username,
        )
    await write_audit(
        session, user_id=user.user_id, action="materials", target="visibility_batch",
        detail={"count": len(payload.items)},
    )
    await session.commit()
    return {"code": 0, "message": "ok", "data": {"changed": len(payload.items)}}


@router.post("/admin/materials/visibility/apply")
@limiter.limit("10/minute")
async def apply_visibility(
    request: Request, payload: ApplyPayload,
    session: AsyncSession = Depends(get_knowledge_session),
    user: CurrentUser = Depends(require_admin),
) -> dict:
    """字段级批量应用：未传入字段保持原值，指定用户默认合并。"""
    if payload.visibility is not None:
        _check_visibility(payload.visibility)
    repository = KnowledgeRepository(session)
    for key in payload.keys:
        await repository.patch_material_visibility(
            theme=key.theme, article_id=key.article_id,
            updated_by=user.username, visibility=payload.visibility,
            note=payload.note, user_ids=payload.user_ids,
            overwrite_users=payload.overwrite_users,
        )
    await write_audit(
        session, user_id=user.user_id, action="materials", target="visibility_apply",
        detail={"count": len(payload.keys), "visibility": payload.visibility,
                "overwrite_users": payload.overwrite_users},
    )
    await session.commit()
    return {"code": 0, "message": "ok", "data": {"changed": len(payload.keys)}}


@router.get("/admin/materials/theme-visibility")
async def get_theme_visibility(
    session: AsyncSession = Depends(get_knowledge_session),
    _user: CurrentUser = Depends(require_admin),
) -> dict:
    items = await KnowledgeRepository(session).list_theme_visibility()
    return {"code": 0, "message": "ok", "data": {"items": items}}


@router.post("/admin/materials/theme-visibility")
@limiter.limit("30/minute")
async def set_theme_visibility(
    request: Request, payload: ThemeVisibilityPayload,
    session: AsyncSession = Depends(get_knowledge_session),
    user: CurrentUser = Depends(require_admin),
) -> dict:
    repository = KnowledgeRepository(session)
    await repository.set_theme_visibility(
        theme=payload.theme, visible=payload.visible,
        note=payload.note, updated_by=user.username,
    )
    await write_audit(
        session, user_id=user.user_id, action="materials", target="theme_visibility",
        detail={"theme": payload.theme, "visible": payload.visible},
    )
    await session.commit()
    return {"code": 0, "message": "ok", "data": {"changed": 1}}


@router.post("/admin/materials/visibility/theme-apply")
@limiter.limit("5/minute")
async def apply_theme_visibility(
    request: Request, payload: ThemeApplyPayload,
    session: AsyncSession = Depends(get_knowledge_session),
    user: CurrentUser = Depends(require_admin),
) -> dict:
    """对同一主题下全部材料统一应用可见性；主题硬闸门仍优先。"""
    _check_visibility(payload.visibility)
    if _archive.find_theme(payload.theme) is None:
        raise HTTPException(status_code=404, detail="主题不存在")
    article_ids = _archive.article_ids(payload.theme)
    changed = await KnowledgeRepository(session).apply_theme_visibility(
        theme=payload.theme, article_ids=article_ids,
        visibility=payload.visibility, note=payload.note,
        user_ids=payload.user_ids, overwrite_users=payload.overwrite_users,
        updated_by=user.username,
    )
    await write_audit(
        session, user_id=user.user_id, action="materials", target="theme_apply",
        detail={"theme": payload.theme, "visibility": payload.visibility,
                "changed": changed, "overwrite_users": payload.overwrite_users},
    )
    await session.commit()
    return {"code": 0, "message": "ok", "data": {"changed": changed}}


@router.get("/admin/materials/users")
async def list_users(
    session: AsyncSession = Depends(get_knowledge_session),
    _user: CurrentUser = Depends(require_admin),
) -> dict:
    items = await KnowledgeRepository(session).list_users()
    return {"code": 0, "message": "ok", "data": {"items": items}}


@router.get("/admin/materials/structure")
async def material_structure(
    _user: CurrentUser = Depends(require_admin),
) -> dict:
    themes: list[dict[str, Any]] = []
    total = 0
    visibility_totals = {key: 0 for key in VISIBILITIES}
    for theme in _archive.list_themes():
        records = _visibility.records_for_theme(theme.slug)
        theme_record = _visibility.get_theme(theme.slug)
        theme_visible = bool(theme_record.get("visible", 1))
        counts = {key: 0 for key in VISIBILITIES}
        for article_id, record in records.items():
            counts[record["visibility"]] += 1
        conn = sqlite3.connect(str(theme.db_path), timeout=5)
        conn.row_factory = sqlite3.Row
        try:
            columns = {
                row[1] for row in conn.execute("PRAGMA table_info(announcements)")
            }
            attach_sql = (
                "SUM(CASE WHEN attachments <> '[]' THEN 1 ELSE 0 END)"
                if "attachments" in columns else "0"
            )
            error_sql = (
                "SUM(CASE WHEN error IS NOT NULL THEN 1 ELSE 0 END)"
                if "error" in columns else "0"
            )
            source_sql = (
                "COUNT(DISTINCT source_system)" if "source_system" in columns else "1"
            )
            stats = dict(conn.execute(
                "SELECT COUNT(*) AS total, MIN(publish_time) AS first_date, "
                "MAX(publish_time) AS last_date, "
                f"{attach_sql} AS with_attach, {error_sql} AS errors, "
                f"{source_sql} AS sources FROM announcements"
            ).fetchone())
            years = [
                {"year": row[0], "count": row[1]}
                for row in conn.execute(
                    "SELECT substr(publish_time,1,4) AS y, COUNT(*) "
                    "FROM announcements GROUP BY y ORDER BY y"
                )
            ]
            if "source_system" in columns:
                sources = [
                    {"source": row[0] or "未知", "count": row[1]}
                    for row in conn.execute(
                        "SELECT source_system, COUNT(*) FROM announcements "
                        "GROUP BY source_system ORDER BY 2 DESC LIMIT 10"
                    )
                ]
            else:
                sources = [{"source": "单源归档", "count": stats["total"]}]
        finally:
            conn.close()
        doc_total = int(stats["total"] or 0)
        explicit = sum(counts.values())
        counts["public"] += doc_total - explicit
        if not theme_visible:
            counts = {key: 0 for key in VISIBILITIES}
            counts["hidden"] = doc_total
        for key in VISIBILITIES:
            visibility_totals[key] += counts[key]
        total += doc_total
        themes.append({
            "theme": theme.slug, "name": theme.name,
            **stats,
            "visibility": counts, "theme_visible": theme_visible,
            "theme_note": theme_record.get("visibility_note") or "",
            "years": years, "sources_detail": sources,
            "restricted_users": sum(
                1 for record in records.values() if record["visibility"] == "restricted"
            ),
        })
    themes.sort(key=lambda item: item["total"], reverse=True)
    return {
        "code": 0, "message": "ok",
        "data": {
            "total": total, "visibility_totals": visibility_totals,
            "themes": themes, "levels": list(VISIBILITIES),
        },
    }
