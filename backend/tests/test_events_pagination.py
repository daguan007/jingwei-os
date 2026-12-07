"""事件时间轴分页、摘要筛选与排序测试。"""
from __future__ import annotations

import sqlite3

from fastapi.testclient import TestClient

from app.config import get_settings


def _headers(client: TestClient) -> dict:
    response = client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": get_settings().initial_admin_password},
    )
    assert response.status_code == 200
    client.cookies.clear()
    return {"Authorization": f"Bearer {response.json()['data']['access_token']}"}


def test_events_total_and_pagination(client: TestClient) -> None:
    headers = _headers(client)
    first = client.get("/api/v1/events?limit=5&offset=0", headers=headers).json()["data"]
    second = client.get("/api/v1/events?limit=5&offset=5", headers=headers).json()["data"]
    assert first["total"] == second["total"]
    assert first["total"] > 10
    assert len(first["items"]) == 5 and len(second["items"]) == 5
    assert not ({i["event_id"] for i in first["items"]} & {i["event_id"] for i in second["items"]})


def test_only_summarized_filter(client: TestClient) -> None:
    headers = _headers(client)
    conn = sqlite3.connect(get_settings().knowledge_db_path)
    expected = conn.execute(
        "SELECT COUNT(*) FROM events WHERE summary_llm IS NOT NULL"
    ).fetchone()[0]
    conn.close()
    data = client.get(
        "/api/v1/events?only_summarized=true&limit=5", headers=headers
    ).json()["data"]
    assert data["total"] == expected
    assert all(item.get("summary_llm") for item in data["items"])


def test_sort_by_summary_time(client: TestClient) -> None:
    headers = _headers(client)
    data = client.get(
        "/api/v1/events?only_summarized=true&sort=summary&limit=5",
        headers=headers,
    ).json()["data"]
    stamps = [item["summary_at"] for item in data["items"]]
    assert all(stamps)
    assert stamps == sorted(stamps, reverse=True)


def test_summary_model_filter(client: TestClient) -> None:
    headers = _headers(client)
    models = client.get("/api/v1/summary-models", headers=headers).json()["data"]["items"]
    assert models
    target = next(
        (item["model"] for item in models if "qwen2.5:32b" in item["model"]),
        models[0]["model"],
    )
    data = client.get(
        "/api/v1/events",
        params={"summary_model": target, "limit": 5},
        headers=headers,
    ).json()["data"]
    expected = next(item["count"] for item in models if item["model"] == target)
    assert data["total"] == expected
    assert all(item["summary_model"] == target for item in data["items"])
