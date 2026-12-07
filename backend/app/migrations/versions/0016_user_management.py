"""用户管理扩展字段：显示名与变更追溯。

Revision ID: 0016_user_management
Revises: 0015_public_derived_modules
Create Date: 2026-12-01
"""
from __future__ import annotations

from alembic import op
from sqlalchemy import text

revision = "0016_user_management"
down_revision = "0015_public_derived_modules"
branch_labels = None
depends_on = None


def _columns() -> set[str]:
    bind = op.get_bind()
    return {row[1] for row in bind.execute(text("PRAGMA table_info(users)")).fetchall()}


def upgrade() -> None:
    # 幂等：用户管理端点 _ensure_schema() 可能已提前补列，避免 duplicate column。
    columns = _columns()
    if "display_name" not in columns:
        op.execute("ALTER TABLE users ADD COLUMN display_name TEXT NOT NULL DEFAULT ''")
    if "updated_at" not in columns:
        op.execute("ALTER TABLE users ADD COLUMN updated_at TEXT")
    if "updated_by" not in columns:
        op.execute("ALTER TABLE users ADD COLUMN updated_by TEXT")


def downgrade() -> None:
    # SQLite < 3.35 不支持 DROP COLUMN，重建表以保证可逆。
    op.execute("ALTER TABLE users RENAME TO users_old")
    op.execute(
        """
        CREATE TABLE users (
          user_id       TEXT PRIMARY KEY,
          username      TEXT NOT NULL UNIQUE,
          password_hash TEXT NOT NULL,
          role          TEXT NOT NULL,
          disabled      INTEGER DEFAULT 0,
          created_at    TEXT
        )
        """
    )
    op.execute(
        """
        INSERT INTO users (user_id, username, password_hash, role, disabled, created_at)
        SELECT user_id, username, password_hash, role, disabled, created_at FROM users_old
        """
    )
    op.execute("DROP TABLE users_old")
