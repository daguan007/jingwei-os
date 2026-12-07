"""安全与反爬配置可设置化：新增 security_settings 表。

Revision ID: 0011_security_settings
Revises: 0010_occurrence_evidence_tier
Create Date: 2026-12-01
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0011_security_settings"
down_revision = "0010_occurrence_evidence_tier"
branch_labels = None
depends_on = None

# 键与 SecurityConfigService.SETTING_SPECS 一一对应；
# 初值取系统默认值，运行时由 ensure_defaults() 幂等补齐，不从 .env 复制密钥类字段。
DEFAULTS = {
    "allowed_client_ips": "",
    "trusted_proxy_ips": "",
    "download_alert_threshold": "200",
    "download_block_minutes": "15",
    "file_signature_ttl": "300",
    "rate_file": "60",
    "rate_search": "60",
    "rate_article": "60",
    "rate_graph": "30",
    "rate_events": "120",
    "rate_persons": "120",
    "rate_roster": "120",
    "rate_review": "120",
    "rate_features": "300",
    "rate_window_seconds": "60",
    "download_window_seconds": "3600",
}


def upgrade() -> None:
    op.create_table(
        "security_settings",
        sa.Column("key", sa.Text(), primary_key=True),
        sa.Column("value", sa.Text(), nullable=False),
        sa.Column("updated_by", sa.Text(), nullable=True),
        sa.Column("updated_at", sa.Text(), nullable=True),
    )
    for key, value in DEFAULTS.items():
        op.execute(
            "INSERT OR IGNORE INTO security_settings (key, value, updated_by, updated_at) "
            f"VALUES ('{key}', '{value}', 'migration', datetime('now'))"
        )


def downgrade() -> None:
    op.drop_table("security_settings")
