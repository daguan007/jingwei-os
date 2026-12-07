"""安全与反爬运行时配置测试。"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.services.security_config import (
    SecurityConfigService,
    ValidationError,
    validate,
)


def _headers(client: TestClient) -> dict:
    response = client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": get_settings().initial_admin_password},
    )
    assert response.status_code == 200
    client.cookies.clear()
    return {"Authorization": f"Bearer {response.json()['data']['access_token']}"}


def test_validate_cidr_and_int() -> None:
    assert validate("allowed_client_ips", "127.0.0.1, 10.0.0.0/8") == "127.0.0.1, 10.0.0.0/8"
    assert validate("download_alert_threshold", "50") == "50"
    with pytest.raises(ValidationError):
        validate("allowed_client_ips", "999.999.999.999")
    with pytest.raises(ValidationError):
        validate("download_alert_threshold", "1")  # below minimum
    with pytest.raises(ValidationError):
        validate("rate_file", "abc")
    with pytest.raises(ValidationError):
        validate("unknown_key", "1")


def test_service_update_and_reset() -> None:
    service = SecurityConfigService.instance()
    service.reset("pytest")
    original = service.get_int("download_alert_threshold")
    try:
        result = service.update(
            {"download_alert_threshold": "77", "allowed_client_ips": "127.0.0.1"}, "pytest"
        )
        assert result["download_alert_threshold"] == "77"
        assert service.get_int("download_alert_threshold") == 77
        assert service.get_str("allowed_client_ips") == "127.0.0.1"
        with pytest.raises(ValidationError):
            service.update({"trusted_proxy_ips": "bad-ip"}, "pytest")
    finally:
        service.reset("pytest")
    assert service.get_int("download_alert_threshold") == original


def test_admin_settings_api(client: TestClient) -> None:
    headers = _headers(client)
    response = client.get("/api/v1/admin/security", headers=headers)
    assert response.status_code == 200
    data = response.json()["data"]
    assert "settings" in data and len(data["settings"]) >= 16
    assert "readonly" in data
    assert data["readonly"]["app_host"]

    changed = client.post(
        "/api/v1/admin/security/settings",
        headers=headers,
        json={"items": {"download_block_minutes": "22"}},
    )
    assert changed.status_code == 200
    assert changed.json()["data"]["values"]["download_block_minutes"] == "22"

    rejected = client.post(
        "/api/v1/admin/security/settings",
        headers=headers,
        json={"items": {"rate_file": "0"}},
    )
    assert rejected.status_code == 400

    reset = client.post("/api/v1/admin/security/settings/reset", headers=headers)
    assert reset.status_code == 200
    assert reset.json()["data"]["settings"]


def test_settings_require_admin(client: TestClient) -> None:
    response = client.get("/api/v1/admin/security")
    assert response.status_code in (401, 403)
    response = client.post(
        "/api/v1/admin/security/settings",
        json={"items": {"rate_file": "10"}},
    )
    assert response.status_code in (401, 403)


def test_rate_limit_uses_runtime_config(client: TestClient) -> None:
    """修改限流阈值后即时生效：降为 1 后第二次请求返回 429。"""
    headers = _headers(client)
    service = SecurityConfigService.instance()
    original = service.get_int("rate_features")
    try:
        service.update({"rate_features": "1"}, "pytest")
        assert client.get("/api/v1/features", headers=headers).status_code == 200
        assert client.get("/api/v1/features", headers=headers).status_code == 429
    finally:
        service.reset("pytest")
        service.invalidate()
    assert service.get_int("rate_features") == original
