"""M5 增量同步、主题注册与对账接口测试。"""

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


def _enable_archive_themes(client: TestClient, headers: dict) -> None:
    """同步现在只处理已登记且启用的主题；测试前先启用五个归档主题。"""
    for slug, tier in (
        ("校务公告", "A"), ("校务公开", "A"), ("校园信息", "S"),
        ("校园信息旧系统", "S"), ("校园文化", "S"),
    ):
        client.post(
            "/api/v1/themes/register",
            json={"theme": slug, "name": slug, "enabled": True, "evidence_tier": tier},
            headers=headers,
        )


def test_sync_dry_run(client: TestClient) -> None:
    headers = _headers(client)
    _enable_archive_themes(client, headers)
    response = client.post(
        "/api/v1/sync/run",
        json={"dry_run": True, "themes": ["校务公开"]},
        headers=headers,
    )
    assert response.status_code == 200
    payload = response.json()["data"]
    assert payload["dry_run"] is True
    assert {"added", "changed", "orphaned", "unchanged", "review_added"} <= set(
        payload["totals"]
    )
    assert payload["themes"][0]["theme"] == "校务公开"


def test_sync_report_endpoint(client: TestClient) -> None:
    headers = _headers(client)
    response = client.get("/api/v1/sync/report", headers=headers)
    assert response.status_code == 200
    assert response.json()["code"] == 0


def test_theme_registry(client: TestClient) -> None:
    headers = _headers(client)
    created = client.post(
        "/api/v1/themes/register",
        json={"theme": "校验用主题", "name": "校验用主题", "enabled": False},
        headers=headers,
    )
    assert created.status_code == 200
    registry = client.get("/api/v1/themes/registry", headers=headers)
    assert registry.status_code == 200
    assert any(item["theme"] == "校验用主题" for item in registry.json()["data"]["items"])
    # 测试注册会写 source_themes；无论使用正式库还是 KNOWLEDGE_DB 副本都要清理，避免残留主题。
    import sqlite3
    from app.config import get_settings

    conn = sqlite3.connect(str(get_settings().knowledge_db_path), timeout=10)
    try:
        conn.execute("DELETE FROM source_themes WHERE theme = '校验用主题'")
        conn.commit()
    finally:
        conn.close()


def test_sync_requires_admin(client: TestClient) -> None:
    assert client.post("/api/v1/sync/run", json={"dry_run": True}).status_code == 401
