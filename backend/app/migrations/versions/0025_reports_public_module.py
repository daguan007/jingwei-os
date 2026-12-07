"""研究报告模块允许匿名访问公开报告。

Revision ID: 0025_reports_public_module
Revises: 0024_reports_nav_path
Create Date: 2026-12-04
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0025_reports_public_module"
down_revision = "0024_reports_nav_path"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    bind.execute(
        sa.text(
            "UPDATE feature_flags SET public=1 "
            "WHERE module_key='reports'"
        )
    )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(
        sa.text("UPDATE feature_flags SET public=0 WHERE module_key='reports'")
    )
