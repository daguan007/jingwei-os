"""来源记录的证据级（从主题注册表下推）。

Revision ID: 0010_occurrence_evidence_tier
Revises: 0009_research_categories
Create Date: 2026-11-30
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0010_occurrence_evidence_tier"
down_revision = "0009_research_categories"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "event_occurrences",
        sa.Column("evidence_tier", sa.Text(), nullable=True),
    )
    # 存量来源记录回填当前主题证据级，无需重新同步即可在详情中看到
    op.execute(
        "UPDATE event_occurrences SET evidence_tier = ("
        "SELECT evidence_tier FROM source_themes "
        "WHERE source_themes.theme = event_occurrences.theme)"
    )


def downgrade() -> None:
    op.drop_column("event_occurrences", "evidence_tier")
