"""事件详情的来源文档标题与关联事件名称测试。"""
from __future__ import annotations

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


def test_event_detail_enriches_titles(client: TestClient) -> None:
    headers = _headers(client)
    listing = client.get("/api/v1/events?limit=1", headers=headers).json()["data"]
    event_id = listing["items"][0]["event_id"]
    detail = client.get(f"/api/v1/events/{event_id}", headers=headers).json()["data"]
    assert detail["occurrences"], "事件应有来源文档"
    assert all(item.get("article_title") for item in detail["occurrences"])
    for relation in detail["relations"]:
        assert relation.get("other_event_id")
        assert relation.get("other_event_title")
