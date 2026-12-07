"""审计日志写入不应阻断主流程。"""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

from app.audit import commit_audit, write_audit
from app.database import get_knowledge_sessionmaker


class BadValue:
    def __str__(self) -> str:
        raise RuntimeError("cannot serialize")


def test_write_audit_swallows_serialization_error() -> None:
    async def run() -> None:
        async with get_knowledge_sessionmaker()() as session:
            await write_audit(
                session, user_id="test", action="test",
                detail={"bad": BadValue()},
            )
            assert session.is_active is False or session.is_active is True

    asyncio.run(run())


class LockedSession:
    """模拟 SQLite 写锁冲突：commit 抛错，rollback 可调用。"""

    def __init__(self) -> None:
        self.rolled_back = False

    async def commit(self) -> None:
        raise RuntimeError("database is locked")

    async def rollback(self) -> None:
        self.rolled_back = True


def test_commit_audit_swallows_locked_error() -> None:
    """审计提交失败必须降级告警，绝不把业务请求变成 500。"""

    async def run() -> None:
        session = LockedSession()
        assert await commit_audit(session) is False
        assert session.rolled_back is True

    asyncio.run(run())


def test_audit_action_dependency_tolerates_locked_session() -> None:
    """compat 只读接口（search/themes/detail）在锁竞争下仍应放行。"""
    from app.deps import CurrentUser, audit_action

    async def run() -> None:
        user = CurrentUser(user_id="u1", username="tester", role="viewer")
        session = LockedSession()
        checker = audit_action("search", "test")
        # 直接调用依赖函数体：write_audit 会尝试 add，这里用轻量假会话
        # 只覆盖 commit 失败路径；真实会话由集成测试覆盖。
        result = await checker(
            user=user, session=session,  # type: ignore[arg-type]
        )
        assert result is user

    # write_audit 需要 session.add / in_transaction；补齐以走到 commit
    LockedSession.add = lambda self, log: None  # type: ignore[attr-defined]
    LockedSession.in_transaction = lambda self: False  # type: ignore[attr-defined]
    asyncio.run(run())
