"""公开健康检查端点。"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Request

from ...config import get_settings

router = APIRouter()


@router.get("/health")
async def health(request: Request) -> dict:
    settings = get_settings()
    db_path = settings.knowledge_db_path
    def count_themes() -> int:
        archives = settings.archives_root
        if not archives.is_dir():
            return 0
        return sum(
            1
            for d in archives.iterdir()
            if d.is_dir() and any((d / "db").glob("*.sqlite3"))
        )

    archive_count = await asyncio.to_thread(count_themes)
    return {
        "status": "ok" if db_path.is_file() else "degraded",
        "version": request.app.version,
        "service": "jingwei",
        "knowledge_db": str(db_path),
        "knowledge_db_ready": db_path.is_file(),
        "archive_themes": archive_count,
    }
