"""API tests for alert lifecycle transitions, HTTP 409/404 handling, and history audit."""

from collections.abc import Generator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.api.routes.alerts import _get_db
from app.core.security import create_access_token
from app.db.base import Base
from app.db.session import create_db_engine, get_session_factory
from app.main import app
from app.models.alert import AlertActionModel, AlertHistoryModel  # noqa: F401
from app.models.location import LocationModel
from app.repositories.alert_repository import AlertRepository
from app.schemas.alert import AlertActionRecord, AlertStatus
from app.schemas.common import HazardType

client = TestClient(app)


@pytest.fixture(autouse=True)
def _isolated_alerts_db(tmp_path: Path) -> Generator[Session, None, None]:
    """Provide an isolated SQLite DB with one location and one ACTIVE alert."""
    db_url = f"sqlite:///{tmp_path / 'test_alerts_api.db'}"
    engine = create_db_engine(db_url)
    Base.metadata.create_all(bind=engine)
    factory = get_session_factory(engine)
    session = factory()

    session.add(
        LocationModel(
            location_id="JK-GUL-01",
            name="Gulmarg — Affarwat Ridge",
            admin_unit="Baramulla District, J&K",
            latitude=34.0484,
            longitude=74.3805,
            geom={"type": "Point", "coordinates": [74.3805, 34.0484]},
            supported_hazards=["avalanche"],
            coverage_status="supported",
            coverage_note="Avalanche pilot",
            is_demo_fixture=True,
            provenance="test",
        )
    )
    session.commit()

    repo = AlertRepository(session)
    repo.create(
        AlertActionRecord(
            alert_id="alert-avalanche-001",
            location_id="JK-GUL-01",
            hazard_type=HazardType.AVALANCHE,
            risk_id=None,
            priority_level="CRITICAL",
            priority_score=0.92,
            title="CRITICAL Avalanche Alert — JK-GUL-01",
            recommendation="Restrict high-altitude corridor movement.",
            explanation=["Critical snowpack instability"],
            status=AlertStatus.ACTIVE,
            is_official_warning=False,
            created_at=datetime.now(UTC),
        )
    )

    def _override_get_db() -> Generator[Session, None, None]:
        db = factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[_get_db] = _override_get_db
    try:
        yield session
    finally:
        app.dependency_overrides.pop(_get_db, None)
        session.close()
        engine.dispose()


def _operator_headers(username: str = "op_gulmarg") -> dict[str, str]:
    token = create_access_token(username, "district_operator")
    return {"Authorization": f"Bearer {token}"}


def _viewer_headers() -> dict[str, str]:
    token = create_access_token("public_viewer", "viewer")
    return {"Authorization": f"Bearer {token}"}


