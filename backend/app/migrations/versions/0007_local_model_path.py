"""本地模型迁入项目：默认 Qwen 路径改为 system/models 下的相对路径。

Revision ID: 0007_local_model_path
Revises: 0006_llm_summaries
Create Date: 2026-11-29
"""
from __future__ import annotations

from alembic import op

revision = "0007_local_model_path"
down_revision = "0006_llm_summaries"
branch_labels = None
depends_on = None

MODEL_DIR = "qwen--Qwen2.5-0.5B-Instruct"


def upgrade() -> None:
    # 只迁移默认值或未显式改过的 HF ID；保留管理员自定义路径
    op.execute(
        "UPDATE llm_settings SET qwen_model = '"
        + MODEL_DIR
        + "' WHERE id = 'default' AND qwen_model IN "
        "('Qwen/Qwen2.5-0.5B-Instruct', '')"
    )


def downgrade() -> None:
    op.execute(
        "UPDATE llm_settings SET qwen_model = 'Qwen/Qwen2.5-0.5B-Instruct' "
        "WHERE id = 'default' AND qwen_model = '" + MODEL_DIR + "'"
    )
