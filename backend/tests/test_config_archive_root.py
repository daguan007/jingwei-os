"""归档根目录环境变量别名回归测试。

历史 .env 只写 ARCHIVE_MYXB，而配置字段为 archive_root（对应 ARCHIVE_ROOT）。
过去 Pydantic 只识别后者，导致按旧文档迁移服务器时配置静默失效，
靠默认值恰好等于 .env 值才没有暴露。这里锁定两个名字都生效。
"""
from __future__ import annotations

import pytest

from app.config import Settings


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    monkeypatch.delenv("ARCHIVE_ROOT", raising=False)
    monkeypatch.delenv("ARCHIVE_MYXB", raising=False)


def test_legacy_archive_myxb_takes_effect(monkeypatch) -> None:
    monkeypatch.setenv("ARCHIVE_MYXB", "D:/legacy_archive_root")
    assert Settings().archive_root.as_posix() == "D:/legacy_archive_root"


def test_archive_root_wins_when_both_set(monkeypatch) -> None:
    monkeypatch.setenv("ARCHIVE_MYXB", "D:/legacy_archive_root")
    monkeypatch.setenv("ARCHIVE_ROOT", "E:/canonical_archive_root")
    assert Settings().archive_root.as_posix() == "E:/canonical_archive_root"


def test_default_falls_back_to_parent_of_system_root() -> None:
    from app.config import SYSTEM_ROOT

    assert Settings().archive_root == SYSTEM_ROOT.parent
