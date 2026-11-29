"""Add notification subscriptions and delivery tracking.

Revision ID: 0008_add_notification_tables
Revises: 0007_add_alerts_and_actions
"""

import sqlalchemy as sa

from alembic import op

revision = "0008_add_notification_tables"
down_revision = "0007_add_alerts_and_actions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create notification subscription and delivery tables."""
    op.create_table(
        "notification_subscriptions",
        sa.Column("subscription_id", sa.String(64), primary_key=True),
        sa.Column("channel", sa.String(20), nullable=False),
        sa.Column(
            "location_id",
            sa.String(32),
            sa.ForeignKey("locations.location_id"),
            nullable=False,
        ),
        sa.Column("hazard_types", sa.JSON(), nullable=False),
        sa.Column("phone_number", sa.String(32), nullable=True),
        sa.Column("phone_verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("push_endpoint", sa.Text(), nullable=True),
        sa.Column("push_p256dh", sa.String(256), nullable=True),
        sa.Column("push_auth", sa.String(255), nullable=True),
        sa.Column("consent_given", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("consent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_notification_subscriptions_channel",
        "notification_subscriptions",
        ["channel"],
    )
    op.create_index(
        "ix_notification_subscriptions_location_id",
        "notification_subscriptions",
        ["location_id"],
    )
    op.create_index(
        "ix_notification_subscriptions_phone_number",
        "notification_subscriptions",
        ["phone_number"],
    )
    op.create_index(
        "ix_notification_subscriptions_is_active",
        "notification_subscriptions",
        ["is_active"],
    )
    op.create_index(
        "ix_notification_subscriptions_created_at",
        "notification_subscriptions",
        ["created_at"],
    )

    op.create_table(
        "notification_deliveries",
        sa.Column("delivery_id", sa.String(64), primary_key=True),
        sa.Column(
            "subscription_id",
            sa.String(64),
            sa.ForeignKey("notification_subscriptions.subscription_id"),
            nullable=False,
        ),
        sa.Column(
            "alert_id",
            sa.String(64),
            sa.ForeignKey("alerts.alert_id"),
            nullable=False,
        ),
        sa.Column("channel", sa.String(20), nullable=False),
        sa.Column("event_key", sa.String(128), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "subscription_id",
            "alert_id",
            "channel",
            "event_key",
            name="uq_notification_delivery_event",
        ),
    )
    op.create_index(
        "ix_notification_deliveries_subscription_id",
        "notification_deliveries",
        ["subscription_id"],
    )
    op.create_index(
        "ix_notification_deliveries_alert_id",
        "notification_deliveries",
        ["alert_id"],
    )
    op.create_index(
        "ix_notification_deliveries_channel",
        "notification_deliveries",
        ["channel"],
    )
    op.create_index(
        "ix_notification_deliveries_event_key",
        "notification_deliveries",
        ["event_key"],
    )
    op.create_index(
        "ix_notification_deliveries_status",
        "notification_deliveries",
        ["status"],
    )
    op.create_index(
        "ix_notification_deliveries_created_at",
        "notification_deliveries",
        ["created_at"],
    )


def downgrade() -> None:
    """Drop notification delivery and subscription tables."""
    op.drop_index("ix_notification_deliveries_created_at", table_name="notification_deliveries")
    op.drop_index("ix_notification_deliveries_status", table_name="notification_deliveries")
    op.drop_index("ix_notification_deliveries_event_key", table_name="notification_deliveries")
    op.drop_index("ix_notification_deliveries_channel", table_name="notification_deliveries")
    op.drop_index("ix_notification_deliveries_alert_id", table_name="notification_deliveries")
    op.drop_index(
        "ix_notification_deliveries_subscription_id", table_name="notification_deliveries"
    )
    op.drop_table("notification_deliveries")

    op.drop_index(
        "ix_notification_subscriptions_created_at", table_name="notification_subscriptions"
    )
    op.drop_index(
        "ix_notification_subscriptions_is_active", table_name="notification_subscriptions"
    )
    op.drop_index(
        "ix_notification_subscriptions_phone_number", table_name="notification_subscriptions"
    )
    op.drop_index(
        "ix_notification_subscriptions_location_id", table_name="notification_subscriptions"
    )
    op.drop_index(
        "ix_notification_subscriptions_channel", table_name="notification_subscriptions"
    )
    op.drop_table("notification_subscriptions")
