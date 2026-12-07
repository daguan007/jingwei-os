"""CSRF 校验回归：缺少 Origin 时回退 Referer，跨站写操作必须 403。"""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.config import get_settings


def _login(client: TestClient) -> None:
    resp = client.post(
        "/api/v1/auth/login",
        json={"username": "admin",
              "password": get_settings().initial_admin_password},
    )
    assert resp.status_code == 200


def test_csrf_rejects_cross_site_referer_without_origin(client: TestClient) -> None:
    """仅带 Cookie、无 Origin 时，跨站 Referer 必须被拒绝。"""
    _login(client)
    # 显式清掉 TestClient 可能自动带上的 Origin
    resp = client.post(
        "/api/v1/auth/logout",
        headers={"Referer": "http://evil.example.com/steal"},
    )
    assert resp.status_code == 403


def test_csrf_rejects_cross_site_origin(client: TestClient) -> None:
    """Origin 显式跨站时必须 403。"""
    _login(client)
    resp = client.post(
        "/api/v1/auth/logout",
        headers={"Origin": "http://evil.example.com"},
    )
    assert resp.status_code == 403


def test_csrf_allows_same_site_referer(client: TestClient) -> None:
    """同源 Referer 不应被 CSRF 拦截。"""
    _login(client)
    resp = client.post(
        "/api/v1/auth/logout",
        headers={"Referer": "http://testserver/settings"},
    )
    assert resp.status_code == 200


def test_bearer_client_bypasses_csrf(client: TestClient) -> None:
    """使用 Authorization 头的 API 客户端不受 Cookie CSRF 校验约束。"""
    _login(client)
    token = client.cookies.get("jingwei_access")
    assert token
    resp = client.post(
        "/api/v1/auth/logout",
        headers={"Authorization": f"Bearer {token}",
                 "Origin": "http://evil.example.com"},
    )
    assert resp.status_code == 200
