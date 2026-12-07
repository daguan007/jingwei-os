"""研究报告分类注册表与两级可见性。

Revision ID: 0009_research_categories
Revises: 0008_research_reports
Create Date: 2026-11-29
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0009_research_categories"
down_revision = "0008_research_reports"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "research_categories",
        sa.Column("slug", sa.String(120), primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("visibility", sa.String(20), nullable=False, server_default="authenticated"),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="100"),
        sa.Column("updated_at", sa.String(32), nullable=True),
    )
    op.add_column(
        "research_reports",
        sa.Column("category_slug", sa.String(120), nullable=True),
    )
    op.add_column(
        "research_reports",
        sa.Column(
            "visibility", sa.String(20), nullable=False,
            server_default="authenticated",
        ),
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_report_category "
        "ON research_reports(category_slug, sort_order)"
    )
    # 从已有报告的 source_dir 回填分类；名称与排序沿用原约定
    op.execute(
        """
        INSERT OR IGNORE INTO research_categories
          (slug, name, description, visibility, sort_order, updated_at)
        SELECT DISTINCT source_dir, source_dir, '', 'authenticated',
               CASE source_dir WHEN '时代背景研究' THEN 10
                    WHEN '建设与管理研究' THEN 20 ELSE 100 END,
               datetime('now')
          FROM research_reports
         WHERE source_dir IS NOT NULL AND source_dir <> ''
        """
    )
    op.execute(
        "UPDATE research_reports SET category_slug = source_dir "
        "WHERE category_slug IS NULL AND source_dir IS NOT NULL AND source_dir <> ''"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS idx_report_category")
    op.drop_column("research_reports", "visibility")
    op.drop_column("research_reports", "category_slug")
    op.drop_table("research_categories")
