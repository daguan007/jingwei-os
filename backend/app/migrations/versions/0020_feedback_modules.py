"""补齐反馈与材料可见性功能开关（存量库不重建）。

Revision ID: 0020_feedback_modules
Revises: 0019_feedback_submissions
Create Date: 2026-12-01
"""
from __future__ import annotations

from alembic import op

revision = "0020_feedback_modules"
down_revision = "0019_feedback_submissions"
branch_labels = None
depends_on = None

MODULES = [
    ("feedback", "史料反馈", "archive", "/me/feedback", "feedback", 0, 90),
    ("admin_materials", "材料可见性", "admin", "/admin/materials", "lock", 0, 170),
    ("admin_feedback", "反馈管理", "admin", "/admin/feedback", "feedback", 0, 190),
]


def upgrade() -> None:
    for key, label, group, path, icon, public, order in MODULES:
        op.execute(
            "INSERT OR IGNORE INTO feature_flags "
            "(module_key, label, module_group, path, icon, visible, public, "
            "required_role, log_access, locked, sort_order, description, updated_by) "
            "VALUES "
            f"('{key}', '{label}', '{group}', '{path}', '{icon}', 1, {public}, "
            f"'{('viewer' if group == 'archive' else 'admin')}', 1, 0, {order}, '', 'migration')"
        )


def downgrade() -> None:
    for key, _, _, _, _, _, _ in MODULES:
        op.execute(f"DELETE FROM feature_flags WHERE module_key='{key}'")
