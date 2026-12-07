"""主题级可见性硬闸门：新增 theme_visibility 表。

Revision ID: 0013_theme_visibility
Revises: 0012_material_visibility
Create Date: 2026-12-01
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0013_theme_visibility"
down_revision = "0012_material_visibility"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "theme_visibility",
        sa.Column("theme", sa.Text(), primary_key=True),
        sa.Column("visible", sa.Integer(), nullable=False, default=1),
        sa.Column("visibility_note", sa.Text(), nullable=False, default=""),
        sa.Column("updated_at", sa.Text(), nullable=True),
        sa.Column("updated_by", sa.Text(), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("theme_visibility")
