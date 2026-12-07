"""研究报告模块补顶层导航路径。

Revision ID: 0024_reports_nav_path
Revises: 0023_feedback_submit_only
Create Date: 2026-12-04
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0024_reports_nav_path"
down_revision = "0023_feedback_submit_only"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    bind.execute(
        sa.text(
            "UPDATE feature_flags SET path='/reports' "
            "WHERE module_key='reports' AND (path IS NULL OR path='')"
        )
    )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(
        sa.text("UPDATE feature_flags SET path='' WHERE module_key='reports'")
    )
