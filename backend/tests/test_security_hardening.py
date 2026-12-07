"""代码审查整改的回归测试：Cookie 会话、后台任务、复核幂等、链接安全。"""

from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.config import get_settings
from app.database import get_knowledge_sessionmaker
from app.repositories.knowledge import KnowledgeRepository
from app.sanitizer import sanitize_html
from app.security import ACCESS_COOKIE


def _headers(client: TestClient) -> dict:
    response = client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": get_settings().initial_admin_password},
    )
    assert response.status_code == 200
    client.cookies.clear()
    return {"Authorization": f"Bearer {response.json()['data']['access_token']}"}


def test_cookie_based_session(client: TestClient) -> None:
    response = client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": get_settings().initial_admin_password},
    )
    assert response.status_code == 200
    assert ACCESS_COOKIE in client.cookies
    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.json()["data"]["role"] == "admin"
    assert client.post("/api/v1/auth/logout").status_code == 200
    assert client.get("/api/v1/auth/me").status_code == 401


def test_login_failure_is_audited(client: TestClient) -> None:
    before = None
    response = client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": "definitely-wrong"},
    )
    assert response.status_code == 401
    import sqlite3
    conn = sqlite3.connect(get_settings().knowledge_db_path)
    after = conn.execute(
        "SELECT COUNT(*) FROM audit_logs WHERE action = 'login_failed'"
    ).fetchone()[0]
    conn.close()
    assert after >= 1


def test_background_sync_job(client: TestClient) -> None:
    headers = _headers(client)
    response = client.post(
        "/api/v1/sync/run",
        json={"dry_run": True, "themes": ["不存在的主题"], "background": True},
        headers=headers,
    )
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["status"] == "accepted"
    run_id = data["run_id"]
    for _ in range(50):
        job = client.get(f"/api/v1/sync/jobs/{run_id}", headers=headers).json()["data"]
        if job["status"] in ("done", "failed"):
            break
        time.sleep(0.05)
    assert job["status"] == "done", job.get("error")
    assert job["result"]["totals"]["added"] == 0


def test_decided_review_cannot_be_changed(client: TestClient) -> None:
    headers = _headers(client)
    import sqlite3
    conn = sqlite3.connect(get_settings().knowledge_db_path)
    row = conn.execute(
        "SELECT item_id FROM review_queue WHERE decision = 'pending' LIMIT 1"
    ).fetchone()
    if not row:
        conn.close()
        pytest.skip("无待复核项")
    item_id = row[0]
    conn.close()

    first = client.post(
        f"/api/v1/review/{item_id}/decision",
        json={"decision": "rejected"},
        headers=headers,
    )
    assert first.status_code == 200
    second = client.post(
        f"/api/v1/review/{item_id}/decision",
        json={"decision": "accepted"},
        headers=headers,
    )
    assert second.status_code == 409

    conn = sqlite3.connect(get_settings().knowledge_db_path)
    conn.execute(
        "UPDATE review_queue SET decision='pending' WHERE item_id=?", (item_id,)
    )
    conn.commit()
    conn.close()


@pytest.mark.asyncio
async def test_participant_review_status_is_preserved() -> None:
    event_id = f"evt-{int(time.time() * 1000)}"
    person_id = f"per-{int(time.time() * 1000)}"
    async with get_knowledge_sessionmaker()() as session:
        repo = KnowledgeRepository(session)
        try:
            await repo.upsert_person(person_id, "审查测试人物", "测试处")
            for _ in range(2):
                await repo.add_participant(
                    event_id, person_id, "负责人", "主责", "证据", "", 0.9
                )
                await session.commit()
            await session.execute(
                text(
                    "UPDATE event_participants SET status='confirmed' "
                    "WHERE event_id=:e AND person_id=:p"
                ),
                {"e": event_id, "p": person_id},
            )
            await session.commit()
            await repo.add_participant(
                event_id, person_id, "负责人", "主责", "新证据", "", 0.95
            )
            await session.commit()
            status = (
                await session.execute(
                    text(
                        "SELECT status FROM event_participants "
                        "WHERE event_id=:e AND person_id=:p"
                    ),
                    {"e": event_id, "p": person_id},
                )
            ).scalar()
            assert status == "confirmed"
        finally:
            await session.execute(
                text("DELETE FROM event_participants WHERE event_id=:e"), {"e": event_id}
            )
            await session.execute(
                text("DELETE FROM persons WHERE person_id=:p"), {"p": person_id}
            )
            await session.commit()


def test_sanitizer_adds_rel_to_external_links() -> None:
    html = sanitize_html('<a href="https://example.com" target="_blank">外部</a>')
    assert "noopener" in html and "noreferrer" in html


def test_review_filters_and_rule_batch(client: TestClient) -> None:
    headers = _headers(client)
    listing = client.get("/api/v1/review?limit=5", headers=headers)
    assert listing.status_code == 200
    data = listing.json()["data"]
    assert "total" in data and data["count"] <= 5

    no_match = client.post(
        "/api/v1/review/batch",
        json={"decision": "rejected", "reason": "__never_match__", "limit": 10},
        headers=headers,
    )
    assert no_match.status_code == 200
    assert no_match.json()["data"] == {"accepted": 0, "skipped": 0}

    invalid = client.post(
        "/api/v1/review/batch",
        json={"decision": "maybe", "limit": 1},
        headers=headers,
    )
    assert invalid.status_code == 400
