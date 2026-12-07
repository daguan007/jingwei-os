"""资料检索与详情默认公开（含存量库）。

Revision ID: 0014_public_archive_defaults
Revises: 0013_theme_visibility
Create Date: 2026-12-01
"""
from __future__ import annotations

from alembic import op

revision = "0014_public_archive_defaults"
down_revision = "0013_theme_visibility"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for module_key in ("search", "article"):
        op.execute(
            "UPDATE feature_flags SET public=1, updated_by='migration' "
            f"WHERE module_key='{module_key}'"
        )


def downgrade() -> None:
    for module_key in ("search", "article"):
        op.execute(
            "UPDATE feature_flags SET public=0, updated_by='migration' "
            f"WHERE module_key='{module_key}'"
        )
