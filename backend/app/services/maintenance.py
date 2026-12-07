"""辅助表清理：访问日志、审计日志与已撤销令牌。"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta

from ..config import Settings, get_settings


def prune_auxiliary_tables(retention_days: int | None = None, settings: Settings | None = None) -> dict[str, int]:
    """按保留天数清理衍生日志表；可被启动流程与 APScheduler 调用。"""
    settings = settings or get_settings()
    days = max(1, retention_days or settings.access_log_retention_days)
    cutoff = (datetime.now() - timedelta(days=days)).isoformat(timespec="seconds")
    conn = sqlite3.connect(settings.knowledge_db_path.as_posix(), timeout=10)
    try:
        removed = {}
        for table, column in (
            ("resource_access_logs", "created_at"),
            ("audit_logs", "created_at"),
        ):
            removed[table] = conn.execute(
                f"DELETE FROM {table} WHERE {column} < ?", (cutoff,)
            ).rowcount
        removed["revoked_tokens"] = conn.execute(
            "DELETE FROM revoked_tokens WHERE revoked_at < ? OR "
            "(expires_at <> '' AND expires_at < ?)",
            (cutoff, cutoff),
        ).rowcount
        conn.commit()
        return removed
    finally:
        conn.close()
