"""增量同步加固测试：组合指纹、启用校验、source_count 幂等。"""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.database import get_knowledge_sessionmaker
from app.domain.extraction.events import ExtractedEvent
from app.domain.sync import document_fingerprint
from app.repositories.knowledge import KnowledgeRepository
from sqlalchemy import text


def _headers(client: TestClient) -> dict:
    response = client.post(
        "/api/v1/auth/login",
        json={
            "username": "admin",
            "password": get_settings().initial_admin_password,
        },
    )
    assert response.status_code == 200
    client.cookies.clear()  # 登录后 HttpOnly Cookie 会留在 TestClient 中，需清除以测试匿名场景
    return {"Authorization": f"Bearer {response.json()['data']['access_token']}"}


def test_fingerprint_includes_metadata() -> None:
    doc = {
        "title": "原标题", "publisher": "校办", "publish_time": "2020-01-01",
        "content_sha256": "abc",
    }
    assert document_fingerprint(doc) == document_fingerprint(dict(doc))
    changed = {**doc, "title": "修订标题"}
    assert document_fingerprint(changed) != document_fingerprint(doc)
    changed_body = {**doc, "content_sha256": "def"}
    assert document_fingerprint(changed_body) != document_fingerprint(doc)


def test_disabled_theme_is_skipped(client: TestClient) -> None:
    """真实存在的主题被禁用时，同步应跳过并记录原因。"""
    headers = _headers(client)
    slug = "校务公开"  # 必须是归档目录中可发现的主题
    try:
        client.post(
            "/api/v1/themes/register",
            json={"theme": slug, "name": slug, "enabled": False},
            headers=headers,
        )
        response = client.post(
            "/api/v1/sync/run",
            json={"dry_run": True},
            headers=headers,
        )
        assert response.status_code == 200
        payload = response.json()["data"]
        assert any(
            item["theme"] == slug and "enabled=0" in item["reason"]
            for item in payload["skipped"]
        )
    finally:
        client.post(
            "/api/v1/themes/register",
            json={"theme": slug, "name": slug, "enabled": True},
            headers=headers,
        )


@pytest.mark.asyncio
async def test_source_count_follows_occurrence_insertion() -> None:
    event_id = f"test-{uuid.uuid4().hex[:12]}"
    source_url = f"https://example.invalid/test/{event_id}"
    event = ExtractedEvent(
        event_id=event_id, canonical_title="幂等测试事件", category="测试",
        topic_tags=[], series_id=None, start_date="2020-01-01", end_date=None,
        date_precision="day", date_basis="test", date_candidates=[],
        importance="C", summary="", source_theme="测试", source_id=0,
        source_url=source_url, confidence=0.8,
    )
    async with get_knowledge_sessionmaker()() as session:
        repo = KnowledgeRepository(session)
        try:
            assert await repo.upsert_event(event) is True
            assert await repo.upsert_event(event) is False  # 既有事件不递增
            assert await repo.add_occurrence(
                event_id, "测试", 0, source_url, "证据", 0.8
            ) is True
            assert await repo.add_occurrence(
                event_id, "测试", 0, source_url, "证据", 0.8
            ) is False
            await session.commit()
            count = (
                await session.execute(
                    text("SELECT source_count FROM events WHERE event_id = :id"),
                    {"id": event_id},
                )
            ).scalar()
            assert count == 1

            # 重复失效只扣减一次
            await repo.mark_orphan("测试", source_url)
            await repo.mark_orphan("测试", source_url)
            await session.commit()
            count = (
                await session.execute(
                    text("SELECT source_count FROM events WHERE event_id = :id"),
                    {"id": event_id},
                )
            ).scalar()
            assert count == 0
        finally:
            await session.execute(
                text("DELETE FROM event_occurrences WHERE event_id = :id"), {"id": event_id}
            )
            await session.execute(
                text("DELETE FROM events WHERE event_id = :id"), {"id": event_id}
            )
            await session.execute(
                text("DELETE FROM source_state WHERE doc_key = :key"), {"key": source_url}
            )
            await session.commit()
