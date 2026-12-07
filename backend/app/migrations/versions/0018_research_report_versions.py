"""研究报告版本化与结构化构件：版本、正式版指针、相关件、引述原文。

Revision ID: 0018_research_report_versions
Revises: 0017_user_token_version
Create Date: 2026-12-01
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from alembic import op
from sqlalchemy import text

revision = "0018_research_report_versions"
down_revision = "0017_user_token_version"
branch_labels = None
depends_on = None


def _now() -> str:
    return datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds")


def upgrade() -> None:
    op.execute(
        "CREATE TABLE IF NOT EXISTS research_report_versions ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "report_slug VARCHAR(120) NOT NULL, "
        "version_label VARCHAR(32) NOT NULL, "
        "status VARCHAR(20) NOT NULL DEFAULT 'draft', "
        "md_path TEXT NOT NULL, "
        "html_path TEXT NOT NULL DEFAULT '', "
        "summary TEXT NOT NULL DEFAULT '', "
        "changelog TEXT NOT NULL DEFAULT '', "
        "source_count INTEGER NOT NULL DEFAULT 0, "
        "created_at VARCHAR(32), "
        "published_at VARCHAR(32), "
        "created_by VARCHAR(64), "
        "sort_order INTEGER NOT NULL DEFAULT 0, "
        "UNIQUE(report_slug, version_label))"
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_rrv_slug ON research_report_versions(report_slug)")
    op.execute(
        "CREATE TABLE IF NOT EXISTS research_artifacts ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "report_slug VARCHAR(120) NOT NULL, "
        "version_id INTEGER, "
        "kind VARCHAR(32) NOT NULL, "
        "title VARCHAR(200) NOT NULL, "
        "path TEXT NOT NULL DEFAULT '', "
        "url TEXT NOT NULL DEFAULT '', "
        "description TEXT NOT NULL DEFAULT '', "
        "visibility VARCHAR(20) NOT NULL DEFAULT 'authenticated', "
        "sort_order INTEGER NOT NULL DEFAULT 0, "
        "updated_at VARCHAR(32))"
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_ra_slug ON research_artifacts(report_slug)")
    op.execute("ALTER TABLE research_reports ADD COLUMN official_version_id INTEGER")
    op.execute("ALTER TABLE report_citations ADD COLUMN version_id INTEGER")
    op.execute("ALTER TABLE report_citations ADD COLUMN quote TEXT")
    op.execute("ALTER TABLE report_citations ADD COLUMN location TEXT")
    op.execute("ALTER TABLE report_citations ADD COLUMN source_type VARCHAR(20)")
    op.execute("ALTER TABLE report_citations ADD COLUMN artifact_id INTEGER")

    bind = op.get_bind()
    rows = bind.execute(
        text("SELECT slug, md_path, html_path, summary FROM research_reports")
    ).fetchall()
    now = _now()
    for row in rows:
        result = bind.execute(
            text(
                "INSERT INTO research_report_versions "
                "(report_slug, version_label, status, md_path, html_path, summary, "
                " changelog, created_at, published_at, sort_order) "
                "VALUES (:slug, 'v1.0', 'official', :md, :html, :summary, "
                " '初始版本：由既有研究报告文件迁移', :now, :now, 0)"
            ),
            {
                "slug": row[0], "md": row[1], "html": row[2] or "",
                "summary": row[3] or "", "now": now,
            },
        )
        version_id = result.lastrowid
        bind.execute(
            text("UPDATE research_reports SET official_version_id = :vid WHERE slug = :slug"),
            {"vid": version_id, "slug": row[0]},
        )
    # 现有引用挂到各自报告的 v1.0
    bind.execute(
        text(
            "UPDATE report_citations SET version_id = ("
            "SELECT v.id FROM research_report_versions v "
            "WHERE v.report_slug = report_citations.report_slug AND v.version_label = 'v1.0')"
            " WHERE version_id IS NULL"
        )
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS research_artifacts")
    op.execute("DROP TABLE IF EXISTS research_report_versions")
    op.execute("ALTER TABLE research_reports DROP COLUMN official_version_id")
    for column in ("version_id", "quote", "location", "source_type", "artifact_id"):
        op.execute(f"ALTER TABLE report_citations DROP COLUMN {column}")
