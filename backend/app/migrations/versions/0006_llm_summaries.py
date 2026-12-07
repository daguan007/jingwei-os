"""LLM 摘要增强：事件表摘要字段与管理员模型配置。

Revision ID: 0006_llm_summaries
Revises: 0005_query_hardening
Create Date: 2026-11-29
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0006_llm_summaries"
down_revision = "0005_query_hardening"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for column in (
        sa.Column("summary_llm", sa.Text(), nullable=True),
        sa.Column("summary_model", sa.String(120), nullable=True),
        sa.Column("summary_at", sa.String(32), nullable=True),
        sa.Column("summary_source_sha256", sa.String(64), nullable=True),
        sa.Column("summary_status", sa.String(20), nullable=True, server_default="none"),
    ):
        op.add_column("events", column)

    op.create_table(
        "llm_settings",
        sa.Column("id", sa.String(20), primary_key=True),
        sa.Column("provider", sa.String(32), nullable=False, server_default="qwen_local"),
        sa.Column("ollama_url", sa.Text(), nullable=False, server_default="http://127.0.0.1:11434"),
        sa.Column("ollama_model", sa.String(120), nullable=False, server_default="qwen2.5:0.5b"),
        sa.Column("deepseek_api_key", sa.Text(), nullable=False, server_default=""),
        sa.Column("deepseek_model", sa.String(120), nullable=False, server_default="deepseek-chat"),
        sa.Column("qwen_model", sa.Text(), nullable=False, server_default="Qwen/Qwen2.5-0.5B-Instruct"),
        sa.Column("temperature", sa.Float(), nullable=False, server_default="0"),
        sa.Column("max_input_chars", sa.Integer(), nullable=False, server_default="2400"),
        sa.Column("timeout_seconds", sa.Integer(), nullable=False, server_default="60"),
        sa.Column("updated_by", sa.String(64), nullable=True),
        sa.Column("updated_at", sa.String(32), nullable=True),
    )
    op.execute("INSERT OR IGNORE INTO llm_settings (id) VALUES ('default')")


def downgrade() -> None:
    op.drop_table("llm_settings")
    for name in (
        "summary_status", "summary_source_sha256", "summary_at",
        "summary_model", "summary_llm",
    ):
        op.drop_column("events", name)
