"""网络边界、签名附件与导出确认测试。"""
from __future__ import annotations

import time

from fastapi.testclient import TestClient

from app.config import get_settings
from app.security import sign_resource


def _headers(client: TestClient) -> dict:
    response = client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": get_settings().initial_admin_password},
    )
    assert response.status_code == 200
    client.cookies.clear()
    return {"Authorization": f"Bearer {response.json()['data']['access_token']}"}


def test_robots_txt_and_header(client: TestClient) -> None:
    robots = client.get("/robots.txt")
    assert robots.status_code == 200
    assert "Disallow: /file/" in robots.text
    health = client.get("/api/v1/health")
    assert "noindex" in health.headers.get("x-robots-tag", "")


def test_file_requires_auth_or_signature(client: TestClient) -> None:
    url = "/file/校园信息/definitely-missing-image.jpg"
    assert client.get(url).status_code == 401

    settings = get_settings()
    exp = int(time.time()) + 60
    sig = sign_resource(
        theme="校园信息", name="definitely-missing-image.jpg",
        expires_at=exp, secret=settings.jwt_secret,
    )
    assert client.get(f"{url}?exp={exp}&sig={sig}").status_code == 404

    expired = int(time.time()) - 10
    bad_sig = sign_resource(
        theme="校园信息", name="definitely-missing-image.jpg",
        expires_at=expired, secret=settings.jwt_secret,
    )
    assert client.get(f"{url}?exp={expired}&sig={bad_sig}").status_code == 401


def test_export_requires_confirmation(client: TestClient) -> None:
    headers = _headers(client)
    assert client.get("/api/v1/export?kind=events&limit=1", headers=headers).status_code == 400
    assert client.get(
        "/api/v1/export?kind=events&limit=1&confirm=true", headers=headers
    ).status_code == 200


def test_admin_security_status(client: TestClient) -> None:
    headers = _headers(client)
    response = client.get("/api/v1/admin/security", headers=headers)
    assert response.status_code == 200
    data = response.json()["data"]
    assert "blocked" in data and "config" in data
    assert client.get("/api/v1/admin/security").status_code == 401
