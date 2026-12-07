"""提示词披露与任务进度字段测试。"""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.config import get_settings
from app.services.jobs import JobRecord


def _headers(client: TestClient) -> dict:
    response = client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": get_settings().initial_admin_password},
    )
    assert response.status_code == 200
    client.cookies.clear()
    return {"Authorization": f"Bearer {response.json()['data']['access_token']}"}


def test_prompt_endpoint_discloses_template_without_key(client: TestClient) -> None:
    headers = _headers(client)
    data = client.get("/api/v1/admin/llm/prompt", headers=headers).json()["data"]
    assert "{title}" in data["template"] and "{text}" in data["template"]
    assert "deepseek_api_key" not in data
    assert data["max_input_chars"] > 0


def test_job_record_exposes_progress() -> None:
    record = JobRecord(run_id="x", kind="llm_summary")
    record.progress = {"scanned": 3, "generated": 1}
    payload = record.as_dict()
    assert payload["progress"] == {"scanned": 3, "generated": 1}


def test_coverage_endpoint_and_theme_filter(client: TestClient) -> None:
    headers = _headers(client)
    data = client.get(
        "/api/v1/admin/llm/coverage?basis=document", headers=headers
    ).json()["data"]
    assert data["basis"] == "document"
    assert data["summary"]["total"] > 0
    assert data["themes"] and data["models"]
    assert "矩阵" not in data or "matrix" in data
    theme = data["themes"][0]["theme"]
    events = client.get(
        "/api/v1/events", params={"theme": theme, "limit": 2}, headers=headers
    ).json()["data"]
    assert events["total"] > 0


def test_generate_request_allows_large_limit() -> None:
    from app.api.v1.llm import GenerateRequest

    assert GenerateRequest(limit=10000).limit == 10000