def test_complete_alert_lifecycle_and_history_audit() -> None:
    """Verify ACTIVE -> ACKNOWLEDGED -> IN_PROGRESS -> RESOLVED and history records."""
    # 1. Public visitor sees ACTIVE alert and initial history without operator identity
    list_res = client.get("/alerts")
    assert list_res.status_code == 200
    assert list_res.json()["total"] == 1
    assert list_res.json()["items"][0]["status"] == "active"

    # Invalid direct jump ACTIVE -> IN_PROGRESS or ACTIVE -> RESOLVED returns 409
    op_headers = _operator_headers("op_gulmarg")
    jump_res = client.patch(
        "/alerts/alert-avalanche-001/action",
        json={"status": "in_progress", "action_note": "Skipping ack"},
        headers=op_headers,
    )
    assert jump_res.status_code == 409

    resolve_early = client.patch(
        "/alerts/alert-avalanche-001/action",
        json={"status": "resolved"},
        headers=op_headers,
    )
    assert resolve_early.status_code == 409

    # 2. Operator acknowledges ACTIVE alert
    ack_res = client.post(
        "/alerts/alert-avalanche-001/acknowledge",
        json={"note": "Alert accepted by Gulmarg desk."},
        headers=op_headers,
    )
    assert ack_res.status_code == 200
    assert ack_res.json()["status"] == "acknowledged"
    assert ack_res.json()["acknowledged_by"] == "op_gulmarg"
    assert ack_res.json()["action_note"] == "Alert accepted by Gulmarg desk."

    # 3. Operator moves ACKNOWLEDGED -> IN_PROGRESS with new note
    prog_res = client.patch(
        "/alerts/alert-avalanche-001/action",
        json={
            "status": "in_progress",
            "action_note": "Local response team informed; vulnerable road section inspected.",
        },
        headers=op_headers,
    )
    assert prog_res.status_code == 200
    assert prog_res.json()["status"] == "in_progress"

    # 4. Operator resolves IN_PROGRESS -> RESOLVED without new note (preserves previous note)
    res_done = client.patch(
        "/alerts/alert-avalanche-001/action",
        json={"status": "resolved"},
        headers=_operator_headers("op_supervisor"),
    )
    assert res_done.status_code == 200
    assert res_done.json()["status"] == "resolved"
    assert (
        res_done.json()["action_note"]
        == "Local response team informed; vulnerable road section inspected."
    )

    # 5. Resolved alert cannot be acknowledged again or transitioned back -> 409
    re_ack = client.post(
        "/alerts/alert-avalanche-001/acknowledge",
        json={"note": "Retry"},
        headers=op_headers,
    )
    assert re_ack.status_code == 409

    re_open = client.patch(
        "/alerts/alert-avalanche-001/action",
        json={"status": "in_progress"},
        headers=op_headers,
    )
    assert re_open.status_code == 409

    # 6. Public history omits changed_by; operator audit history includes changed_by
    pub_hist = client.get("/alerts/alert-avalanche-001/history")
    assert pub_hist.status_code == 200
    pub_items = pub_hist.json()["items"]
    assert len(pub_items) == 4
    assert [i["new_status"] for i in pub_items] == [
        "active",
        "acknowledged",
        "in_progress",
        "resolved",
    ]
    assert all("changed_by" not in item for item in pub_items)

    audit_hist = client.get("/alerts/alert-avalanche-001/history/audit", headers=op_headers)
    assert audit_hist.status_code == 200
    audit_items = audit_hist.json()["items"]
    assert [i["changed_by"] for i in audit_items] == [
        "system",
        "op_gulmarg",
        "op_gulmarg",
        "op_supervisor",
    ]


def test_unauthorized_and_missing_alert_errors() -> None:
    """Verify 401/403 authorization and 404 for unknown alert IDs."""
    # Unauthenticated cannot acknowledge, update action, or read audit history
    assert client.post("/alerts/alert-avalanche-001/acknowledge", json={}).status_code == 401
    assert (
        client.patch(
            "/alerts/alert-avalanche-001/action",
            json={"status": "in_progress"},
        ).status_code
        == 401
    )
    assert client.get("/alerts/alert-avalanche-001/history/audit").status_code == 401

    # Viewer cannot modify alert status or read audit history
    v_headers = _viewer_headers()
    assert (
        client.post(
            "/alerts/alert-avalanche-001/acknowledge",
            json={},
            headers=v_headers,
        ).status_code
        == 403
    )
    assert (
        client.patch(
            "/alerts/alert-avalanche-001/action",
            json={"status": "in_progress"},
            headers=v_headers,
        ).status_code
        == 403
    )
    assert (
        client.get("/alerts/alert-avalanche-001/history/audit", headers=v_headers).status_code
        == 403
    )

    # Unknown alert IDs return 404
    op_headers = _operator_headers()
    assert client.get("/alerts/missing-id/history").status_code == 404
    assert client.get("/alerts/missing-id/history/audit", headers=op_headers).status_code == 404
    assert (
        client.post("/alerts/missing-id/acknowledge", json={}, headers=op_headers).status_code
        == 404
    )
    assert (
        client.patch(
            "/alerts/missing-id/action",
            json={"status": "in_progress"},
            headers=op_headers,
        ).status_code
        == 404
    )
