"""Add operator location and alert assignment tables.

Revision ID: 0010_operator_assignments
Revises: 0009_add_notification_otp
"""

import sqlalchemy as sa

from alembic import op

revision = "0010_operator_assignments"
down_revision = "0009_add_notification_otp"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create operator assignment tables."""
    op.create_table(
        "operator_location_assignments",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column(
            "operator_id",
            sa.String(64),
            sa.ForeignKey("users.user_id"),
            nullable=False,
        ),
        sa.Column(
            "location_id",
            sa.String(32),
            sa.ForeignKey("locations.location_id"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "operator_id",
            "location_id",
            name="uq_operator_location",
        ),
    )
    op.create_index(
        "ix_operator_location_assignments_operator_id",
        "operator_location_assignments",
        ["operator_id"],
    )
    op.create_index(
        "ix_operator_location_assignments_location_id",
        "operator_location_assignments",
        ["location_id"],
    )

    op.create_table(
        "alert_assignments",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column(
            "alert_id",
            sa.String(64),
            sa.ForeignKey("alerts.alert_id"),
            nullable=False,
        ),
        sa.Column(
            "operator_id",
            sa.String(64),
            sa.ForeignKey("users.user_id"),
            nullable=False,
        ),
        sa.Column(
            "assigned_by_user_id",
            sa.String(64),
            sa.ForeignKey("users.user_id"),
            nullable=True,
        ),
        sa.Column(
            "assignment_type",
            sa.String(20),
            nullable=False,
            server_default="automatic",
        ),
        sa.Column(
            "is_current",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column("assigned_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
    )
    op.create_index(
        "ix_alert_assignments_alert_id",
        "alert_assignments",
        ["alert_id"],
    )
    op.create_index(
        "ix_alert_assignments_operator_id",
        "alert_assignments",
        ["operator_id"],
    )
    op.create_index(
        "ix_alert_assignments_assigned_by_user_id",
        "alert_assignments",
        ["assigned_by_user_id"],
    )
    op.create_index(
        "ix_alert_assignments_is_current",
        "alert_assignments",
        ["is_current"],
    )
    op.create_index(
        "ix_alert_assignments_assigned_at",
        "alert_assignments",
        ["assigned_at"],
    )


def downgrade() -> None:
    """Drop operator assignment tables."""
    op.drop_index("ix_alert_assignments_assigned_at", table_name="alert_assignments")
    op.drop_index("ix_alert_assignments_is_current", table_name="alert_assignments")
    op.drop_index("ix_alert_assignments_assigned_by_user_id", table_name="alert_assignments")
    op.drop_index("ix_alert_assignments_operator_id", table_name="alert_assignments")
    op.drop_index("ix_alert_assignments_alert_id", table_name="alert_assignments")
    op.drop_table("alert_assignments")

    op.drop_index(
        "ix_operator_location_assignments_location_id",
        table_name="operator_location_assignments",
    )
    op.drop_index(
        "ix_operator_location_assignments_operator_id",
        table_name="operator_location_assignments",
    )
    op.drop_table("operator_location_assignments")
