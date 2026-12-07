"""登录限流测试（按文件序号最后运行，并在结束后清空计数器）。"""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app


def test_login_rate_limit_returns_429(client: TestClient) -> None:
    limiter = app.state.limiter
    codes: list[int] = []
    try:
        for _ in range(12):
            response = client.post(
                "/api/v1/auth/login",
                json={"username": "admin", "password": "wrong-password"},
            )
            codes.append(response.status_code)
        assert 429 in codes
    finally:
        storage = getattr(limiter, "_storage", None)
        if storage is not None and hasattr(storage, "reset"):
            storage.reset()
