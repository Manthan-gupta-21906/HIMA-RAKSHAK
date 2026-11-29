"""Tests for automatic alert escalation, supervisor designation, and cancellation."""

from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from alembic import command
from app.api.routes.alerts import _get_db as alerts_get_db
from app.api.routes.escalations import _get_db as escalations_get_db
from app.core.security import create_access_token
from app.db.session import create_db_engine, get_session_factory
from app.main import app
from app.models import (
    AlertActionModel,
    AlertAssignmentModel,
    AlertEscalationModel,
    LocationModel,
    OperatorLocationAssignmentModel,
    UserModel,
)
from app.models.user import UserRole
from app.repositories.alert_escalation_repository import (
    AlertEscalationRepository,
)

BACKEND_DIR = Path(__file__).resolve().parents[2]


@pytest.fixture()
def escalation_env(
    tmp_path: Path,
) -> Generator[tuple[TestClient, Session], None, None]:
    db_url = f"sqlite:///{tmp_path / 'test_escalations.db'}"
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(cfg, "head")

    engine = create_db_engine(db_url)
    factory = get_session_factory(engine)
    session = factory()

    session.add_all(
        [
            LocationModel(
                location_id="KATRA",
                name="Katra",
                admin_unit="Reasi District, J&K",
                latitude=32.9916,
                longitude=74.9318,
                geom={"type": "Point", "coordinates": [74.9318, 32.9916]},
                supported_hazards=["flood", "avalanche"],
                coverage_status="supported",
                coverage_note="Test Katra",
                is_demo_fixture=True,
                provenance="test",
            ),
            UserModel(
                user_id="admin-1",
                username="admin_user",
                hashed_password="x",
                full_name="Admin Supervisor",
                role=UserRole.ADMIN.value,
                is_active=True,
                is_demo_fixture=True,
            ),
            UserModel(
                user_id="op-1",
                username="operator_1",
                hashed_password="x",
                full_name="Operator 1",
                role=UserRole.DISTRICT_OPERATOR.value,
                is_active=True,
                is_demo_fixture=True,
            ),
            UserModel(
                user_id="op-2",
                username="operator_2",
                hashed_password="x",
                full_name="Operator 2",
                role=UserRole.DISTRICT_OPERATOR.value,
                is_active=True,
                is_demo_fixture=True,
            ),
            OperatorLocationAssignmentModel(
                id="map-op1",
                operator_id="op-1",
                location_id="KATRA",
                created_at=datetime.now(UTC),
            ),
            OperatorLocationAssignmentModel(
                id="map-op2",
                operator_id="op-2",
                location_id="KATRA",
                created_at=datetime.now(UTC),
            ),
        ]
    )
    session.commit()

    def _override_db() -> Generator[Session, None, None]:
        yield session

    app.dependency_overrides[alerts_get_db] = _override_db
    app.dependency_overrides[escalations_get_db] = _override_db
    try:
        with TestClient(app) as client:
            yield client, session
    finally:
        app.dependency_overrides.clear()
        session.close()


def _auth_header(username: str, role: UserRole) -> dict[str, str]:
    token = create_access_token(subject=username, role=role.value)
    return {"Authorization": f"Bearer {token}"}


