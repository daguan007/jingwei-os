"""M3 事件/人物/时间轴接口测试（依赖已运行的小样抽取）。"""

from __future__ import annotations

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


def test_events_list_and_detail(client: TestClient) -> None:
    headers = _headers(client)
    response = client.get("/api/v1/events?limit=5", headers=headers)
    assert response.status_code == 200
    payload = response.json()
    assert payload["code"] == 0
    items = payload["data"]["items"]
    if not items:
        return
    event_id = items[0]["event_id"]
    detail = client.get(f"/api/v1/events/{event_id}", headers=headers)
    assert detail.status_code == 200
    assert {"occurrences", "participants", "relations"} <= set(detail.json()["data"])


def test_events_filters(client: TestClient) -> None:
    headers = _headers(client)
    response = client.get(
        "/api/v1/events?date_from=2025-01-01&category=治理与管理&limit=5",
        headers=headers,
    )
    assert response.status_code == 200
    for item in response.json()["data"]["items"]:
        assert item["category"] == "治理与管理"
        assert item["start_date"] >= "2025-01-01"


def test_person_and_timeline_endpoints(client: TestClient) -> None:
    headers = _headers(client)
    for path in ("/api/v1/persons?limit=5", "/api/v1/timeline", "/api/v1/series",
                 "/api/v1/relations?limit=5", "/api/v1/roster?limit=5",
                 "/api/v1/roster/changes?limit=5"):
        response = client.get(path, headers=headers)
        assert response.status_code == 200, path
        assert response.json()["code"] == 0


def test_v1_derived_modules_public_by_default(client: TestClient) -> None:
    assert client.get("/api/v1/events").status_code == 200
    assert client.get("/api/v1/persons").status_code == 200
