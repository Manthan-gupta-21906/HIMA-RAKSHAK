"""Tests for automatic operator assignment selection and workload rules."""

from datetime import UTC, datetime
from pathlib import Path

import pytest
from alembic.config import Config
from sqlalchemy import select
from sqlalchemy.orm import Session

from alembic import command
from app.db.session import create_db_engine, get_session_factory
from app.models import (
    AlertActionModel,
    AlertAssignmentModel,
    LocationModel,
    OperatorLocationAssignmentModel,
    UserModel,
)
from app.models.user import UserRole
from app.repositories.operator_assignment_repository import (
    OperatorAssignmentRepository,
)
from app.services.operator_assignment_service import (
    OperatorAssignmentService,
)

BACKEND_DIR = Path(__file__).resolve().parents[2]


@pytest.fixture()
def assignment_db(tmp_path: Path) -> Session:
    db_url = f"sqlite:///{tmp_path / 'test_operator_assignment.db'}"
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
                name="Katra — Trikuta Foothills",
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
            LocationModel(
                location_id="REASI",
                name="Reasi",
                admin_unit="Reasi District, J&K",
                latitude=33.08,
                longitude=74.83,
                geom={"type": "Point", "coordinates": [74.83, 33.08]},
                supported_hazards=["flood"],
                coverage_status="supported",
                coverage_note="Test Reasi",
                is_demo_fixture=True,
                provenance="test",
            ),
            UserModel(
                user_id="operator-101",
                username="op101",
                hashed_password="x",
                full_name="Operator 101",
                role=UserRole.DISTRICT_OPERATOR.value,
                is_active=True,
                is_demo_fixture=True,
            ),
            UserModel(
                user_id="operator-102",
                username="op102",
                hashed_password="x",
                full_name="Operator 102",
                role=UserRole.DISTRICT_OPERATOR.value,
                is_active=True,
                is_demo_fixture=True,
            ),
            UserModel(
                user_id="operator-inactive",
                username="op_inactive",
                hashed_password="x",
                full_name="Inactive Operator",
                role=UserRole.DISTRICT_OPERATOR.value,
                is_active=False,
                is_demo_fixture=True,
            ),
            UserModel(
                user_id="viewer-101",
                username="viewer101",
                hashed_password="x",
                full_name="Viewer 101",
                role=UserRole.VIEWER.value,
                is_active=True,
                is_demo_fixture=True,
            ),
        ]
    )
    session.commit()
    try:
        yield session
    finally:
        session.close()


def _add_alert(
    session: Session,
    alert_id: str,
    location_id: str = "KATRA",
    status: str = "active",
) -> None:
    session.add(
        AlertActionModel(
            alert_id=alert_id,
            location_id=location_id,
            hazard_type="avalanche",
            risk_id=f"risk-{alert_id}",
            priority_level="HIGH",
            priority_score=0.8,
            title=f"Alert {alert_id}",
            recommendation="Take action",
            explanation=["High hazard"],
            status=status,
            is_official_warning=False,
            created_at=datetime.now(UTC),
        )
    )
    session.commit()


def _map_operator(
    session: Session,
    mapping_id: str,
    operator_id: str,
    location_id: str,
) -> None:
    session.add(
        OperatorLocationAssignmentModel(
            id=mapping_id,
            operator_id=operator_id,
            location_id=location_id,
            created_at=datetime.now(UTC),
        )
    )
    session.commit()


def test_assigns_single_eligible_operator(assignment_db: Session) -> None:
    _map_operator(assignment_db, "map-1", "operator-101", "KATRA")
    _add_alert(assignment_db, "alert-test-100", "KATRA")

    service = OperatorAssignmentService(OperatorAssignmentRepository(assignment_db))
    result = service.assign_alert(alert_id="alert-test-100", location_id="KATRA")

    assert result is not None
    assert result.operator_id == "operator-101"
    assert result.assignment_type == "automatic"
    assert result.is_current is True


