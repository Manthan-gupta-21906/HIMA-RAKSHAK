"""Alembic migration to add safe_verification_count to alerts.

Revision ID: 0008_add_alert_safe_verification_count
Revises: 0007_add_alerts_and_actions
Create Date: 2026-11-29 13:55:00
"""

import sqlalchemy as sa

from alembic import op

revision = "0008_add_alert_safe_verification_count"
down_revision = "0007_add_alerts_and_actions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "alerts",
        sa.Column(
            "safe_verification_count",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
    )


def downgrade() -> None:
    op.drop_column("alerts", "safe_verification_count")
