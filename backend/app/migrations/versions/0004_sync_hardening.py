"""增量同步加固：稳定键、幂等计数所需索引与 source_count 回填。

Revision ID: 0004_sync_hardening
Revises: 0003_system_controls
Create Date: 2026-11-29
"""

from __future__ import annotations

from alembic import op

revision = "0004_sync_hardening"
down_revision = "0003_system_controls"
branch_labels = None
depends_on = None


DDL = [
    # source_count 今后由 occurrence 实际插入/失效驱动，需要按事件聚合的索引
    "CREATE INDEX IF NOT EXISTS idx_occ_event ON event_occurrences(event_id)",
    # doc_key 改用 source_url，失效检测与反查均按 (theme, source_url)
    "CREATE INDEX IF NOT EXISTS idx_occ_source ON event_occurrences(theme, source_url)",
    "CREATE INDEX IF NOT EXISTS idx_state_theme ON source_state(theme)",
    # 同步/审计常用过滤字段
    "CREATE INDEX IF NOT EXISTS idx_review_decision ON review_queue(decision)",
    "CREATE INDEX IF NOT EXISTS idx_audit_created ON audit_logs(created_at)",
    "CREATE INDEX IF NOT EXISTS idx_revoked_expires ON revoked_tokens(expires_at)",
]


def upgrade() -> None:
    for statement in DDL:
        op.execute(statement)
    # 回填：以未失效 occurrence 的真实数量为准，修掉历史重复抽取造成的虚增
    op.execute(
        """
        UPDATE events
           SET source_count = (
                 SELECT COUNT(*) FROM event_occurrences o
                  WHERE o.event_id = events.event_id AND o.status <> 'orphan'
               )
        """
    )


def downgrade() -> None:
    for index in (
        "idx_revoked_expires", "idx_audit_created", "idx_review_decision",
        "idx_state_theme", "idx_occ_source", "idx_occ_event",
    ):
        op.execute(f"DROP INDEX IF EXISTS {index}")
