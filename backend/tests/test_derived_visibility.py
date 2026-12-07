"""事件/人物/图谱派生可见性测试。"""
from __future__ import annotations

import sqlite3
import uuid

from app.config import get_settings
from app.security import create_access_token


def _admin_headers(client) -> dict:
    login = client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": get_settings().initial_admin_password},
    )
    assert login.status_code == 200
    return {}


def test_theme_hidden_hides_events_persons_graph(client) -> None:
    settings = get_settings()
    headers = _admin_headers(client)
    events = client.get("/api/v1/events?limit=5", headers=headers).json()["data"]["items"]
    assert events
    event_id = events[0]["event_id"]

    conn = sqlite3.connect(str(settings.knowledge_db_path))
    theme = conn.execute(
        "SELECT theme FROM event_occurrences WHERE event_id=? LIMIT 1", (event_id,)
    ).fetchone()[0]
    viewer_id = uuid.uuid4().hex
    conn.execute(
        "INSERT OR REPLACE INTO users "
        "(user_id, username, password_hash, role, disabled, created_at) "
        "VALUES (?, ?, ?, 'viewer', 0, datetime('now'))",
        (viewer_id, "derived_viewer", "x"),
    )
    conn.commit()
    conn.close()
    token = create_access_token(
        subject=viewer_id, role="viewer", username="derived_viewer"
    )[0]
    viewer_headers = {"Authorization": f"Bearer {token}"}

    assert client.post(
        "/api/v1/admin/materials/theme-visibility", headers=headers,
        json={"theme": theme, "visible": False, "note": "派生测试隐藏"},
    ).status_code == 200

    assert client.get(
        f"/api/v1/events?theme={theme}&limit=5", headers=viewer_headers
    ).json()["data"]["total"] == 0
    assert client.get(
        f"/api/v1/events/{event_id}", headers=viewer_headers
    ).status_code == 404

    graph = client.get(
        "/api/v1/graph", headers=viewer_headers,
        params={"center": event_id, "type": "event", "depth": 1},
    )
    assert graph.status_code == 200
    assert graph.json()["data"]["nodes"] == []


def test_derived_helper_endpoints_public(client) -> None:
    assert client.get("/api/v1/summary-models").status_code == 200
    assert client.get("/api/v1/relations?limit=1").status_code == 200
