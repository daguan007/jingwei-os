"""单份材料可见性控制：新增 material_visibility 表。

Revision ID: 0012_material_visibility
Revises: 0011_security_settings
Create Date: 2026-12-01
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0012_material_visibility"
down_revision = "0011_security_settings"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "material_visibility",
        sa.Column("theme", sa.Text(), nullable=False),
        sa.Column("article_id", sa.Integer(), nullable=False),
        sa.Column("visibility", sa.Text(), nullable=False, default="authenticated"),
        sa.Column("visibility_note", sa.Text(), nullable=False, default=""),
        sa.Column("allowed_users", sa.Text(), nullable=False, default="[]"),
        sa.Column("updated_at", sa.Text(), nullable=True),
        sa.Column("updated_by", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("theme", "article_id"),
    )
    op.create_index(
        "idx_material_visibility_theme_visibility",
        "material_visibility", ["theme", "visibility"],
    )


def downgrade() -> None:
    op.drop_index("idx_material_visibility_theme_visibility", table_name="material_visibility")
    op.drop_table("material_visibility")
