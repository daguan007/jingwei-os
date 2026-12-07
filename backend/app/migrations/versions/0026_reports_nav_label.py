"""研究报告模块导航标签改为“全部报告”。

Revision ID: 0026_reports_nav_label
Revises: 0025_reports_public_module
Create Date: 2026-12-07
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0026_reports_nav_label"
down_revision = "0025_reports_public_module"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    bind.execute(
        sa.text(
            "UPDATE feature_flags SET label='全部报告' "
            "WHERE module_key='reports'"
        )
    )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(
        sa.text("UPDATE feature_flags SET label='研究报告' WHERE module_key='reports'")
    )
