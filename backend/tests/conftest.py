"""pytest 公共夹具。"""

from __future__ import annotations

import os

# 测试只允许写独立事件库。即使调用方忘记设置 KNOWLEDGE_DB，
# 也绝不污染正式库 events.sqlite3 —— 此前曾因此在正式库留下
# 17 条 updated_by='pytest-teardown' 的功能开关记录。
os.environ["KNOWLEDGE_DB"] = "data/knowledge/events_pytest.sqlite3"

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings

get_settings.cache_clear()

from app.main import app


@pytest.fixture(autouse=True)
def reset_rate_limits():
    """每个测试独立计数，避免累加触发全局登录限流。"""
    yield
    storage = getattr(app.state.limiter, "_storage", None)
    if storage is not None and hasattr(storage, "reset"):
        storage.reset()


@pytest.fixture(autouse=True)
def reset_feature_flags():
    """每个测试从出厂开关状态开始，避免公开模块配置污染后续测试。

    功能开关是可写的运行时配置，手工验证若把 search 设为 public 后未回滚，
    依赖「默认私有」的兼容契约测试就会失败。此处前后各重置一次，保证
    测试顺序无关，且测试结束后系统仍处于安全默认状态。
    """
    from app.services.features import FeatureService

    service = FeatureService.instance()

    def safe_reset(tag: str) -> None:
        try:
            service.reset_defaults(tag)
        except Exception:
            # 测试库被并行进程短暂锁住时不应让整套用例失败；后续写操作仍会真实校验权限。
            pass

    safe_reset("pytest-setup")
    yield
    safe_reset("pytest-teardown")


@pytest.fixture
def client() -> TestClient:
    with TestClient(app) as test_client:
        yield test_client
