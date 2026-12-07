"""强制只读验证：归档库拒绝任何写操作（详细设计说明书 C3 / M0 验收）。"""

from __future__ import annotations

import sqlite3

import pytest
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.config import get_settings
from app.database import make_archive_engine


def _first_archive_db():
    root = get_settings().archives_root
    for directory in sorted(root.iterdir()):
        if not directory.is_dir() or directory.name.startswith("."):
            continue
        candidates = sorted((directory / "db").glob("*.sqlite3"))
        if candidates:
            return candidates[0]
    pytest.skip("未找到归档库")


def test_native_readonly_connection_rejects_write() -> None:
    path = _first_archive_db()
    before = path.stat().st_mtime_ns
    conn = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    try:
        with pytest.raises(sqlite3.OperationalError):
            conn.execute("CREATE TABLE jingwei_should_not_exist (x TEXT)")
    finally:
        conn.close()
    assert path.stat().st_mtime_ns == before, "归档库文件被写入"


def test_sqlalchemy_readonly_engine_rejects_write() -> None:
    path = _first_archive_db()
    before = path.stat().st_mtime_ns
    engine = make_archive_engine(path)
    try:
        with engine.connect() as conn:
            with pytest.raises(SQLAlchemyError):
                conn.execute(text("CREATE TABLE jingwei_should_not_exist (x TEXT)"))
    finally:
        engine.dispose()
    assert path.stat().st_mtime_ns == before, "归档库文件被写入"
