"""健康检查测试（公开端点）。"""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_health_ok(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["service"] == "jingwei"
    assert payload["status"] in {"ok", "degraded"}
    assert payload["knowledge_db_ready"] is True
    assert payload["archive_themes"] >= 5
