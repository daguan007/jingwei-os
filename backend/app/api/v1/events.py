"""事件、时间轴、系列与关联查询端点。"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from ...database import get_knowledge_session
from ...deps import CurrentUser, get_optional_user, require_viewer
from ...repositories.knowledge import KnowledgeRepository
from ...services.visibility import VisibilityResolver

router = APIRouter()


@router.get("/events")
async def list_events(
    date_from: str = "",
    theme: str = "",
    date_to: str = "",
    category: str = "",
    series: str = "",
    keyword: str = "",
    org: str = "",
    valid_at: str = "",
    only_summarized: bool = False,
    summary_model: str = "",
    sort: str = "date",
    limit: int = 50,
    offset: int = 0,
    session: AsyncSession = Depends(get_knowledge_session),
    user: CurrentUser = Depends(require_viewer),
) -> dict:
    repository = KnowledgeRepository(session)
    visibility = VisibilityResolver(user)
    if sort not in ("date", "summary"):
        sort = "date"
    size = min(max(limit, 1), 200)
    start = max(offset, 0)
    items = await repository.list_events(
        date_from=date_from, theme=theme, date_to=date_to, category=category,
        series=series, keyword=keyword, org=org, valid_at=valid_at,
        only_summarized=only_summarized, summary_model=summary_model,
        sort=sort, limit=size, offset=start, visibility=visibility,
    )
    total = await repository.count_events(
        date_from=date_from, theme=theme, date_to=date_to, category=category,
        series=series, keyword=keyword, org=org, valid_at=valid_at,
        only_summarized=only_summarized, summary_model=summary_model,
        visibility=visibility,
    )
    return {
        "code": 0, "message": "ok",
        "data": {
            "items": items, "count": len(items),
            "total": total, "page_size": size, "offset": start,
        },
    }


@router.get("/summary-models")
async def summary_models(
    session: AsyncSession = Depends(get_knowledge_session),
    _user: CurrentUser = Depends(get_optional_user),
) -> dict:
    items = await KnowledgeRepository(session).list_summary_models()
    return {"code": 0, "message": "ok", "data": {"items": items}}


@router.get("/events/{event_id}")
async def get_event(
    event_id: str,
    session: AsyncSession = Depends(get_knowledge_session),
    user: CurrentUser = Depends(require_viewer),
) -> dict:
    from ...repositories.archive import ArchiveRepository

    repository = KnowledgeRepository(session)
    event = await repository.get_event(event_id, VisibilityResolver(user))
    if event is None:
        raise HTTPException(status_code=404, detail="事件不存在")

    # 来源文档标题来自只读归档库，与事件衍生库分离
    archive = ArchiveRepository()
    for occurrence in event.get("occurrences", []):
        doc = await asyncio.to_thread(
            archive.get_document, occurrence["theme"], occurrence["article_id"]
        )
        occurrence["article_title"] = (
            (doc or {}).get("title") or occurrence.get("source_url") or "原始文档"
        )
        occurrence["publish_time"] = (doc or {}).get("publish_time") or ""
    return {"code": 0, "message": "ok", "data": event}


@router.get("/timeline")
async def timeline(
    date_from: str = "",
    date_to: str = "",
    category: str = "",
    session: AsyncSession = Depends(get_knowledge_session),
    user: CurrentUser = Depends(require_viewer),
) -> dict:
    items = await KnowledgeRepository(session).timeline(
        date_from=date_from, date_to=date_to, category=category,
        visibility=VisibilityResolver(user),
    )
    return {"code": 0, "message": "ok", "data": {"items": items}}


@router.get("/series")
async def series_list(
    session: AsyncSession = Depends(get_knowledge_session),
    _user: CurrentUser = Depends(require_viewer),
) -> dict:
    items = await KnowledgeRepository(session).series_list()
    return {"code": 0, "message": "ok", "data": {"items": items}}


@router.get("/relations")
async def relations(
    event_id: str = "",
    limit: int = 100,
    session: AsyncSession = Depends(get_knowledge_session),
    user: CurrentUser = Depends(require_viewer),
) -> dict:
    from sqlalchemy import text

    visibility = VisibilityResolver(user)
    rel_filter = visibility.relation_sql("r")
    params: dict = {"limit": min(max(limit, 1), 200), **visibility.params}
    sql = "SELECT r.* FROM event_relations r WHERE " + rel_filter
    if event_id:
        sql += " AND (r.from_event = :event OR r.to_event = :event)"
        params["event"] = event_id
    sql += " ORDER BY r.confidence DESC LIMIT :limit"
    rows = (await session.execute(text(sql), params)).fetchall()
    return {
        "code": 0,
        "message": "ok",
        "data": {"items": [dict(row._mapping) for row in rows]},
    }