def test_escalation_deadlines_no_duplicates_and_supervisor_promotion(
    escalation_env: tuple[TestClient, Session],
) -> None:
    client, session = escalation_env
    admin_headers = _auth_header("admin_user", UserRole.ADMIN)
    op2_headers = _auth_header("operator_2", UserRole.DISTRICT_OPERATOR)
    now = datetime.now(UTC)

    # CRITICAL alert assigned 3 minutes ago (deadline 2 min -> overdue)
    # LOW alert assigned 60 minutes ago (never escalates)
    session.add_all(
        [
            AlertActionModel(
                alert_id="alert-crit-1",
                location_id="KATRA",
                hazard_type="avalanche",
                risk_id="risk-crit-1",
                priority_level="CRITICAL",
                priority_score=0.95,
                title="CRITICAL Avalanche Alert",
                recommendation="Act immediately.",
                explanation=["Extreme risk"],
                status="active",
                is_official_warning=False,
                created_at=now - timedelta(minutes=3),
            ),
            AlertActionModel(
                alert_id="alert-low-1",
                location_id="KATRA",
                hazard_type="flood",
                risk_id="risk-low-1",
                priority_level="LOW",
                priority_score=0.2,
                title="LOW Flood Alert",
                recommendation="Monitor.",
                explanation=["Low risk"],
                status="active",
                is_official_warning=False,
                created_at=now - timedelta(minutes=60),
            ),
            AlertAssignmentModel(
                id="asgn-crit-1",
                alert_id="alert-crit-1",
                operator_id="op-1",
                assignment_type="automatic",
                is_current=True,
                assigned_at=now - timedelta(minutes=3),
            ),
            AlertAssignmentModel(
                id="asgn-low-1",
                alert_id="alert-low-1",
                operator_id="op-1",
                assignment_type="automatic",
                is_current=True,
                assigned_at=now - timedelta(minutes=60),
            ),
        ]
    )
    session.commit()

    # Non-assigned operator cannot acknowledge someone else's alert
    forbidden_ack = client.post(
        "/alerts/alert-crit-1/acknowledge",
        json={"note": "Not mine"},
        headers=op2_headers,
    )
    assert forbidden_ack.status_code == 403

    # Before supervisor designation -> awaiting_supervisor
    repo = AlertEscalationRepository(session)
    assert repo.process_due_escalations(now=now) == 1
    assert repo.process_due_escalations(now=now + timedelta(seconds=15)) == 0

    rows = repo.list_escalations("alert-crit-1")
    assert len(rows) == 1
    assert rows[0].status == "awaiting_supervisor"
    assert rows[0].supervisor_user_id is None
    assert repo.list_escalations("alert-low-1") == []

    # Designate admin supervisor via API -> next run promotes to escalated
    sup_res = client.post(
        "/escalations/supervisors",
        json={"user_id": "admin-1", "location_id": "KATRA"},
        headers=admin_headers,
    )
    assert sup_res.status_code == 201

    assert repo.process_due_escalations(now=now + timedelta(seconds=30)) == 1
    history_res = client.get("/escalations/alerts/alert-crit-1", headers=admin_headers)
    assert history_res.status_code == 200
    assert history_res.json()["total"] == 1
    item = history_res.json()["items"][0]
    assert item["status"] == "escalated"
    assert item["supervisor_user_id"] == "admin-1"
    assert item["escalated_at"] is not None


def test_acknowledge_cancels_awaiting_escalation_and_prevents_escalation(
    escalation_env: tuple[TestClient, Session],
) -> None:
    client, session = escalation_env
    op1_headers = _auth_header("operator_1", UserRole.DISTRICT_OPERATOR)
    now = datetime.now(UTC)

    session.add_all(
        [
            AlertActionModel(
                alert_id="alert-high-1",
                location_id="KATRA",
                hazard_type="flood",
                risk_id="risk-high-1",
                priority_level="HIGH",
                priority_score=0.8,
                title="HIGH Flood Alert",
                recommendation="Check gauges.",
                explanation=["High rainfall"],
                status="active",
                is_official_warning=False,
                created_at=now - timedelta(minutes=6),
            ),
            AlertAssignmentModel(
                id="asgn-high-1",
                alert_id="alert-high-1",
                operator_id="op-1",
                assignment_type="automatic",
                is_current=True,
                assigned_at=now - timedelta(minutes=6),
            ),
        ]
    )
    session.commit()

    repo = AlertEscalationRepository(session)
    assert repo.process_due_escalations(now=now) == 1
    assert repo.list_escalations("alert-high-1")[0].status == "awaiting_supervisor"

    ack_res = client.post(
        "/alerts/alert-high-1/acknowledge",
        json={"note": "Acknowledged by op-1"},
        headers=op1_headers,
    )
    assert ack_res.status_code == 200

    repo.process_due_escalations(now=now + timedelta(seconds=15))
    esc = session.scalars(
        select(AlertEscalationModel).where(
            AlertEscalationModel.alert_id == "alert-high-1"
        )
    ).first()
    assert esc is not None
    assert esc.status == "cancelled"
