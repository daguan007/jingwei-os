"""代码审查整改：为高频过滤与复核写回增加索引。

Revision ID: 0005_query_hardening
Revises: 0004_sync_hardening
Create Date: 2026-11-29
"""
from __future__ import annotations

from alembic import op

revision = "0005_query_hardening"
down_revision = "0004_sync_hardening"
branch_labels = None
depends_on = None

DDL = [
    "CREATE INDEX IF NOT EXISTS idx_events_status ON events(status)",
    "CREATE INDEX IF NOT EXISTS idx_ep_person ON event_participants(person_id, event_id)",
    "CREATE INDEX IF NOT EXISTS idx_role_valid ON role_assertions(person_id, valid_from, valid_to)",
    "CREATE INDEX IF NOT EXISTS idx_person_org ON persons(org)",
]


def upgrade() -> None:
    for statement in DDL:
        op.execute(statement)


def downgrade() -> None:
    for index in ("idx_person_org", "idx_role_valid", "idx_ep_person", "idx_events_status"):
        op.execute(f"DROP INDEX IF EXISTS {index}")
