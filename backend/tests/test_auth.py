"""登录、RBAC 与登出失效测试。"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings


def _login(client: TestClient, password: str):
    return client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": password},
    )


def test_login_success_and_logout_invalidates_token(client: TestClient) -> None:
    password = get_settings().initial_admin_password
    if not password:
        pytest.skip("未配置 INITIAL_ADMIN_PASSWORD")

    response = _login(client, password)
    assert response.status_code == 200
    body = response.json()
    assert body["code"] == 0
    assert body["data"]["role"] == "admin"
    token = body["data"]["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # 带 token 调用需鉴权端点
    assert client.post("/api/v1/auth/logout", headers=headers).status_code == 200
    # 已登出的 token 再次使用应失效
    assert client.post("/api/v1/auth/logout", headers=headers).status_code == 401


def test_login_wrong_password(client: TestClient) -> None:
    response = _login(client, "definitely-wrong-password")
    assert response.status_code == 401


def test_protected_endpoint_requires_token(client: TestClient) -> None:
    assert client.post("/api/v1/auth/logout").status_code == 401
