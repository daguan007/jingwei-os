"""用户令牌版本：支持重置密码与强制下线后使全部会话失效。

Revision ID: 0017_user_token_version
Revises: 0016_user_management
Create Date: 2026-12-01
"""
from __future__ import annotations

from alembic import op
from sqlalchemy import text

revision = "0017_user_token_version"
down_revision = "0016_user_management"
branch_labels = None
depends_on = None


def _columns() -> set[str]:
    bind = op.get_bind()
    return {row[1] for row in bind.execute(text("PRAGMA table_info(users)")).fetchall()}


def upgrade() -> None:
    # 幂等：_ensure_schema() 可能已提前补列。
    if "token_version" not in _columns():
        op.execute("ALTER TABLE users ADD COLUMN token_version INTEGER NOT NULL DEFAULT 0")


def downgrade() -> None:
    # SQLite >= 3.35 支持 DROP COLUMN；先判列存在，重复执行也不会报错。
    if "token_version" in _columns():
        op.execute("ALTER TABLE users DROP COLUMN token_version")
