"""复核队列增加结构化载荷，支持决策写回事件库。

Revision ID: 0002_review_payload
Revises: 0001_initial
Create Date: 2026-11-28
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0002_review_payload"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("review_queue", sa.Column("payload", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("review_queue", "payload")