def test_assigns_operator_with_lowest_workload(assignment_db: Session) -> None:
    _map_operator(assignment_db, "map-1", "operator-101", "KATRA")
    _map_operator(assignment_db, "map-2", "operator-102", "KATRA")

    _add_alert(assignment_db, "alert-existing-1", "KATRA", status="active")
    _add_alert(assignment_db, "alert-existing-2", "KATRA", status="in_progress")
    _add_alert(assignment_db, "alert-test-101", "KATRA", status="active")

    assignment_db.add_all(
        [
            AlertAssignmentModel(
                id="asgn-existing-1",
                alert_id="alert-existing-1",
                operator_id="operator-101",
                assignment_type="automatic",
                is_current=True,
                assigned_at=datetime.now(UTC),
            ),
            AlertAssignmentModel(
                id="asgn-existing-2",
                alert_id="alert-existing-2",
                operator_id="operator-101",
                assignment_type="automatic",
                is_current=True,
                assigned_at=datetime.now(UTC),
            ),
        ]
    )
    assignment_db.commit()

    service = OperatorAssignmentService(OperatorAssignmentRepository(assignment_db))
    result = service.assign_alert(alert_id="alert-test-101", location_id="KATRA")

    assert result is not None
    assert result.operator_id == "operator-102"
    assert result.assignment_type == "automatic"
    assert result.is_current is True


def test_tie_breaks_by_smaller_user_id(assignment_db: Session) -> None:
    _map_operator(assignment_db, "map-1", "operator-102", "KATRA")
    _map_operator(assignment_db, "map-2", "operator-101", "KATRA")
    _add_alert(assignment_db, "alert-tie-1", "KATRA")

    service = OperatorAssignmentService(OperatorAssignmentRepository(assignment_db))
    result = service.assign_alert(alert_id="alert-tie-1", location_id="KATRA")

    assert result is not None
    assert result.operator_id == "operator-101"


def test_returns_none_when_no_operator_is_available(assignment_db: Session) -> None:
    _map_operator(assignment_db, "map-1", "operator-101", "KATRA")
    _add_alert(assignment_db, "alert-test-102", "REASI")

    service = OperatorAssignmentService(OperatorAssignmentRepository(assignment_db))
    result = service.assign_alert(alert_id="alert-test-102", location_id="REASI")

    assert result is None


def test_excludes_inactive_and_viewer_users(assignment_db: Session) -> None:
    _map_operator(assignment_db, "map-1", "operator-inactive", "KATRA")
    _map_operator(assignment_db, "map-2", "viewer-101", "KATRA")
    _add_alert(assignment_db, "alert-test-103", "KATRA")

    service = OperatorAssignmentService(OperatorAssignmentRepository(assignment_db))
    result = service.assign_alert(alert_id="alert-test-103", location_id="KATRA")

    assert result is None


def test_returns_existing_current_assignment_without_duplicating(
    assignment_db: Session,
) -> None:
    _map_operator(assignment_db, "map-1", "operator-101", "KATRA")
    _map_operator(assignment_db, "map-2", "operator-102", "KATRA")
    _add_alert(assignment_db, "alert-test-104", "KATRA")

    service = OperatorAssignmentService(OperatorAssignmentRepository(assignment_db))
    first = service.assign_alert(alert_id="alert-test-104", location_id="KATRA")
    second = service.assign_alert(alert_id="alert-test-104", location_id="KATRA")

    assert first is not None
    assert second is not None
    assert second.id == first.id
    rows = assignment_db.scalars(
        select(AlertAssignmentModel).where(
            AlertAssignmentModel.alert_id == "alert-test-104"
        )
    ).all()
    assert len(rows) == 1


def test_resolved_and_historical_assignments_not_counted_in_workload(
    assignment_db: Session,
) -> None:
    _map_operator(assignment_db, "map-1", "operator-101", "KATRA")
    _map_operator(assignment_db, "map-2", "operator-102", "KATRA")

    _add_alert(assignment_db, "alert-resolved", "KATRA", status="resolved")
    _add_alert(assignment_db, "alert-hist", "KATRA", status="active")
    _add_alert(assignment_db, "alert-active-102", "KATRA", status="acknowledged")
    _add_alert(assignment_db, "alert-new", "KATRA", status="active")

    assignment_db.add_all(
        [
            AlertAssignmentModel(
                id="asgn-resolved",
                alert_id="alert-resolved",
                operator_id="operator-101",
                assignment_type="automatic",
                is_current=True,
                assigned_at=datetime.now(UTC),
            ),
            AlertAssignmentModel(
                id="asgn-hist",
                alert_id="alert-hist",
                operator_id="operator-101",
                assignment_type="automatic",
                is_current=False,
                assigned_at=datetime.now(UTC),
            ),
            AlertAssignmentModel(
                id="asgn-active-102",
                alert_id="alert-active-102",
                operator_id="operator-102",
                assignment_type="automatic",
                is_current=True,
                assigned_at=datetime.now(UTC),
            ),
        ]
    )
    assignment_db.commit()

    service = OperatorAssignmentService(OperatorAssignmentRepository(assignment_db))
    result = service.assign_alert(alert_id="alert-new", location_id="KATRA")

    assert result is not None
    assert result.operator_id == "operator-101"
