"""摘要任务统计口径回归测试。

写库失败时 generated 与 by_theme/by_profile 必须同步不递增，
否则报告里分项之和会大于 generated，且 limit 判断会被错误推进。
"""
from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace

from app.domain.extraction.persons import RosterIndex
from app.services.llm import SummaryResult, source_fingerprint
from app.services.summary import SummaryGenerationService


class StubArchive:
    def list_themes(self):
        return [SimpleNamespace(slug="stub_theme", name="桩主题")]

    def iter_documents(self, theme):
        return [{"id": 1, "title": "桩标题", "content_text": "桩正文"}]


class StubKnowledge:
    def __init__(self, *, fail_save: bool) -> None:
        self.fail_save = fail_save
        self.session = SimpleNamespace(
            commit=self._commit, rollback=self._rollback
        )
        self.commits = 0
        self.rollbacks = 0

    async def _commit(self) -> None:
        self.commits += 1

    async def _rollback(self) -> None:
        self.rollbacks += 1

    async def get_llm_config(self) -> dict:
        return {"provider": "qwen_local", "qwen_model": "stub"}

    async def list_themes(self) -> list[dict]:
        return [{"theme": "stub_theme", "enabled": True}]

    async def list_prompt_profiles(self) -> list[dict]:
        return [{"profile_id": "school_event", "version": 1,
                 "template": "{title}\n{text}", "domain": "event"}]

    async def list_prompt_profile_rules(self) -> list[dict]:
        return []

    async def get_summary_state(self, event_id: str) -> dict:
        return {"summary_model": "", "summary_source_sha256": ""}

    async def save_summary_version(self, **kwargs) -> None:
        if self.fail_save:
            raise RuntimeError("database is locked")

    async def save_llm_summary(self, *args, **kwargs) -> None:
        if self.fail_save:
            raise RuntimeError("database is locked")


class StubLLM:
    def __init__(self, config):
        self.config = config

    def summarize(self, title: str, body: str, profile=None) -> SummaryResult:
        return SummaryResult(
            summary="桩摘要", points=["要点"], provider="qwen_local",
            model="stub", elapsed=0.01,
            source_sha256=source_fingerprint(title, body),
        )


def _run(fail_save: bool) -> dict:
    async def main() -> dict:
        import app.services.summary as summary_module
        original = summary_module.LLMService
        summary_module.LLMService = StubLLM
        try:
            service = SummaryGenerationService(
                StubArchive(),  # type: ignore[arg-type]
                StubKnowledge(fail_save=fail_save),  # type: ignore[arg-type]
                RosterIndex(Path("nonexistent_roster.csv")),
                SimpleNamespace(),  # type: ignore[arg-type]
            )
            return await service.generate(limit=1, dry_run=False)
        finally:
            summary_module.LLMService = original

    return asyncio.run(main())


def test_write_failure_does_not_inflate_counts() -> None:
    result = _run(fail_save=True)
    assert result["generated"] == 0
    assert result["by_theme"] == {}
    assert result["by_profile"] == {}
    assert result["failed"] == 1
    assert sum(result["by_theme"].values()) == result["generated"]


def test_write_success_counts_consistently() -> None:
    result = _run(fail_save=False)
    assert result["generated"] == 1
    assert result["by_theme"] == {"stub_theme": 1}
    assert sum(result["by_theme"].values()) == result["generated"]
    assert sum(result["by_profile"].values()) == result["generated"]
