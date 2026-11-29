"""Alembic migration for immutable alert status history table.

Revision ID: 0009_add_alert_history
Revises: 0008_add_alert_safe_verification_count
Create Date: 2026-11-29 14:15:00
"""

import sqlalchemy as sa

from alembic import op

revision = "0009_add_alert_history"
down_revision = "0008_add_alert_safe_verification_count"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "alert_history",
        sa.Column("history_id", sa.String(length=64), primary_key=True),
        sa.Column(
            "alert_id",
            sa.String(length=64),
            sa.ForeignKey("alerts.alert_id"),
            nullable=False,
        ),
        sa.Column("previous_status", sa.String(length=32), nullable=True),
        sa.Column("new_status", sa.String(length=32), nullable=False),
        sa.Column("changed_by", sa.String(length=64), nullable=False),
        sa.Column("action_note", sa.Text(), nullable=True),
        sa.Column("changed_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_alert_history_alert_id", "alert_history", ["alert_id"])
    op.create_index("ix_alert_history_new_status", "alert_history", ["new_status"])
    op.create_index("ix_alert_history_changed_at", "alert_history", ["changed_at"])


def downgrade() -> None:
    op.drop_index("ix_alert_history_changed_at", table_name="alert_history")
    op.drop_index("ix_alert_history_new_status", table_name="alert_history")
    op.drop_index("ix_alert_history_alert_id", table_name="alert_history")
    op.drop_table("alert_history")
