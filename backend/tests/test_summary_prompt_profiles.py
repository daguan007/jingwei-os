"""摘要 prompt profile 路由与版本化测试。"""
from __future__ import annotations

import json
import sqlite3
import uuid

from app.config import get_settings
from app.services.llm import LLMService, render_prompt


def test_prompt_profile_endpoints(client) -> None:
    login = client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": get_settings().initial_admin_password},
    )
    assert login.status_code == 200

    profiles = client.get("/api/v1/admin/llm/prompt-profiles").json()["data"]
    ids = {item["profile_id"] for item in profiles["items"]}
    assert {
        "school_event", "external_reference", "ext_bibliographic",
        "ext_policy_document", "ext_institution_person", "ext_budget_document",
    } <= ids
    rules = profiles["rules"]
    assert any(rule["profile_id"] == "ext_bibliographic" for rule in rules)
    assert {"广东技工教育文献", "广东省职业技术教研室"} <= {
        rule["theme"] for rule in rules
    }

    targets = client.get("/api/v1/admin/llm/summary-targets").json()["data"]
    assert targets["themes"]


def test_llm_summarize_uses_profile_template(monkeypatch) -> None:
    seen: dict[str, str] = {}

    def fake_qwen(self, prompt: str):
        seen["prompt"] = prompt
        return (
            '{"summary":"题录摘要","points":["2018","一等奖","作者"],'
            '"structured":{"year":"2018"}}',
            "qwen-test",
        )

    monkeypatch.setattr(LLMService, "_qwen", fake_qwen)
    service = LLMService({"provider": "qwen_local"})
    result = service.summarize(
        "论文题名", "评选年度：2018；奖项等级：一等奖；作者：测试",
        {"profile_id": "ext_bibliographic", "version": 1,
         "template": "题录专用：{title}\n{text}"},
    )
    assert seen["prompt"].startswith("题录专用")
    assert result.prompt_profile == "ext_bibliographic"
    assert result.structured == {"year": "2018"}


def test_render_prompt_keeps_json_braces() -> None:
    """模板含 JSON 示例花括号时不得抛 IndexError（历史批量生成失败原因）。

    prompt_profiles 的模板里既有 ``{title}``/``{text}`` 占位符，也有
    ``{"summary":"..."}`` 与 ``structured 输出 {}`` 这类字面花括号；旧实现
    用 ``str.format`` 渲染会抛 ``Replacement index 0 out of range``。
    """
    template = '规则：structured 输出 {}。示例：{"summary":"...","points":[]}\n标题：{title}\n{text}'
    rendered = render_prompt(template, "标题{}", "正文")
    assert rendered == (
        '规则：structured 输出 {}。示例：{"summary":"...","points":[]}\n'
        '标题：标题{}\n正文'
    )
    # 旧版模板用双花括号转义，渲染后应落回单花括号
    assert render_prompt('示例 {{"summary": "{title}"}}', "T", "B") == '示例 {"summary": "T"}'


def test_summarize_with_profile_containing_json_braces(monkeypatch) -> None:
    seen: dict[str, str] = {}

    def fake_qwen(self, prompt: str):
        seen["prompt"] = prompt
        return '{"summary":"摘要","points":["一","二","三"]}', "qwen-test"

    monkeypatch.setattr(LLMService, "_qwen", fake_qwen)
    service = LLMService({"provider": "qwen_local"})
    result = service.summarize(
        "标题", "正文",
        {"profile_id": "school_event", "version": 1,
         "template": '输出 {"summary":"...","structured":{}}\n{title}\n{text}'},
    )
    assert '{"summary":"...","structured":{}}' in seen["prompt"]
    assert result.summary == "摘要"
    assert result.points == ["一", "二", "三"]


def test_summary_version_activation(client) -> None:
    login = client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": get_settings().initial_admin_password},
    )
    assert login.status_code == 200
    version_id = uuid.uuid4().hex
    event_id = "test-summary-version-event"
    conn = sqlite3.connect(str(get_settings().knowledge_db_path))
    conn.execute(
        "INSERT OR REPLACE INTO summary_versions "
        "(version_id, event_id, profile_id, prompt_version, provider, model, "
        "summary, points, structured, source_sha256, status, run_id, created_by, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'archived', '', 'tester', datetime('now'))",
        (version_id, event_id, "ext_policy_document", 1, "qwen_local", "qwen-test",
         "测试摘要", json.dumps(["要点一"]), json.dumps({"doc_no": "测试"}),
         "sha-test"),
    )
    conn.commit()
    conn.close()

    items = client.get(
        f"/api/v1/admin/llm/summary-versions/{event_id}"
    ).json()["data"]["items"]
    assert any(item["version_id"] == version_id for item in items)
    response = client.post(
        f"/api/v1/admin/llm/summary-versions/{version_id}/activate"
    )
    assert response.status_code == 200


def test_prompt_template_endpoint_selects_profile(client) -> None:
    login = client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": get_settings().initial_admin_password},
    )
    assert login.status_code == 200
    legacy = client.get(
        "/api/v1/admin/llm/prompt", params={"profile_id": "legacy"}
    ).json()["data"]
    assert legacy["profile_id"] == "legacy"
    assert "校史资料整理助手" in legacy["template"]
    assert len(legacy["profiles"]) == 6

    selected = client.get(
        "/api/v1/admin/llm/prompt",
        params={"profile_id": "ext_budget_document"},
    ).json()["data"]
    assert selected["profile_id"] == "ext_budget_document"
    assert "预决算" in selected["template"]
