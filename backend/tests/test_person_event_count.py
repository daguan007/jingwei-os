"""人物索引的关联事件数量测试。"""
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


def test_person_list_has_event_count(client: TestClient) -> None:
    headers = _headers(client)
    data = client.get("/api/v1/persons?limit=20", headers=headers).json()["data"]
    assert data["items"]
    counts = [item.get("event_count") for item in data["items"]]
    assert all(isinstance(value, int) and value >= 0 for value in counts)
    assert any(value > 0 for value in counts)
