"""事件发现、规范标题与稳定 ID。"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from difflib import SequenceMatcher
import json
import re

from .classifier import canonical_title, stable_event_id
from .dates import DateExtraction

TEMPLATE_WORDS = re.compile(r"(通知|公告|公示|通报|报告|名单|安排|方案|总结|计划)")


@dataclass
class ExtractedEvent:
    event_id: str
    canonical_title: str
    category: str
    topic_tags: list[str]
    series_id: str | None
    start_date: str | None
    end_date: str | None
    date_precision: str
    date_basis: str
    date_candidates: list[dict]
    importance: str
    summary: str
    source_theme: str
    source_id: int
    source_url: str
    confidence: float
    source_count: int = 1


IMPORTANCE_KEYWORDS = {
    "S": ["校庆", "50周年", "五十周年", "国家级", "省级", "世赛", "世界技能", "揭牌", "签约"],
    "A": ["一等奖", "冠军", "金牌", "表彰", "荣获", "授牌", "基地", "工作室", "技能大师"],
}


def importance_of(text: str) -> str:
    for level in ("S", "A"):
        if any(word in text for word in IMPORTANCE_KEYWORDS[level]):
            return level
    return "B"


def make_event(
    *,
    title: str,
    summary: str,
    theme: str,
    article_id: int,
    source_url: str,
    dates: DateExtraction,
    category: str,
    tags: list[str],
    series: str | None,
    confidence: float,
) -> ExtractedEvent:
    canonical = canonical_title(title) or (title or "").strip()[:60]
    event_id = stable_event_id(canonical, series, dates.event_year)
    return ExtractedEvent(
        event_id=event_id,
        canonical_title=canonical,
        category=category,
        topic_tags=tags,
        series_id=series,
        start_date=dates.start_date,
        end_date=dates.end_date,
        date_precision=dates.precision,
        date_basis=dates.basis,
        date_candidates=dates.candidates,
        importance=importance_of(f"{title} {summary}"),
        summary=summary[:300],
        source_theme=theme,
        source_id=article_id,
        source_url=source_url,
        confidence=confidence,
    )


def title_similarity(left: str, right: str) -> float:
    return SequenceMatcher(None, left, right).ratio()


def days_apart(left: str | None, right: str | None) -> int | None:
    if not left or not right:
        return None
    try:
        first = date.fromisoformat(left[:10])
        second = date.fromisoformat(right[:10])
    except ValueError:
        return None
    return abs((first - second).days)


def should_merge(left: ExtractedEvent, right: ExtractedEvent) -> bool:
    """标题相似度 ≥0.7 + 时间差 ≤30 天 + 同系列或同类别。"""
    similarity = title_similarity(left.canonical_title, right.canonical_title)
    if similarity < 0.7:
        return False
    gap = days_apart(left.start_date, right.start_date)
    if gap is not None and gap > 30:
        return False
    return bool(
        (left.series_id and left.series_id == right.series_id)
        or left.category == right.category
    )


def as_json_tags(tags: list[str]) -> str:
    return json.dumps(tags, ensure_ascii=False)
