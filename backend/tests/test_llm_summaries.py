"""LLM 摘要配置、掩码与生成流程测试（使用桩模型，不调用外部服务）。"""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.config import get_settings
from app.services.llm import SummaryResult, source_fingerprint


def _headers(client: TestClient) -> dict:
    response = client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": get_settings().initial_admin_password},
    )
    assert response.status_code == 200
    client.cookies.clear()
    return {"Authorization": f"Bearer {response.json()['data']['access_token']}"}


def test_config_masks_api_key(client: TestClient) -> None:
    headers = _headers(client)
    saved = client.post(
        "/api/v1/admin/llm/config",
        json={"provider": "deepseek", "deepseek_api_key": "sk-1234567890abcdef"},
        headers=headers,
    )
    assert saved.status_code == 200
    payload = saved.json()["data"]
    assert "1234567890" not in payload["deepseek_api_key"]
    assert payload["deepseek_api_key"].endswith("cdef")
    assert payload["provider"] == "deepseek"

    # 掩码回传代表保持原值
    kept = client.post(
        "/api/v1/admin/llm/config",
        json={"deepseek_api_key": "****"},
        headers=headers,
    )
    assert kept.status_code == 200
    assert "****" in kept.json()["data"]["deepseek_api_key"]

    # 恢复默认后端，避免影响其它测试
    client.post(
        "/api/v1/admin/llm/config",
        json={"provider": "qwen_local"},
        headers=headers,
    )


def test_invalid_provider_is_rejected(client: TestClient) -> None:
    headers = _headers(client)
    response = client.post(
        "/api/v1/admin/llm/config",
        json={"provider": "unknown"},
        headers=headers,
    )
    assert response.status_code == 400


def test_fingerprint_changes_with_metadata() -> None:
    assert source_fingerprint("标题", "正文") != source_fingerprint("标题2", "正文")
    assert source_fingerprint("标题", "正文") == source_fingerprint("标题", "正文")


def test_generate_with_stub_model(client: TestClient, monkeypatch) -> None:
    """用桩模型验证批量生成流程，不访问 Ollama/DeepSeek/Qwen。"""
    from app.services import summary as summary_module

    head0 = client.get("/api/v1/admin/llm/config", headers=_headers(client)).json()["data"]
    _ = head0

    class StubLLM:
        def __init__(self, config):
            self.config = config

        def summarize(self, title: str, body: str) -> SummaryResult:
            return SummaryResult(
                summary="校史摘要测试", points=["要点一", "要点二"],
                provider=self.config["provider"], model="stub-model",
                elapsed=0.01, source_sha256=source_fingerprint(title, body),
            )

    monkeypatch.setattr(summary_module, "LLMService", StubLLM)
    headers = _headers(client)
    response = client.post(
        "/api/v1/admin/llm/generate",
        json={"limit": 1, "dry_run": True, "background": False},
        headers=headers,
    )
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["dry_run"] is True
    assert data["generated"] == 1


def test_malformed_json_output_still_parses() -> None:
    from app.services.llm import _extract_json

    raw = '```json\n{"summary":"校庆活动顺利举行","points":["校庆","师生参与"]}\n```'
    assert _extract_json(raw)["summary"] == "校庆活动顺利举行"

    # 字符串中有裸换行：严格 JSON 解析失败，正则降级仍可提取
    raw2 = '说明如下：{"summary":"第一行\n第二行","points":[]} 以上。'
    parsed = _extract_json(raw2)
    assert parsed is not None
    assert "第一行" in parsed["summary"]
