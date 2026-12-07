"""M4 图谱、复核工作台与导出接口测试。"""

from __future__ import annotations

import time

import sqlite3
from fastapi.testclient import TestClient

from app.config import get_settings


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


def test_graph_event_center_has_evidenced_edges(client: TestClient) -> None:
    headers = _headers(client)
    events = client.get("/api/v1/events?limit=1", headers=headers).json()["data"]["items"]
    if not events:
        return
    event_id = events[0]["event_id"]
    response = client.get(
        f"/api/v1/graph?center={event_id}&type=event&depth=1", headers=headers
    )
    assert response.status_code == 200
    data = response.json()["data"]
    assert {"nodes", "edges", "truncated"} <= set(data)
    assert any(node["id"] == event_id for node in data["nodes"])
    for edge in data["edges"]:
        assert "evidence_quote" in edge and "source_url" in edge


def test_graph_depth2_performance(client: TestClient) -> None:
    headers = _headers(client)
    events = client.get("/api/v1/events?limit=1", headers=headers).json()["data"]["items"]
    if not events:
        return
    started = time.perf_counter()
    response = client.get(
        f"/api/v1/graph?center={events[0]['event_id']}&depth=2", headers=headers
    )
    elapsed = time.perf_counter() - started
    assert response.status_code == 200
    assert elapsed < 2.0, f"depth-2 子图耗时 {elapsed:.2f}s"


def test_person_center_graph(client: TestClient) -> None:
    headers = _headers(client)
    persons = client.get("/api/v1/persons?limit=1", headers=headers).json()["data"]["items"]
    if not persons:
        return
    response = client.get(
        f"/api/v1/graph?center={persons[0]['person_id']}&type=person&depth=2",
        headers=headers,
    )
    assert response.status_code == 200
    assert "nodes" in response.json()["data"]


def test_review_queue_requires_editor(client: TestClient) -> None:
    assert client.get("/api/v1/review").status_code == 401
    headers = _headers(client)
    response = client.get("/api/v1/review?limit=5", headers=headers)
    assert response.status_code == 200
    assert response.json()["code"] == 0


def test_review_decision_writes_back(client: TestClient) -> None:
    headers = _headers(client)
    items = client.get("/api/v1/review?limit=200", headers=headers).json()["data"]["items"]
    target = next((item for item in items if item["item_type"] == "participant"), None)
    if not target:
        return
    response = client.post(
        f"/api/v1/review/{target['item_id']}/decision",
        json={"decision": "accepted", "role": "负责人", "role_tier": "主责"},
        headers=headers,
    )
    assert response.status_code == 200
    assert response.json()["data"]["decision"] == "accepted"

    connection = sqlite3.connect(get_settings().knowledge_db_path)
    try:
        row = connection.execute(
            "SELECT decision FROM review_queue WHERE item_id = ?", (target["item_id"],)
        ).fetchone()
        assert row and row[0] == "accepted"
        count = connection.execute(
            "SELECT COUNT(*) FROM event_participants WHERE role = '负责人'"
        ).fetchone()[0]
        assert count >= 1
    finally:
        connection.close()


def test_export_csv_and_jsonl(client: TestClient) -> None:
    headers = _headers(client)
    csv_response = client.get("/api/v1/export?kind=events&format=csv&confirm=true", headers=headers)
    assert csv_response.status_code == 200
    assert "text/csv" in csv_response.headers["content-type"]
    assert "event_id" in csv_response.text[:200]
    jsonl_response = client.get("/api/v1/export?kind=events&format=jsonl&confirm=true", headers=headers)
    assert jsonl_response.status_code == 200
    assert "application/x-ndjson" in jsonl_response.headers["content-type"]
