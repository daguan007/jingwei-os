"""名册查询与部门变更轨迹端点。"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from ...database import get_knowledge_session
from ...deps import CurrentUser, require_viewer
from ...repositories.knowledge import KnowledgeRepository

router = APIRouter()


@router.get("/roster")
async def roster_entries(
    dept: str = "",
    name: str = "",
    limit: int = 100,
    session: AsyncSession = Depends(get_knowledge_session),
    _user: CurrentUser = Depends(require_viewer),
) -> dict:
    items = await KnowledgeRepository(session).roster_entries(
        dept=dept, name=name, limit=min(max(limit, 1), 200)
    )
    return {"code": 0, "message": "ok", "data": {"items": items, "count": len(items)}}


@router.get("/roster/changes")
async def roster_changes(
    status: str = "",
    limit: int = 100,
    session: AsyncSession = Depends(get_knowledge_session),
    _user: CurrentUser = Depends(require_viewer),
) -> dict:
    items = await KnowledgeRepository(session).dept_changes(
        status=status, limit=min(max(limit, 1), 200)
    )
    return {"code": 0, "message": "ok", "data": {"items": items, "count": len(items)}}
