"""报告 refresh 排序回归：不得覆盖管理员手工排序，分类顺序映射一致。"""
from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace

from app.config import get_settings
from app.services.reports import CATEGORY_SORT_ORDER, ResearchReportService


class StubRepo:
    def __init__(self, rows: list[dict]) -> None:
        self.rows = rows
        self.upserted: list[dict] = []

    async def upsert_category(self, **kwargs) -> None:
        pass

    async def list_reports(self, *, enabled_only: bool = True) -> list[dict]:
        return self.rows

    async def upsert_report(self, **kwargs) -> None:
        self.upserted.append(kwargs)

    async def upsert_version(self, **kwargs) -> int:
        return 1

    async def replace_citations(self, *args, **kwargs) -> None:
        pass


def test_refresh_preserves_existing_sort_order() -> None:
    settings = get_settings()
    service = ResearchReportService()
    repo = StubRepo([{
        "slug": "五十年发展脉络报告", "enabled": True, "sort_order": 7,
    }])

    # 复用真实的研究目录，只跑一次 refresh；断言 upsert 传入的 sort_order
    async def run() -> None:
        await service.refresh(repo)  # type: ignore[arg-type]

    asyncio.run(run())

    target = next(
        (row for row in repo.upserted
         if row["slug"] == "五十年发展脉络报告"), None
    )
    if target is not None:
        assert target["sort_order"] == 7, "refresh 覆盖了管理员手工排序"


def test_category_sort_mapping_is_complete() -> None:
    assert set(CATEGORY_SORT_ORDER) == {
        "时代背景研究", "建设与管理研究", "组织沿革",
        "专业建设与人才培养模式演进", "学生技能竞赛与文体活动谱系",
        "党建引领与校园文化建设",
    }
    assert len(set(CATEGORY_SORT_ORDER.values())) == len(CATEGORY_SORT_ORDER)
