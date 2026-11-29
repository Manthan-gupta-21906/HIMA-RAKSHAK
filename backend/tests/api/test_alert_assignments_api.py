"""API tests for manual alert assignment, reassignment, and operator views."""

from collections.abc import Generator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from alembic import command
from app.api.routes.alerts import _get_db
from app.core.security import create_access_token
from app.db.session import create_db_engine, get_session_factory
from app.main import app
from app.models import (
    AlertActionModel,
    AlertAssignmentModel,
    LocationModel,
    OperatorLocationAssignmentModel,
    UserModel,
)
from app.models.user import UserRole

BACKEND_DIR = Path(__file__).resolve().parents[2]


@pytest.fixture()
def assignment_api_client(
    tmp_path: Path,
) -> Generator[tuple[TestClient, Session], None, None]:
    db_url = f"sqlite:///{tmp_path / 'test_alert_assignments_api.db'}"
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
                user_id="admin-1",
                username="admin_user",
                hashed_password="x",
                full_name="Admin User",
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
            UserModel(
                user_id="op-reasi",
                username="operator_reasi",
                hashed_password="x",
                full_name="Operator Reasi",
                role=UserRole.DISTRICT_OPERATOR.value,
                is_active=True,
                is_demo_fixture=True,
            ),
            UserModel(
                user_id="viewer-1",
                username="viewer_1",
                hashed_password="x",
                full_name="Viewer 1",
                role=UserRole.VIEWER.value,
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
            OperatorLocationAssignmentModel(
                id="map-reasi",
                operator_id="op-reasi",
                location_id="REASI",
                created_at=datetime.now(UTC),
            ),
            AlertActionModel(
                alert_id="alert-open-1",
                location_id="KATRA",
                hazard_type="flood",
                risk_id="risk-open-1",
                priority_level="HIGH",
                priority_score=0.85,
                title="HIGH Flood Alert — KATRA",
                recommendation="Monitor river gauge.",
                explanation=["High rainfall"],
                status="active",
                is_official_warning=False,
                created_at=datetime.now(UTC),
            ),
            AlertActionModel(
                alert_id="alert-resolved-1",
                location_id="KATRA",
                hazard_type="flood",
                risk_id="risk-resolved-1",
                priority_level="MEDIUM",
                priority_score=0.5,
                title="MEDIUM Flood Alert — KATRA",
                recommendation="Routine watch.",
                explanation=["Moderate rainfall"],
                status="resolved",
                is_official_warning=False,
                created_at=datetime.now(UTC),
            ),
        ]
    )
    session.commit()

    def _override_db() -> Generator[Session, None, None]:
        yield session

    app.dependency_overrides[_get_db] = _override_db
    try:
        with TestClient(app) as client:
            yield client, session
    finally:
        app.dependency_overrides.clear()
        session.close()


def _auth_header(username: str, role: UserRole) -> dict[str, str]:
    token = create_access_token(subject=username, role=role.value)
    return {"Authorization": f"Bearer {token}"}


