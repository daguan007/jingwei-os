"""事件/人物/图谱模块默认公开（内容仍按可见性过滤）。

Revision ID: 0015_public_derived_modules
Revises: 0014_public_archive_defaults
Create Date: 2026-12-01
"""
from __future__ import annotations

from alembic import op

revision = "0015_public_derived_modules"
down_revision = "0014_public_archive_defaults"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for module_key in ("events", "persons", "graph"):
        op.execute(
            "UPDATE feature_flags SET public=1, updated_by='migration' "
            f"WHERE module_key='{module_key}'"
        )


def downgrade() -> None:
    for module_key in ("events", "persons", "graph"):
        op.execute(
            "UPDATE feature_flags SET public=0, updated_by='migration' "
            f"WHERE module_key='{module_key}'"
        )
