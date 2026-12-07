#!/usr/bin/env python3
"""运行事件抽取流水线（批量/小样）。

用法：
    .venv/Scripts/python.exe scripts/run_extraction.py --themes 校务公开 --limit 50
    .venv/Scripts/python.exe scripts/run_extraction.py   # 全量五主题
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

from app.database import get_knowledge_engine, get_knowledge_sessionmaker  # noqa: E402
from app.domain.extraction.pipeline import ExtractionPipeline  # noqa: E402
from app.repositories.knowledge import KnowledgeRepository  # noqa: E402


async def run(themes: list[str] | None, limit: int | None) -> None:
    pipeline = ExtractionPipeline.from_settings(
        themes=themes, limit_per_theme=limit
    )
    # 确保引擎已初始化（首次运行建目录）
    get_knowledge_engine()
    async with get_knowledge_sessionmaker()() as session:
        result = await pipeline.run(KnowledgeRepository(session))
    print(f"run_id        : {result.run_id}")
    print(f"processed     : {result.processed}")
    print(f"events new    : {result.events_new}")
    print(f"events known  : {result.events_existing}")
    print(f"occurrences   : {result.occurrences}")
    print(f"participants  : {result.participants}")
    print(f"review items  : {result.review_items}")
    print(f"relations     : {result.relations}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--themes", nargs="*", default=None, help="限定主题 slug（目录名）"
    )
    parser.add_argument("--limit", type=int, default=None, help="每主题抽取篇数")
    args = parser.parse_args()
    asyncio.run(run(args.themes, args.limit))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
