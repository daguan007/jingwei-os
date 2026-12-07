"""系统控制面：功能模块开关 + 资料访问日志。

面向「健壮性与可拓展性」增强：
- feature_flags：管理员可动态控制各功能模块的可见性、免登录公开范围，
  前端导航与后端鉴权均以本表为准，改配置即生效，无需重编译前端。
- resource_access_logs：记录资料类请求的访问轨迹，供可视化与审计回溯。

Revision ID: 0003_system_controls
Revises: 0002_review_payload
Create Date: 2026-11-29
"""

from __future__ import annotations

from alembic import op

revision = "0003_system_controls"
down_revision = "0002_review_payload"
branch_labels = None
depends_on = None


DDL = [
    """
    CREATE TABLE IF NOT EXISTS feature_flags (
      module_key     TEXT PRIMARY KEY,
      label          TEXT NOT NULL,
      module_group   TEXT NOT NULL DEFAULT 'app',
      path           TEXT NOT NULL DEFAULT '',
      icon           TEXT NOT NULL DEFAULT '',
      visible        INTEGER NOT NULL DEFAULT 1,
      public         INTEGER NOT NULL DEFAULT 0,
      required_role  TEXT NOT NULL DEFAULT 'viewer',
      log_access     INTEGER NOT NULL DEFAULT 1,
      locked         INTEGER NOT NULL DEFAULT 0,
      sort_order     INTEGER NOT NULL DEFAULT 100,
      description    TEXT,
      updated_by     TEXT,
      updated_at     TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS resource_access_logs (
      log_id         TEXT PRIMARY KEY,
      user_id        TEXT,
      username       TEXT,
      module_key     TEXT NOT NULL,
      path           TEXT,
      method         TEXT,
      status_code    INTEGER,
      ip             TEXT,
      user_agent     TEXT,
      target         TEXT,
      is_anonymous   INTEGER NOT NULL DEFAULT 1,
      created_at     TEXT NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_access_created ON resource_access_logs(created_at)",
    "CREATE INDEX IF NOT EXISTS idx_access_module ON resource_access_logs(module_key, created_at)",
    "CREATE INDEX IF NOT EXISTS idx_access_target ON resource_access_logs(target)",
]


def upgrade() -> None:
    for statement in DDL:
        op.execute(statement)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS resource_access_logs")
    op.execute("DROP TABLE IF EXISTS feature_flags")
