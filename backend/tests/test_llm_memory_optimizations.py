"""模型缓存复用、显式卸载与任务取消的回归测试（不加载真实模型）。"""
from __future__ import annotations

import asyncio
import time

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.services import llm as llm_module
from app.services import summary as summary_module
from app.services.jobs import JobManager, JobRecord
from app.services.llm import LLMService


def _headers(client: TestClient) -> dict:
    response = client.post(
        "/api/v1/auth/login",
        json={
            "username": "admin",
            "password": get_settings().initial_admin_password,
        },
    )
    assert response.status_code == 200
    client.cookies.clear()
    return {"Authorization": f"Bearer {response.json()['data']['access_token']}"}


def test_shared_model_cache_cross_instances() -> None:
    """同一权重路径的缓存跨实例共享，避免 preview 每次重新加载。"""
    original = dict(LLMService._MODEL_CACHE)
    fake = (object(), object())
    key = "/fake/shared/model"
    try:
        LLMService._MODEL_CACHE.clear()
        LLMService._MODEL_CACHE[key] = fake
        a = LLMService({"provider": "qwen_local", "qwen_model": key})
        b = LLMService({"provider": "qwen_local", "qwen_model": key})
        assert a._load_qwen() is fake
        assert b._load_qwen() is fake
        assert len(LLMService._MODEL_CACHE) == 1
    finally:
        LLMService._MODEL_CACHE.clear()
        LLMService._MODEL_CACHE.update(original)


def test_unload_clears_cache_and_releases_memory(monkeypatch) -> None:
    called: list[int] = []
    monkeypatch.setattr(
        llm_module, "release_os_memory", lambda: called.append(1) or True
    )
    original = dict(LLMService._MODEL_CACHE)
    key = "/fake/unload/model"
    try:
        LLMService._MODEL_CACHE.clear()
        LLMService._MODEL_CACHE[key] = (object(), object())
        service = LLMService({"provider": "qwen_local"})
        assert service.unload(key) == 1
        assert key not in LLMService._MODEL_CACHE
        assert called == [1]
        assert service.unload(key) == 0
    finally:
        LLMService._MODEL_CACHE.clear()
        LLMService._MODEL_CACHE.update(original)


def test_job_manager_cancel_is_idempotent_and_scoped() -> None:
    manager = JobManager()
    record = JobRecord(run_id="r1", kind="llm_summary", status="running")
    manager._jobs["r1"] = record
    assert manager.cancel("r1") is True
    assert record.cancel_requested is True
    assert manager.is_cancel_requested("r1") is True
    assert manager.cancel("r1") is True  # 幂等
    assert record.as_dict()["cancel_requested"] is True

    other = JobRecord(run_id="r2", kind="sync", status="running")
    manager._jobs["r2"] = other
    assert manager.cancel("r2") is False  # 仅摘要任务支持检查点

    finished = JobRecord(run_id="r3", kind="llm_summary", status="done")
    manager._jobs["r3"] = finished
    assert manager.cancel("r3") is False


def test_cancel_job_endpoint(client: TestClient, monkeypatch) -> None:
    from app.services import jobs as jobs_module

    monkeypatch.setattr(jobs_module.job_manager, "cancel", lambda _rid: True)
    response = client.post(
        "/api/v1/sync/jobs/fake-run-id/cancel", headers=_headers(client)
    )
    assert response.status_code == 200
    assert response.json()["data"]["status"] == "cancel_requested"


def test_generate_honors_cancel(monkeypatch) -> None:
    """取消标志在第一个检查点生效，不调用模型、不写库。"""

    class StubLLM:
        def __init__(self, config):
            pass

        def summarize(self, title: str, body: str):
            raise AssertionError("取消后不应调用模型")

    class StubPipeline:
        def event_id_for(self, doc, theme):
            return "event-1"

    class StubArchive:
        def list_themes(self):
            return [type("Theme", (), {"slug": "test"})()]

        def iter_documents(self, theme):
            return [{"title": "标题", "content_text": "正文"}]

    class StubSession:
        async def commit(self):
            pass

    class StubKnowledge:
        session = StubSession()

        async def get_llm_config(self):
            return {"provider": "qwen_local"}

        async def list_themes(self):
            return [{"theme": "test", "enabled": 1}]

        async def get_summary_state(self, event_id):
            return {"importance": "A"}

        async def save_llm_summary(self, *args, **kwargs):
            pass

    monkeypatch.setattr(summary_module, "LLMService", StubLLM)
    monkeypatch.setattr(summary_module, "ExtractionPipeline", lambda a, r: StubPipeline())
    service = summary_module.SummaryGenerationService(
        StubArchive(), StubKnowledge(), object(), object()
    )
    result = asyncio.run(service.generate(cancel=lambda: True))
    assert result["cancelled"] is True
    assert result["generated"] == 0
    assert result["scanned"] == 0


