"""局部子图端点。"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from ...database import get_knowledge_session
from ...deps import CurrentUser, require_viewer
from ...repositories.knowledge import KnowledgeRepository
from ...services.visibility import VisibilityResolver

router = APIRouter()


@router.get("/graph")
async def graph(
    center: str,
    type: str = "event",
    depth: int = 1,
    limit: int = 200,
    session: AsyncSession = Depends(get_knowledge_session),
    user: CurrentUser = Depends(require_viewer),
) -> dict:
    result = await KnowledgeRepository(session).get_graph(
        center,
        center_type=type if type in ("event", "person") else "event",
        depth=depth,
        limit=min(max(limit, 1), 200),
        visibility=VisibilityResolver(user),
    )
    return {"code": 0, "message": "ok", "data": result}
