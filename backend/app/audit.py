"""审计日志写入助手（尽力而为，不影响主流程）。

P1-2 修复：优先把审计记录挂到调用方传入的业务 Session（同一事务，随业务
commit 一起落库），解决 WAL 单写者下「业务未提交→独立会话写审计→锁超时→
异常被吞→审计永久缺失」的问题。若传入 Session 不可用，则回退到独立会话
尽力写入；任何失败只告警，绝不阻断业务。
"""
from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime

from .database import get_knowledge_sessionmaker
from .models import AuditLog

logger = logging.getLogger(__name__)


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


async def commit_audit(session) -> bool:
    """提交**仅含审计写入**的事务；失败只告警，绝不改变业务响应。

    SQLite 为单写者模型。同步、对账等长任务持锁时，登录与 compat 只读接口
    写入的审计日志会因 ``database is locked`` 提交失败；审计是旁路信息，
    丢失一条不应把已通过鉴权的请求变成 500。

    注意：只适用于事务里没有业务写入的场合。业务写入的提交失败必须坚持
    报错，否则会静默丢失数据（如复核裁决、用户变更）。
    """
    try:
        await session.commit()
        return True
    except Exception as exc:  # noqa: BLE001 - 审计失败必须降级而非中断
        logger.warning("审计提交失败（已忽略）：%s: %s", type(exc).__name__, exc)
        try:
            await session.rollback()
        except Exception:
            pass
        return False


async def write_audit(
    _session,
    *,
    user_id: str | None,
    action: str,
    target: str = "",
    detail: dict | None = None,
) -> None:
    """尽力写一条审计日志；任何失败只告警，绝不阻断业务。"""
    try:
        payload = json.dumps(detail or {}, ensure_ascii=False, default=str)
    except Exception as exc:  # 序列化失败也绝不影响业务
        logger.warning("审计日志序列化失败（已忽略）：%s: %s", type(exc).__name__, exc)
        return
    log = AuditLog(
        log_id=uuid.uuid4().hex,
        user_id=user_id,
        action=action,
        target=target,
        detail=payload,
        created_at=_now(),
    )
    # 首选：与业务共用 Session，同事务提交，避免自锁导致审计静默丢失
    if _session is not None:
        try:
            # add 之前判断：业务已提交（如 users.py）则独立提交审计；
            # 业务未提交（如 reports.py）则留在同事务，由调用方 commit 一并落库。
            needs_commit = not _session.in_transaction()
            _session.add(log)
            if needs_commit:
                await _session.commit()
            return
        except Exception as exc:  # pragma: no cover - 极少发生
            logger.warning("审计挂接业务会话失败，回退独立会话：%s: %s",
                           type(exc).__name__, exc)
            try:
                await _session.rollback()
            except Exception:
                pass
    # 回退：独立会话（用于无业务 Session 或业务 Session 已失败的场合）
    try:
        async with get_knowledge_sessionmaker()() as audit_session:
            audit_session.add(log)
            await audit_session.commit()
    except Exception as exc:  # 审计不可用时业务仍可用
        logger.warning("审计日志写入失败（已忽略）：%s: %s", type(exc).__name__, exc)
