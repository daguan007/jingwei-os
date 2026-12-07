"""启动安全校验回归：初始密码只在无管理员时强制要求。"""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from app.main import _validate_startup_security


def _settings(*, secret: str, password: str):
    return SimpleNamespace(jwt_secret=secret, initial_admin_password=password)


def test_jwt_secret_always_required(monkeypatch) -> None:
    async def fake_has_admin() -> bool:
        return True

    monkeypatch.setattr("app.main._has_active_admin", fake_has_admin)

    async def run() -> None:
        with pytest.raises(RuntimeError, match="JWT_SECRET"):
            await _validate_startup_security(
                _settings(secret="", password="anything")  # type: ignore[arg-type]
            )
        with pytest.raises(RuntimeError, match="JWT_SECRET"):
            await _validate_startup_security(
                _settings(secret="short", password="anything")  # type: ignore[arg-type]
            )

    asyncio.run(run())


def test_password_required_when_no_admin(monkeypatch) -> None:
    async def fake_has_admin() -> bool:
        return False

    monkeypatch.setattr("app.main._has_active_admin", fake_has_admin)

    async def run() -> None:
        with pytest.raises(RuntimeError, match="INITIAL_ADMIN_PASSWORD"):
            await _validate_startup_security(
                _settings(secret="x" * 32, password="")  # type: ignore[arg-type]
            )
        # 有密码时应通过
        await _validate_startup_security(
            _settings(secret="x" * 32, password="strong-pass")  # type: ignore[arg-type]
        )

    asyncio.run(run())


def test_password_optional_when_admin_exists(monkeypatch) -> None:
    async def fake_has_admin() -> bool:
        return True

    monkeypatch.setattr("app.main._has_active_admin", fake_has_admin)

    async def run() -> None:
        await _validate_startup_security(
            _settings(secret="x" * 32, password="")  # type: ignore[arg-type]
        )

    asyncio.run(run())
