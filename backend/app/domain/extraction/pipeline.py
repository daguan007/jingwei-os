"""事件抽取流水线编排：文档 → 时间/分类/事件/人物 → 事件库 + 复核队列。"""

from __future__ import annotations

import uuid
from collections import Counter
from dataclasses import dataclass
from datetime import datetime

from ...config import get_settings
from ...repositories.archive import ArchiveRepository, Theme
from ...repositories.knowledge import KnowledgeRepository
from .classifier import canonical_title, classify, detect_series, stable_event_id
from .dates import normalize_dates
from .events import ExtractedEvent, make_event
from .persons import RosterIndex, role_for, scan_unlisted
from .relations import build_relations

RULE_VERSION = "m3-rule-20261128"
BATCH_COMMIT = 100


@dataclass
class PipelineResult:
    run_id: str
    processed: int = 0
    events_new: int = 0
    events_existing: int = 0
    occurrences: int = 0
    participants: int = 0
    review_items: int = 0
    relations: int = 0


class ExtractionPipeline:
    def __init__(
        self,
        archive: ArchiveRepository,
        roster: RosterIndex,
        *,
        themes: list[str] | None = None,
        limit_per_theme: int | None = None,
    ):
        self.archive = archive
        self.roster = roster
        self.themes = themes
        self.limit_per_theme = limit_per_theme

    async def run(self, knowledge: KnowledgeRepository) -> PipelineResult:
        result = PipelineResult(run_id=uuid.uuid4().hex)
        started = datetime.now().isoformat(timespec="seconds")
        seen_events: dict[str, ExtractedEvent] = {}

        for theme in self.archive.list_themes():
            if self.themes and theme.slug not in self.themes:
                continue
            for doc in self.archive.iter_documents(theme, self.limit_per_theme):
                await self._process(doc, theme, knowledge, result, seen_events)
                if result.processed % BATCH_COMMIT == 0:
                    await knowledge.session.commit()

        # 同批次事件关联（按系列分组，避免 O(n²) 全库比较）
        by_series: dict[str, list[ExtractedEvent]] = {}
        for event in seen_events.values():
            key = event.series_id or f"__{event.category}"
            by_series.setdefault(key, []).append(event)
        for group in by_series.values():
            if len(group) > 80:
                group = group[:80]
            for relation in build_relations(group):
                await knowledge.add_relation(relation)
                result.relations += 1

        await knowledge.record_run(
            result.run_id,
            RULE_VERSION,
            {
                "processed": result.processed,
                "events_new": result.events_new,
                "events_existing": result.events_existing,
                "occurrences": result.occurrences,
                "participants": result.participants,
                "review_items": result.review_items,
                "relations": result.relations,
            },
            started,
            "P1 带条件门槛：名册命中高置信入库，宽正则仅进复核",
        )
        await knowledge.session.commit()
        return result

    async def _process(
        self,
        doc: dict,
        theme: Theme,
        knowledge: KnowledgeRepository,
        result: PipelineResult,
        seen_events: dict[str, ExtractedEvent],
        *,
        evidence_tier: str = "S",
    ) -> None:
        result.processed += 1
        title = (doc.get("title") or "").strip()
        body = (doc.get("content_text") or "").strip()
        text = f"{title}\n{body}"
        sample = text[:2000]

        dates = normalize_dates(text, doc.get("publish_time"))
        category, tags = classify(sample, title)
        series = detect_series(sample)
        event = make_event(
            title=title,
            summary=body[:300] or title,
            theme=theme.slug,
            article_id=int(doc["id"]),
            source_url=doc.get("source_url") or "",
            dates=dates,
            category=category,
            tags=tags,
            series=series,
            confidence=0.85,
        )

        is_new = await knowledge.upsert_event(event)
        result.events_new += int(is_new)
        result.events_existing += int(not is_new)
        seen_events.setdefault(event.event_id, event)

        await knowledge.add_occurrence(
            event.event_id,
            theme.slug,
            int(doc["id"]),
            doc.get("source_url") or "",
            title,
            0.85,
            evidence_tier=evidence_tier,
        )
        result.occurrences += 1

        # 人物：仅名册命中者可自动生成角色边
        for hit in self.roster.match(text):
            await knowledge.upsert_person(hit.person_id, hit.name, hit.dept)
            role = role_for(text, hit)
            if role:
                role_name, tier = role
                await knowledge.add_participant(
                    event.event_id, hit.person_id, role_name, tier,
                    hit.snippet, doc.get("source_url") or "", hit.confidence,
                )
                result.participants += 1
            else:
                await knowledge.enqueue_review(
                    "participant", event.event_id,
                    f"名册命中但角色未定：{hit.name}",
                    0.6, hit.snippet, doc.get("source_url") or "",
                    payload={
                        "event_id": event.event_id,
                        "person_id": hit.person_id,
                        "name": hit.name,
                        "org": hit.dept,
                        "evidence_tier": evidence_tier,
                        "source_url": doc.get("source_url") or "",
                    },
                )
                result.review_items += 1

        # 未命中名册的显式姓名候选：只进复核
        for candidate in scan_unlisted(text, self.roster):
            await knowledge.enqueue_review(
                "person", event.event_id,
                f"未命中名册：{candidate['name']}",
                candidate["confidence"], candidate["snippet"],
                doc.get("source_url") or "",
                    payload={
                        "event_id": event.event_id,
                        "name": candidate["name"],
                        "role_hint": candidate.get("role_hint", ""),
                        "evidence_tier": evidence_tier,
                        "source_url": doc.get("source_url") or "",
                    },
            )
            result.review_items += 1

    def event_id_for(self, doc: dict, theme: Theme) -> str:
        """对账用：与正式抽取完全一致的稳定 ID 计算。"""
        title = (doc.get("title") or "").strip()
        body = (doc.get("content_text") or "").strip()
        text = f"{title}\n{body}"
        dates = normalize_dates(text, doc.get("publish_time"))
        series = detect_series(text[:2000])
        canonical = canonical_title(title) or title[:60]
        return stable_event_id(canonical, series, dates.event_year)

    @classmethod
    def from_settings(cls, **kwargs) -> "ExtractionPipeline":
        settings = get_settings()
        roster_path = settings.archive_root / "事件关联研究" / "export" / "roster_unified.csv"
        return cls(
            ArchiveRepository(),
            RosterIndex(roster_path),
            **kwargs,
        )
