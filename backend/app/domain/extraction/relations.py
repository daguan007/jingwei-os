"""关联边构建：series_of / contains / same_as / co_occurs。"""

from __future__ import annotations

import hashlib

from .events import ExtractedEvent, days_apart, title_similarity


def make_relation(
    from_event: str, to_event: str, relation_type: str, confidence: float,
    evidence: str, source_url: str,
) -> dict:
    stable_id = hashlib.sha256(
        "|".join((from_event, to_event, relation_type)).encode("utf-8")
    ).hexdigest()[:32]
    return {
        "relation_id": stable_id,
        "from_event": from_event,
        "to_event": to_event,
        "relation_type": relation_type,
        "confidence": confidence,
        "evidence_quote": evidence[:300],
        "source_url": source_url,
        "status": "auto" if confidence >= 0.8 else "pending",
    }


def build_relations(events: list[ExtractedEvent]) -> list[dict]:
    """批量构建事件间关联；弱关联标 pending，进入复核队列。"""
    relations: list[dict] = []
    for index, event in enumerate(events):
        for other in events[index + 1 :]:
            if event.event_id == other.event_id:
                continue
            similarity = title_similarity(event.canonical_title, other.canonical_title)
            gap = days_apart(event.start_date, other.start_date)
            if event.series_id and event.series_id == other.series_id:
                relations.append(
                    make_relation(
                        event.event_id, other.event_id, "series_of", 0.85,
                        f"同系列：{event.series_id}", event.source_url,
                    )
                )
            elif similarity >= 0.7 and (gap is None or gap <= 30):
                relations.append(
                    make_relation(
                        event.event_id, other.event_id, "same_as", similarity,
                        f"标题相似度 {similarity:.2f}", event.source_url,
                    )
                )
    return relations
