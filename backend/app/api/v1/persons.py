"""人物索引与人物事件时间线端点。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from ...database import get_knowledge_session
from ...deps import CurrentUser, require_viewer
from ...repositories.knowledge import KnowledgeRepository
from ...services.visibility import VisibilityResolver

router = APIRouter()


@router.get("/persons")
async def list_persons(
    org: str = "",
    keyword: str = "",
    limit: int = 50,
    offset: int = 0,
    session: AsyncSession = Depends(get_knowledge_session),
    user: CurrentUser = Depends(require_viewer),
) -> dict:
    repository = KnowledgeRepository(session)
    items = await repository.list_persons(
        org=org, keyword=keyword,
        limit=min(max(limit, 1), 200), offset=max(offset, 0),
        visibility=VisibilityResolver(user),
    )
    return {"code": 0, "message": "ok", "data": {"items": items, "count": len(items)}}


@router.get("/persons/{person_id}/events")
async def person_events(
    person_id: str,
    role: str = "",
    limit: int = 100,
    session: AsyncSession = Depends(get_knowledge_session),
    user: CurrentUser = Depends(require_viewer),
) -> dict:
    repository = KnowledgeRepository(session)
    items = await repository.person_events(
        person_id, role=role, limit=min(max(limit, 1), 200),
        visibility=VisibilityResolver(user),
    )
    if not items:
        found = await repository.list_persons(
            keyword=person_id, limit=1, visibility=VisibilityResolver(user)
        )
        if not found:
            raise HTTPException(status_code=404, detail="人物不存在")
    return {"code": 0, "message": "ok", "data": {"items": items, "count": len(items)}}
