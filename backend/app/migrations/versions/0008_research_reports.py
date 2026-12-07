"""研究报告注册表与引用索引。

Revision ID: 0008_research_reports
Revises: 0007_local_model_path
Create Date: 2026-11-29
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0008_research_reports"
down_revision = "0007_local_model_path"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "research_reports",
        sa.Column("slug", sa.String(120), primary_key=True),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("category", sa.String(60), nullable=True),
        sa.Column("md_path", sa.Text(), nullable=False),
        sa.Column("html_path", sa.Text(), nullable=True),
        sa.Column("source_dir", sa.String(120), nullable=True),
        sa.Column("enabled", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="100"),
        sa.Column("updated_at", sa.String(32), nullable=True),
    )
    op.create_table(
        "report_citations",
        sa.Column("report_slug", sa.String(120), nullable=False),
        sa.Column("ref_key", sa.String(32), nullable=False),
        sa.Column("title", sa.Text(), nullable=True),
        sa.Column("source_url", sa.Text(), nullable=False),
        sa.Column("archive_theme", sa.String(120), nullable=True),
        sa.Column("archive_id", sa.Integer(), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("report_slug", "ref_key", "source_url"),
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_citation_report "
        "ON report_citations(report_slug, ref_key)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_citation_archive "
        "ON report_citations(archive_theme, archive_id)"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS idx_citation_archive")
    op.execute("DROP INDEX IF EXISTS idx_citation_report")
    op.drop_table("report_citations")
    op.drop_table("research_reports")
