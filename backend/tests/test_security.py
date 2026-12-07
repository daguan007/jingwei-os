"""M2 安全能力测试：净化、审计与角色校验。"""

from __future__ import annotations

from sqlalchemy import create_engine, text
from fastapi.testclient import TestClient

from app.config import get_settings
from app.sanitizer import sanitize_html


def test_sanitize_html_removes_dangerous_markup() -> None:
    dirty = (
        '<p>安全正文</p><script>alert(1)</script>'
        '<a href="javascript:alert(1)" onclick="x()">链接</a>'
        '<img src="http://x/a.png" onerror="y()">'
    )
    clean = sanitize_html(dirty)
    assert "<script" not in clean
    assert "javascript:" not in clean
    assert "onclick" not in clean
    assert "onerror" not in clean
    assert "<p>安全正文</p>" in clean
    assert "<img" in clean


def test_search_writes_audit_log(client: TestClient) -> None:
    password = get_settings().initial_admin_password
    login = client.post(
        "/api/v1/auth/login", json={"username": "admin", "password": password}
    )
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['data']['access_token']}"}

    assert client.get("/api/search?size=1", headers=headers).status_code == 200

    settings = get_settings()
    engine = create_engine(f"sqlite:///{settings.knowledge_db_path.as_posix()}")
    try:
        with engine.connect() as conn:
            actions = [
                row[0]
                for row in conn.execute(
                    text("SELECT action FROM audit_logs ORDER BY created_at DESC LIMIT 10")
                ).fetchall()
            ]
    finally:
        engine.dispose()
    assert "search" in actions
    assert "login" in actions
