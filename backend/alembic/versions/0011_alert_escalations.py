"""Add supervisor mapping and automatic alert escalation.

Revision ID: 0011_alert_escalations
Revises: 0010_operator_assignments
"""

import sqlalchemy as sa

from alembic import op

revision = "0011_alert_escalations"
down_revision = "0010_operator_assignments"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create supervisor and escalation tables."""
    op.create_table(
        "alert_supervisors",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column(
            "user_id",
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
            "user_id",
            "location_id",
            name="uq_alert_supervisor_location",
        ),
    )
    op.create_index(
        "ix_alert_supervisors_user_id",
        "alert_supervisors",
        ["user_id"],
    )
    op.create_index(
        "ix_alert_supervisors_location_id",
        "alert_supervisors",
        ["location_id"],
    )

    op.create_table(
        "alert_escalations",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column(
            "alert_id",
            sa.String(64),
            sa.ForeignKey("alerts.alert_id"),
            nullable=False,
        ),
        sa.Column(
            "assignment_id",
            sa.String(64),
            sa.ForeignKey("alert_assignments.id"),
            nullable=False,
        ),
        sa.Column(
            "from_operator_id",
            sa.String(64),
            sa.ForeignKey("users.user_id"),
            nullable=False,
        ),
        sa.Column(
            "supervisor_user_id",
            sa.String(64),
            sa.ForeignKey("users.user_id"),
            nullable=True,
        ),
        sa.Column("deadline_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("escalated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "status",
            sa.String(32),
            nullable=False,
            server_default="escalated",
        ),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "assignment_id",
            name="uq_alert_escalation_assignment",
        ),
    )
    op.create_index(
        "ix_alert_escalations_alert_id",
        "alert_escalations",
        ["alert_id"],
    )
    op.create_index(
        "ix_alert_escalations_assignment_id",
        "alert_escalations",
        ["assignment_id"],
    )
    op.create_index(
        "ix_alert_escalations_from_operator_id",
        "alert_escalations",
        ["from_operator_id"],
    )
    op.create_index(
        "ix_alert_escalations_supervisor_user_id",
        "alert_escalations",
        ["supervisor_user_id"],
    )
    op.create_index(
        "ix_alert_escalations_deadline_at",
        "alert_escalations",
        ["deadline_at"],
    )
    op.create_index(
        "ix_alert_escalations_status",
        "alert_escalations",
        ["status"],
    )
    op.create_index(
        "ix_alert_escalations_created_at",
        "alert_escalations",
        ["created_at"],
    )


def downgrade() -> None:
    """Drop supervisor and escalation tables."""
    op.drop_index("ix_alert_escalations_created_at", table_name="alert_escalations")
    op.drop_index("ix_alert_escalations_status", table_name="alert_escalations")
    op.drop_index("ix_alert_escalations_deadline_at", table_name="alert_escalations")
    op.drop_index("ix_alert_escalations_supervisor_user_id", table_name="alert_escalations")
    op.drop_index("ix_alert_escalations_from_operator_id", table_name="alert_escalations")
    op.drop_index("ix_alert_escalations_assignment_id", table_name="alert_escalations")
    op.drop_index("ix_alert_escalations_alert_id", table_name="alert_escalations")
    op.drop_table("alert_escalations")

    op.drop_index("ix_alert_supervisors_location_id", table_name="alert_supervisors")
    op.drop_index("ix_alert_supervisors_user_id", table_name="alert_supervisors")
    op.drop_table("alert_supervisors")
