"""M6 健壮性增强：功能开关、免登录公开、访问日志与可视化统计。"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.services.features import FeatureService


@pytest.fixture
def admin_headers(client: TestClient) -> dict:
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


@pytest.fixture
def restore_flags():
    """测试可能修改开关，结束后无条件恢复快照，避免污染其他测试。"""
    service = FeatureService.instance()
    snapshot = [
        {"module_key": item["module_key"], "visible": item["visible"],
         "public": item["public"], "log_access": item["log_access"],
         "required_role": item["required_role"], "sort_order": item["sort_order"]}
        for item in service.get_all(force=True)
    ]
    yield
    service.update(snapshot, "pytest-restore")


def test_features_endpoint_is_public(client: TestClient) -> None:
    response = client.get("/api/v1/features")
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["role"] == "anonymous"
    assert data["authenticated"] is False
    # 默认仅 /file 为公开模块，其余需登录
    assert all(item["public"] for item in data["items"])


def test_admin_features_lists_all_modules(
    client: TestClient, admin_headers: dict
) -> None:
    response = client.get("/api/v1/admin/features", headers=admin_headers)
    assert response.status_code == 200
    items = response.json()["data"]["items"]
    keys = {item["module_key"] for item in items}
    assert {"search", "events", "file", "admin_features", "admin_access"} <= keys
    archive = [i for i in items if i["group"] == "archive"]
    research = [i for i in items if i["group"] == "research"]
    admin = [i for i in items if i["group"] == "admin"]
    assert archive and research and admin


def test_admin_features_requires_admin(client: TestClient) -> None:
    assert client.get("/api/v1/admin/features").status_code == 401


def test_public_module_allows_anonymous_access(
    client: TestClient, admin_headers: dict, restore_flags
) -> None:
    assert client.get("/api/search").status_code == 200
    response = client.post(
        "/api/v1/admin/features",
        json={"items": [
            {"module_key": "search", "public": True},
            {"module_key": "article", "public": True},
        ]},
        headers=admin_headers,
    )
    assert response.status_code == 200
    assert client.get("/api/search").status_code == 200
    assert client.get("/api/themes").status_code == 200
    features = client.get("/api/v1/features").json()["data"]
    assert "search" in {i["module_key"] for i in features["items"]}


def test_hidden_module_returns_404(
    client: TestClient, admin_headers: dict, restore_flags
) -> None:
    response = client.post(
        "/api/v1/admin/features",
        json={"items": [{"module_key": "graph", "visible": False}]},
        headers=admin_headers,
    )
    assert response.status_code == 200
    blocked = client.get("/api/v1/graph?center=x", headers=admin_headers)
    assert blocked.status_code == 404
    assert blocked.json()["error"].startswith("该功能模块当前未开放")
    features = client.get("/api/v1/features", headers=admin_headers).json()["data"]
    assert "graph" not in {i["module_key"] for i in features["items"]}


def test_cannot_publicize_editor_or_admin_module(
    client: TestClient, admin_headers: dict, restore_flags
) -> None:
    for key in ("review", "admin_sync"):
        response = client.post(
            "/api/v1/admin/features",
            json={"items": [{"module_key": key, "public": True}]},
            headers=admin_headers,
        )
        assert response.status_code == 400
        assert "免登录公开" in response.json()["detail"]


def test_locked_file_module_cannot_be_hidden(
    client: TestClient, admin_headers: dict, restore_flags
) -> None:
    for change in ({"visible": False}, {"public": False}):
        response = client.post(
            "/api/v1/admin/features",
            json={"items": [{"module_key": "file", **change}]},
            headers=admin_headers,
        )
        assert response.status_code == 400
    # 附件端点默认要求登录或签名，匿名访问应被拒绝
    assert client.get("/file/校园信息/definitely-missing-image.jpg").status_code == 401


def test_access_logs_and_stats(
    client: TestClient, admin_headers: dict
) -> None:
    client.get("/api/search?q=校庆", headers=admin_headers)
    client.get("/api/v1/events", headers=admin_headers)

    logs = client.get("/api/v1/admin/access-logs?size=10", headers=admin_headers)
    assert logs.status_code == 200
    payload = logs.json()["data"]
    assert payload["total"] > 0
    assert {"log_id", "module_key", "path", "status_code", "is_anonymous", "created_at"} <= set(
        payload["items"][0]
    )
    assert any(i["module_key"] == "search" for i in payload["items"])

    stats = client.get("/api/v1/admin/access-stats?days=7", headers=admin_headers)
    assert stats.status_code == 200
    data = stats.json()["data"]
    assert {"total", "trend", "by_module", "by_status", "hourly", "top_targets"} <= set(data)
    assert len(data["trend"]) == 7
    assert len(data["hourly"]) == 24
    assert data["total"] >= data["anonymous"] >= 0


def test_access_stats_requires_admin(client: TestClient) -> None:
    assert client.get("/api/v1/admin/access-stats").status_code == 401
    assert client.get("/api/v1/admin/access-logs").status_code == 401


def test_logs_not_self_recursive(
    client: TestClient, admin_headers: dict
) -> None:
    """统计/日志端点本身不写访问日志，避免查询自我膨胀。"""
    before = client.get(
        "/api/v1/admin/access-logs?size=1", headers=admin_headers
    ).json()["data"]["total"]
    client.get("/api/v1/admin/access-stats", headers=admin_headers)
    client.get("/api/v1/admin/access-logs", headers=admin_headers)
    client.get("/api/v1/features", headers=admin_headers)
    after = client.get(
        "/api/v1/admin/access-logs?size=1", headers=admin_headers
    ).json()["data"]["total"]
    assert after == before
