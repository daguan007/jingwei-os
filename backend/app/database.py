"""数据库引擎与会话工厂。

- 知识库 events.sqlite3：可读写（按 RBAC 控制）。
- 归档库 announcements：强制只读。SQLAlchemy URL 必须带 mode=ro&uri=true，
  否则 SQLite dialect 可能忽略 mode=ro（详细设计说明书 C3）。
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from .config import get_settings

_settings = get_settings()
_knowledge_engine = None
_knowledge_sessionmaker = None


def get_knowledge_engine():
    global _knowledge_engine
    if _knowledge_engine is None:
        path = _settings.knowledge_db_path
        path.parent.mkdir(parents=True, exist_ok=True)
        _knowledge_engine = create_async_engine(
            f"sqlite+aiosqlite:///{path.as_posix()}",
            future=True,
            # SQLite 默认 busy_timeout 仅 5 秒：批量摘要等长任务持写锁时，
            # 登录写审计会直接抛 database is locked（表现为登录 500）。
            # 30 秒让写者排队等待而不是立即失败。
            connect_args={"timeout": 30},
        )
    return _knowledge_engine


def get_knowledge_sessionmaker() -> async_sessionmaker[AsyncSession]:
    global _knowledge_sessionmaker
    if _knowledge_sessionmaker is None:
        _knowledge_sessionmaker = async_sessionmaker(
            bind=get_knowledge_engine(), expire_on_commit=False, class_=AsyncSession
        )
    return _knowledge_sessionmaker


async def get_knowledge_session():
    """FastAPI 依赖：注入一个知识库异步会话。"""
    async with get_knowledge_sessionmaker()() as session:
        yield session


def archive_readonly_url(path: Path) -> str:
    """SQLAlchemy 只读 URL。

    M0 实测（详细设计说明书 C3 补充）：必须同时带 ``file:`` 前缀与 ``uri=true``。
    仅写 ``sqlite:///{path}?mode=ro&uri=true`` 在 SQLAlchemy 2.1 下会抛
    ``unable to open database file``，不能省略 ``file:``。
    """
    return f"sqlite:///file:{path.as_posix()}?mode=ro&uri=true"


def make_archive_engine(path: Path):
    """供 Repository 使用的只读同步引擎。"""
    return create_engine(archive_readonly_url(path), future=True)


def connect_archive_readonly(path: Path) -> sqlite3.Connection:
    """供附件/统计等轻量读取使用的只读原生连接。"""
    return sqlite3.connect(
        f"file:{path.as_posix()}?mode=ro", uri=True, check_same_thread=False
    )
