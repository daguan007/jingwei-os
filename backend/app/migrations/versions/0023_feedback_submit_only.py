"""公共反馈账号：提交专用标记。

Revision ID: 0023_feedback_submit_only
Revises: 0022_summary_prompt_profiles
Create Date: 2026-12-04
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0023_feedback_submit_only"
down_revision = "0022_summary_prompt_profiles"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    columns = {col["name"] for col in sa.inspect(bind).get_columns("users")}
    if "feedback_submit_only" not in columns:
        op.add_column(
            "users",
            sa.Column(
                "feedback_submit_only",
                sa.Integer(),
                nullable=False,
                server_default="0",
            ),
        )


def downgrade() -> None:
    bind = op.get_bind()
    columns = {col["name"] for col in sa.inspect(bind).get_columns("users")}
    if "feedback_submit_only" in columns:
        op.drop_column("users", "feedback_submit_only")
