"""研究报告引用按版本隔离：重建 report_citations 主键，补索引与单正式版约束。

Revision ID: 0021_research_citations_version_pk
Revises: 0020_feedback_modules
Create Date: 2026-12-01

修复 P0-1：0018 只给 report_citations 加了 version_id 列，主键仍是
(report_slug, ref_key, source_url)，导致跨版本同引用被 INSERT OR IGNORE 静默丢弃。
本迁移把 version_id 纳入主键，并保留既有引用数据（含 NULL 版本补挂到 v1.0）。
"""
from __future__ import annotations

from alembic import op
from sqlalchemy import text

revision = "0021_research_citations_version_pk"
down_revision = "0020_feedback_modules"
branch_labels = None
depends_on = None

_COLUMNS = (
    "report_slug", "ref_key", "title", "source_url", "archive_theme",
    "archive_id", "note", "version_id", "quote", "location",
    "source_type", "artifact_id",
)


def upgrade() -> None:
    bind = op.get_bind()

    # 0) 历史 NULL version_id 补挂到各自报告的 v1.0（若存在）
    bind.execute(
        text(
            "UPDATE report_citations SET version_id = ("
            " SELECT v.id FROM research_report_versions v"
            " WHERE v.report_slug = report_citations.report_slug"
            "   AND v.version_label = 'v1.0' LIMIT 1)"
            " WHERE version_id IS NULL"
        )
    )

    # 1) 重建表：主键纳入 version_id
    op.execute(
        "CREATE TABLE report_citations_new ("
        " report_slug VARCHAR(120) NOT NULL, "
        " version_id INTEGER NOT NULL, "
        " ref_key VARCHAR(32) NOT NULL, "
        " title TEXT NOT NULL DEFAULT '', "
        " source_url TEXT NOT NULL, "
        " archive_theme VARCHAR(64), "
        " archive_id INTEGER, "
        " note TEXT NOT NULL DEFAULT '', "
        " quote TEXT NOT NULL DEFAULT '', "
        " location TEXT NOT NULL DEFAULT '', "
        " source_type VARCHAR(20) NOT NULL DEFAULT '', "
        " artifact_id INTEGER, "
        " PRIMARY KEY (report_slug, version_id, ref_key, source_url))"
    )
    cols = ", ".join(_COLUMNS)
    bind.execute(
        text(
            f"INSERT OR REPLACE INTO report_citations_new ({cols}) "
            f"SELECT {cols} FROM report_citations"
        )
    )
    op.execute("DROP TABLE report_citations")
    op.execute("ALTER TABLE report_citations_new RENAME TO report_citations")

    # 2) 索引：原 slug 索引 + 新版本/相关件索引
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_citation_report "
        "ON report_citations(report_slug, version_id)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_citation_version ON report_citations(version_id)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_citation_artifact ON report_citations(artifact_id)"
    )
    # 3) 单正式版数据库约束（兜底应用层竞态）
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS ux_rrv_official "
        "ON research_report_versions(report_slug) WHERE status = 'official'"
    )
    # 4) 相关件按版本检索索引
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_ra_version ON research_artifacts(version_id)"
    )


def downgrade() -> None:
    # 还原为旧主键结构；跨版本同引用会按 (slug,ref_key,url) 去重，属 0018 原语义
    # 列存在性守卫：部分回滚后重跑不应报 no such column
    bind = op.get_bind()
    cols = {row[1] for row in bind.execute(text("PRAGMA table_info(report_citations)"))}
    if "version_id" not in cols:
        return
    op.execute("DROP INDEX IF EXISTS ux_rrv_official")
    op.execute("DROP INDEX IF EXISTS ix_ra_version")
    op.execute("DROP INDEX IF EXISTS ix_citation_artifact")
    op.execute("DROP INDEX IF EXISTS ix_citation_version")

    op.execute(
        "CREATE TABLE report_citations_old ("
        " report_slug VARCHAR(120) NOT NULL, "
        " ref_key VARCHAR(32) NOT NULL, "
        " title TEXT NOT NULL DEFAULT '', "
        " source_url TEXT NOT NULL, "
        " archive_theme VARCHAR(64), "
        " archive_id INTEGER, "
        " note TEXT NOT NULL DEFAULT '', "
        " version_id INTEGER, "
        " quote TEXT, "
        " location TEXT, "
        " source_type VARCHAR(20), "
        " artifact_id INTEGER, "
        " PRIMARY KEY (report_slug, ref_key, source_url))"
    )
    bind = op.get_bind()
    bind.execute(
        text(
            "INSERT OR REPLACE INTO report_citations_old "
            "(" + ", ".join(_COLUMNS) + ") "
            "SELECT " + ", ".join(_COLUMNS) + " FROM report_citations"
        )
    )
    op.execute("DROP TABLE report_citations")
    op.execute("ALTER TABLE report_citations_old RENAME TO report_citations")
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_citation_report "
        "ON report_citations(report_slug)"
    )