def test_unload_endpoint(client: TestClient, monkeypatch) -> None:
    monkeypatch.setattr(llm_module.LLMService, "unload", lambda self, *a, **k: 2)
    response = client.post(
        "/api/v1/admin/llm/unload", json={}, headers=_headers(client)
    )
    assert response.status_code == 200
    assert response.json()["data"]["removed"] == 2


def _snapshot_cache() -> dict:
    return {
        "cache": dict(LLMService._MODEL_CACHE),
        "last_used": dict(LLMService._MODEL_LAST_USED),
        "active": dict(LLMService._MODEL_ACTIVE),
    }


def _restore_cache(snapshot: dict) -> None:
    LLMService._MODEL_CACHE.clear()
    LLMService._MODEL_CACHE.update(snapshot["cache"])
    LLMService._MODEL_LAST_USED.clear()
    LLMService._MODEL_LAST_USED.update(snapshot["last_used"])
    LLMService._MODEL_ACTIVE.clear()
    LLMService._MODEL_ACTIVE.update(snapshot["active"])


def test_unload_idle_respects_threshold() -> None:
    snapshot = _snapshot_cache()
    path = "/idle/model"
    try:
        LLMService._MODEL_CACHE.clear()
        LLMService._MODEL_LAST_USED.clear()
        LLMService._MODEL_ACTIVE.clear()
        LLMService._MODEL_CACHE[path] = (object(), object())
        LLMService._MODEL_LAST_USED[path] = time.monotonic() - 1000
        LLMService._MODEL_ACTIVE[path] = 0

        assert LLMService.unload_idle(500, release_os=False) == [path]
        assert path not in LLMService._MODEL_CACHE
        assert path not in LLMService._MODEL_LAST_USED
        assert path not in LLMService._MODEL_ACTIVE
    finally:
        _restore_cache(snapshot)


def test_unload_idle_skips_active_model() -> None:
    snapshot = _snapshot_cache()
    path = "/active/model"
    try:
        LLMService._MODEL_CACHE.clear()
        LLMService._MODEL_LAST_USED.clear()
        LLMService._MODEL_ACTIVE.clear()
        LLMService._MODEL_CACHE[path] = (object(), object())
        LLMService._MODEL_LAST_USED[path] = time.monotonic() - 1000
        LLMService._MODEL_ACTIVE[path] = 1

        assert LLMService.unload_idle(500, release_os=False) == []
        assert path in LLMService._MODEL_CACHE
    finally:
        _restore_cache(snapshot)


def test_unload_idle_disabled_when_zero() -> None:
    snapshot = _snapshot_cache()
    path = "/disabled/model"
    try:
        LLMService._MODEL_CACHE.clear()
        LLMService._MODEL_LAST_USED.clear()
        LLMService._MODEL_ACTIVE.clear()
        LLMService._MODEL_CACHE[path] = (object(), object())
        LLMService._MODEL_LAST_USED[path] = time.monotonic() - 1000

        assert LLMService.unload_idle(0, release_os=False) == []
        assert path in LLMService._MODEL_CACHE
    finally:
        _restore_cache(snapshot)


def test_idle_unload_loop_stops_promptly() -> None:
    async def run() -> None:
        stop = asyncio.Event()
        task = asyncio.create_task(
            llm_module.idle_unload_loop(
                stop, check_interval=1, idle_seconds=0
            )
        )
        await asyncio.sleep(0.05)
        stop.set()
        await asyncio.wait_for(task, timeout=2)

    asyncio.run(run())


def test_llm_status_endpoint(client: TestClient) -> None:
    response = client.get("/api/v1/admin/llm/status", headers=_headers(client))
    assert response.status_code == 200
    data = response.json()["data"]
    assert "cache" in data
    assert "idle_unload_seconds" in data
    assert "idle_check_seconds" in data
