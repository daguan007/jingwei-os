"""Ollama 传输层测试：HTTP 错误分类与环境代理绕过。

不访问真实 Ollama 服务，全部通过 monkeypatch 注入桩 opener。
"""
from __future__ import annotations

import io
import urllib.error
import urllib.request

import pytest

from app.services import llm as llm_module
from app.services.llm import LLMError, LLMService, _build_ollama_opener


def test_ollama_http_error_includes_status_and_body(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """403 等 HTTP 错误须暴露状态码与响应体，不能笼统包装为「不可用」。"""

    class FakeOpener:
        def open(self, request, timeout=None):
            raise urllib.error.HTTPError(
                request.full_url,
                403,
                "Forbidden",
                {},
                io.BytesIO(b'{"error":"blocked by proxy"}'),
            )

    monkeypatch.setattr(llm_module, "_build_ollama_opener", lambda: FakeOpener())
    service = LLMService({
        "provider": "ollama",
        "ollama_url": "http://10.2.71.160:11434",
        "ollama_model": "qwen2.5:32b",
    })

    with pytest.raises(LLMError) as exc_info:
        service.summarize("测试标题", "测试正文")

    message = str(exc_info.value)
    assert "Ollama HTTP 403" in message
    assert "blocked by proxy" in message


def test_ollama_opener_bypasses_environment_proxy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """专用 opener 须以空 ProxyHandler 替换默认代理，避免内网请求被拦截。"""
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:1612")
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:1612")

    opener = _build_ollama_opener()
    proxy_handlers = [
        handler
        for handler in opener.handlers
        if isinstance(handler, urllib.request.ProxyHandler)
    ]

    # 空 ProxyHandler 不注册任何 *_open 方法，且默认 ProxyHandler 被跳过，
    # 因此专用 opener 中不存在生效的代理处理器，内网请求直连 Ollama。
    assert proxy_handlers == []

    # 对照：默认 opener 仍从环境读取代理（DeepSeek 等云端后端行为不变）。
    default_handlers = [
        handler
        for handler in urllib.request.build_opener().handlers
        if isinstance(handler, urllib.request.ProxyHandler)
    ]
    assert default_handlers
    assert "127.0.0.1:1612" in str(default_handlers[0].proxies)
