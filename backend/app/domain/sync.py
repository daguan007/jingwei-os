"""增量同步与全量对账。

稳定键 = 归档记录的 ``source_url``（数据库自增 id 在整库重建时会变化）。
变更判定 = 标题 + 发布者 + 发布时间 + 正文哈希的组合指纹，逐篇比对。
四类变更：新增 / 正文或元数据变更 / 源文档失效 / 无变化。
只有 registered 且 enabled=1 的主题参与正式同步；新发现主题自动登记但默认禁用。
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime

from ..config import Settings, relativize_archive_path
from ..repositories.archive import ArchiveRepository, Theme
from ..repositories.knowledge import KnowledgeRepository
from .extraction.events import ExtractedEvent
from .extraction.persons import RosterIndex
from .extraction.pipeline import ExtractionPipeline
from .extraction.relations import build_relations


@dataclass
class ThemeSyncResult:
    theme: str
    evidence_tier: str = ""
    added: int = 0
    changed: int = 0
    orphaned: int = 0
    unchanged: int = 0
    review_added: int = 0


@dataclass
class SyncReport:
    run_id: str
    started_at: str
    dry_run: bool = False
    themes: list[ThemeSyncResult] = field(default_factory=list)
    skipped: list[dict] = field(default_factory=list)
    relations_added: int = 0
    finished_at: str = ""

    def as_dict(self) -> dict:
        return {
            "run_id": self.run_id,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "dry_run": self.dry_run,
            "themes": [vars(item) for item in self.themes],
            "skipped": self.skipped,
            "relations_added": self.relations_added,
            "totals": {
                key: sum(getattr(item, key) for item in self.themes)
                for key in ("added", "changed", "orphaned", "unchanged", "review_added")
            },
        }


def document_fingerprint(doc: dict) -> str:
    """组合指纹：正文哈希 + 关键元数据，避免元数据修订被漏检。"""
    parts = (
        doc.get("title") or "",
        doc.get("publisher") or "",
        doc.get("publish_time") or "",
        doc.get("content_sha256") or "",
    )
    return hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()


class SyncService:
    def __init__(
        self,
        archive: ArchiveRepository,
        knowledge: KnowledgeRepository,
        roster: RosterIndex,
        settings: Settings,
        *,
        dry_run: bool = False,
    ):
        self.archive = archive
        self.knowledge = knowledge
        self.roster = roster
        self.settings = settings
        self.dry_run = dry_run
        self.pipeline = ExtractionPipeline(archive, roster)

    async def sync(self, themes: list[str] | None = None) -> SyncReport:
        report = SyncReport(
            run_id=getattr(self, "run_id_override", None) or uuid.uuid4().hex,
            started_at=datetime.now().isoformat(timespec="seconds"),
            dry_run=self.dry_run,
        )
        registry = {row["theme"]: row for row in await self.knowledge.list_themes()}
        seen_events: dict[str, ExtractedEvent] = {}

        for theme in self.archive.list_themes():
            if themes and theme.slug not in themes:
                continue

            registered = registry.get(theme.slug)
            if registered is None:
                # 新主题先登记但保持禁用：先试运行、抽检，再人工启用
                await self.knowledge.register_theme(
                    theme.slug, theme.name,
                    relativize_archive_path(theme.db_path), "generic",
                    enabled=False, evidence_tier="S",
                )
                report.skipped.append({
                    "theme": theme.slug,
                    "reason": "新发现主题已登记但未启用，请先试运行并人工启用",
                })
                continue
            if not registered["enabled"]:
                report.skipped.append({
                    "theme": theme.slug,
                    "reason": "主题 enabled=0，未参与同步",
                })
                continue

            result = await self.sync_theme(
                theme, report.run_id, seen_events,
                registered.get("evidence_tier") or "S",
            )
            report.themes.append(result)

        if not self.dry_run and seen_events:
            report.relations_added = await self._build_relations(seen_events)

        report.finished_at = datetime.now().isoformat(timespec="seconds")
        await self.knowledge.session.commit()

        export_dir = self.settings.exports_dir
        export_dir.mkdir(parents=True, exist_ok=True)
        filename = "sync_report_dryrun.json" if self.dry_run else "sync_report.json"
        (export_dir / filename).write_text(
            json.dumps(report.as_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return report

    async def sync_theme(
        self, theme: Theme, run_id: str, seen_events: dict[str, ExtractedEvent],
        evidence_tier: str = "S",
    ) -> ThemeSyncResult:
        result = ThemeSyncResult(theme=theme.slug, evidence_tier=evidence_tier)
        # 21k 行完整正文的 fetchall 放到线程池，避免阻塞事件循环
        documents = await asyncio.to_thread(self.archive.iter_documents, theme)
        state = await self.knowledge.source_state(theme.slug)
        current_keys: set[str] = set()

        for doc in documents:
            # 稳定键：source_url 在所有归档库中唯一且跨重建稳定
            doc_key = doc.get("source_url") or ""
            if not doc_key:
                continue
            current_keys.add(doc_key)
            sha = document_fingerprint(doc)
            crawled = doc.get("crawled_at") or ""
            existing = state.get(doc_key)

            if existing is None:
                result.added += 1
                if not self.dry_run:
                    result.review_added += await self._extract(
                        doc, theme, seen_events, evidence_tier
                    )
            elif existing.get("content_sha256") != sha:
                result.changed += 1
                if not self.dry_run:
                    result.review_added += await self._extract(
                        doc, theme, seen_events, evidence_tier
                    )
            else:
                result.unchanged += 1

            if not self.dry_run:
                await self.knowledge.upsert_source_state(
                    theme.slug, doc_key, sha, crawled, run_id
                )

        for missing in set(state) - current_keys:
            result.orphaned += 1
            if not self.dry_run:
                await self.knowledge.mark_orphan(theme.slug, missing)

        if not self.dry_run:
            latest_crawled = max(
                (doc.get("crawled_at") or "" for doc in documents), default=""
            )
            await self.knowledge.set_source_meta(
                theme.slug, run_id=run_id, crawled_at=latest_crawled or None,
                incremental=True,
            )
        return result

    async def _extract(
        self, doc: dict, theme: Theme, seen_events: dict[str, ExtractedEvent],
        evidence_tier: str = "S",
    ) -> int:
        from .extraction.pipeline import PipelineResult

        pipeline_result = PipelineResult(run_id=uuid.uuid4().hex)
        await self.pipeline._process(
            doc, theme, self.knowledge, pipeline_result, seen_events,
            evidence_tier=evidence_tier,
        )
        return pipeline_result.review_items

    async def _build_relations(self, seen_events: dict[str, ExtractedEvent]) -> int:
        """为本次涉及的事件补关联边；关系 ID 确定，重复同步不会产生重复边。"""
        groups: dict[str, list[ExtractedEvent]] = {}
        for event in seen_events.values():
            groups.setdefault(event.series_id or f"__{event.category}", []).append(event)

        added = 0
        for group in groups.values():
            for relation in build_relations(group[:80]):
                relation["relation_id"] = hashlib.sha256(
                    "|".join(
                        (relation["from_event"], relation["to_event"], relation["relation_type"])
                    ).encode("utf-8")
                ).hexdigest()[:32]
                if await self.knowledge.add_relation_if_missing(relation):
                    added += 1
        return added

    async def reconcile(self) -> dict:
        """全量对账：比较事件 ID 集合，而不只是数量。"""
        if self.dry_run:
            raise ValueError("对账不能在 dry-run 模式下运行")
        expected: set[str] = set()
        for theme in self.archive.list_themes():
            docs = await asyncio.to_thread(self.archive.iter_documents, theme)
            for doc in docs:
                expected.add(self.pipeline.event_id_for(doc, theme))
        from sqlalchemy import text

        actual = {
            row[0]
            for row in (
                await self.knowledge.session.execute(
                    text("SELECT event_id FROM events WHERE status <> 'archived'")
                )
            ).fetchall()
        }
        difference = len(expected ^ actual)
        rate = difference / max(len(expected), 1)
        result = {
            "expected_events": len(expected),
            "actual_events": len(actual),
            "difference": difference,
            "missing_ids": sorted(expected - actual)[:20],
            "extra_ids": sorted(actual - expected)[:20],
            "difference_rate": round(rate, 4),
            "threshold": self.settings.reconcile_threshold,
            "alert": rate > self.settings.reconcile_threshold,
            "checked_at": datetime.now().isoformat(timespec="seconds"),
        }
        export_dir = self.settings.exports_dir
        export_dir.mkdir(parents=True, exist_ok=True)
        (export_dir / "reconcile_report.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return result