def test_manual_assign_view_and_reassign_flow(
    assignment_api_client: tuple[TestClient, Session],
) -> None:
    client, session = assignment_api_client
    admin_headers = _auth_header("admin_user", UserRole.ADMIN)
    op1_headers = _auth_header("operator_1", UserRole.DISTRICT_OPERATOR)
    op2_headers = _auth_header("operator_2", UserRole.DISTRICT_OPERATOR)

    # Public visitor can view alert list without login
    public_res = client.get("/alerts")
    assert public_res.status_code == 200
    assert public_res.json()["total"] == 2

    # Reassigning an unassigned alert returns 404
    unassigned_reassign = client.post(
        "/alerts/alert-open-1/reassign",
        json={"operator_id": "op-1"},
        headers=admin_headers,
    )
    assert unassigned_reassign.status_code == 404

    # Admin manually assigns an unassigned alert
    assign_res = client.post(
        "/alerts/alert-open-1/assign",
        json={"operator_id": "op-1", "reason": "Flood monitoring"},
        headers=admin_headers,
    )
    assert assign_res.status_code == 201
    assign_body = assign_res.json()
    assert assign_body["operator_id"] == "op-1"
    assert assign_body["assigned_by_user_id"] == "admin-1"
    assert assign_body["assignment_type"] == "manual"
    assert assign_body["is_current"] is True

    # Assigning again while already assigned returns 409
    dup_res = client.post(
        "/alerts/alert-open-1/assign",
        json={"operator_id": "op-2"},
        headers=admin_headers,
    )
    assert dup_res.status_code == 409

    # Reassigning to the same operator returns 409
    same_res = client.post(
        "/alerts/alert-open-1/reassign",
        json={"operator_id": "op-1"},
        headers=admin_headers,
    )
    assert same_res.status_code == 409

    # Assigned operator and admin can view current assignment; another operator gets 403
    get_res = client.get("/alerts/alert-open-1/assignment", headers=op1_headers)
    assert get_res.status_code == 200
    assert get_res.json()["operator_id"] == "op-1"
    assert (
        client.get("/alerts/alert-open-1/assignment", headers=admin_headers).status_code
        == 200
    )
    assert (
        client.get("/alerts/alert-open-1/assignment", headers=op2_headers).status_code
        == 403
    )

    # Operator views alerts assigned to them
    me_res = client.get("/alerts/assigned-to-me", headers=op1_headers)
    assert me_res.status_code == 200
    assert me_res.json()["total"] == 1
    assert me_res.json()["items"][0]["alert"]["alert_id"] == "alert-open-1"

    # Admin reassigns alert to op-2 and preserves history
    reassign_res = client.post(
        "/alerts/alert-open-1/reassign",
        json={"operator_id": "op-2", "reason": "Shift handover"},
        headers=admin_headers,
    )
    assert reassign_res.status_code == 200
    reassign_body = reassign_res.json()
    assert reassign_body["operator_id"] == "op-2"
    assert reassign_body["is_current"] is True
    assert reassign_body["assignment_type"] == "manual"

    history = session.scalars(
        select(AlertAssignmentModel)
        .where(AlertAssignmentModel.alert_id == "alert-open-1")
        .order_by(AlertAssignmentModel.assigned_at.asc())
    ).all()
    assert len(history) == 2
    assert history[0].operator_id == "op-1"
    assert history[0].is_current is False
    assert history[0].ended_at is not None
    assert history[1].operator_id == "op-2"
    assert history[1].is_current is True


def test_assignment_validation_and_permissions(
    assignment_api_client: tuple[TestClient, Session],
) -> None:
    client, _session = assignment_api_client
    admin_headers = _auth_header("admin_user", UserRole.ADMIN)
    op1_headers = _auth_header("operator_1", UserRole.DISTRICT_OPERATOR)
    viewer_headers = _auth_header("viewer_1", UserRole.VIEWER)

    # Operator from a different location is rejected with 422
    wrong_loc = client.post(
        "/alerts/alert-open-1/assign",
        json={"operator_id": "op-reasi"},
        headers=admin_headers,
    )
    assert wrong_loc.status_code == 422

    # Resolved alert cannot be assigned
    resolved = client.post(
        "/alerts/alert-resolved-1/assign",
        json={"operator_id": "op-1"},
        headers=admin_headers,
    )
    assert resolved.status_code == 409

    # District operator cannot call admin-only endpoints
    assert (
        client.post(
            "/alerts/alert-open-1/assign",
            json={"operator_id": "op-1"},
            headers=op1_headers,
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/alerts/alert-open-1/reassign",
            json={"operator_id": "op-2"},
            headers=op1_headers,
        ).status_code
        == 403
    )

    # Viewer cannot call any assignment or acknowledge endpoint
    assert client.get("/alerts/assigned-to-me", headers=viewer_headers).status_code == 403
    assert (
        client.get("/alerts/alert-open-1/assignment", headers=viewer_headers).status_code
        == 403
    )
    assert (
        client.post(
            "/alerts/alert-open-1/acknowledge",
            json={"note": "Attempt"},
            headers=viewer_headers,
        ).status_code
        == 403
    )
