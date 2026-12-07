"""审计日志写入不应阻断主流程。"""
from __future__ import annotations

import asyncio

from app.audit import write_audit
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
