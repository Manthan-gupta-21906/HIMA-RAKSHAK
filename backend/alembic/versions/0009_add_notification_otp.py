"""Add notification_otps table for SMS phone verification.

Revision ID: 0009_add_notification_otp
Revises: 0008_add_notification_tables
"""

import sqlalchemy as sa

from alembic import op

revision = "0009_add_notification_otp"
down_revision = "0008_add_notification_tables"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "notification_otps",
        sa.Column("otp_id", sa.String(64), primary_key=True),
        sa.Column(
            "subscription_id",
            sa.String(64),
            sa.ForeignKey("notification_subscriptions.subscription_id"),
            nullable=False,
        ),
        sa.Column("otp_hash", sa.String(128), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="5"),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_notification_otps_subscription_id",
        "notification_otps",
        ["subscription_id"],
    )
    op.create_index(
        "ix_notification_otps_created_at",
        "notification_otps",
        ["created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_notification_otps_created_at", table_name="notification_otps")
    op.drop_index("ix_notification_otps_subscription_id", table_name="notification_otps")
    op.drop_table("notification_otps")
