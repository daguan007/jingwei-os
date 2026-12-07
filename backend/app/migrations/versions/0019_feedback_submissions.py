"""史料校正与补充反馈：提交表与附件表。

Revision ID: 0019_feedback_submissions
Revises: 0018_research_report_versions
Create Date: 2026-12-01
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0019_feedback_submissions"
down_revision = "0018_research_report_versions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "feedback_submissions",
        sa.Column("submission_id", sa.Text(), primary_key=True),
        sa.Column("user_id", sa.Text(), nullable=False),
        sa.Column("username", sa.Text(), nullable=False),
        sa.Column("created_at", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.Text(), nullable=True),
        sa.Column("target_type", sa.Text(), nullable=False),
        sa.Column("target_id", sa.Text(), nullable=False),
        sa.Column("target_theme", sa.Text(), nullable=False, default=""),
        sa.Column("target_title", sa.Text(), nullable=False, default=""),
        sa.Column("target_url", sa.Text(), nullable=False, default=""),
        sa.Column("category", sa.Text(), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("detail", sa.Text(), nullable=False, default=""),
        sa.Column("proposed_value", sa.Text(), nullable=False, default=""),
        sa.Column("evidence_quote", sa.Text(), nullable=False, default=""),
        sa.Column("status", sa.Text(), nullable=False, default="submitted"),
        sa.Column("handled_by", sa.Text(), nullable=True),
        sa.Column("handled_at", sa.Text(), nullable=True),
        sa.Column("handler_note", sa.Text(), nullable=False, default=""),
        sa.Column("withdrawn_at", sa.Text(), nullable=True),
        sa.Column("review_item_id", sa.Text(), nullable=True),
    )
    op.create_index(
        "idx_feedback_user_time", "feedback_submissions", ["user_id", "created_at"]
    )
    op.create_index(
        "idx_feedback_status_time", "feedback_submissions", ["status", "created_at"]
    )
    op.create_table(
        "feedback_attachments",
        sa.Column("attachment_id", sa.Text(), primary_key=True),
        sa.Column("submission_id", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("original_name", sa.Text(), nullable=False),
        sa.Column("stored_name", sa.Text(), nullable=False, default=""),
        sa.Column("content_type", sa.Text(), nullable=False, default=""),
        sa.Column("size", sa.Integer(), nullable=False, default=0),
        sa.Column("sha256", sa.Text(), nullable=False, default=""),
        sa.Column("url", sa.Text(), nullable=False, default=""),
        sa.Column("created_at", sa.Text(), nullable=False),
    )
    op.create_index(
        "idx_feedback_attachments_submission",
        "feedback_attachments", ["submission_id"],
    )


def downgrade() -> None:
    op.drop_index("idx_feedback_attachments_submission", table_name="feedback_attachments")
    op.drop_table("feedback_attachments")
    op.drop_index("idx_feedback_status_time", table_name="feedback_submissions")
    op.drop_index("idx_feedback_user_time", table_name="feedback_submissions")
    op.drop_table("feedback_submissions")
