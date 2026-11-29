"""Tests for alert deduplication, lifecycle updates, verification resolution, and multi-hazard."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app.db.base import Base
from app.db.session import create_db_engine, get_session_factory
from app.models.alert import AlertActionModel  # noqa: F401
from app.models.location import LocationModel
from app.models.observation import ObservationModel  # noqa: F401
from app.models.risk_assessment import RiskAssessmentModel  # noqa: F401
from app.models.source import SourceModel  # noqa: F401
from app.repositories.alert_repository import AlertRepository
from app.repositories.risk_repository import RiskAssessmentRepository
from app.schemas.alert import AlertStatus
from app.schemas.common import (
    FreshnessStatus,
    HazardType,
    PredictionStatus,
    ProvenanceMeta,
    RiskClass,
)
from app.schemas.exposure import ExposureCoverageStatus, PriorityAssessment
from app.schemas.risk import RiskAssessmentContract
from app.seed.init_demo_data import seed_sources
from app.services.alert_service import AlertService
from app.services.risk_workflow import RiskWorkflowService


@pytest.fixture()
def db_session(tmp_path: Path):
    """Provide an isolated SQLite session with a multi-hazard pilot location."""
    db_url = f"sqlite:///{tmp_path / 'test_alerts.db'}"
    engine = create_db_engine(db_url)
    Base.metadata.create_all(bind=engine)
    factory = get_session_factory(engine)
    session = factory()
    session.add(
        LocationModel(
            location_id="JK-BAN-01",
            name="Banihal — Ramban Corridor",
            admin_unit="Ramban District, J&K",
            latitude=33.438,
            longitude=75.195,
            geom={"type": "Point", "coordinates": [75.195, 33.438]},
            supported_hazards=["flood", "avalanche"],
            coverage_status="supported",
            coverage_note="Multi-hazard test location",
            is_demo_fixture=True,
            provenance="test",
        )
    )
    seed_sources(session)
    session.commit()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def _make_assessment(
    db_session,
    *,
    risk_id: str,
    hazard_type: HazardType,
    risk_class: RiskClass,
    score: float,
    prediction_status: PredictionStatus = PredictionStatus.READY,
    location_id: str = "JK-BAN-01",
) -> RiskAssessmentContract:
    now = datetime.now(UTC)
    contract = RiskAssessmentContract(
        risk_id=risk_id,
        location_id=location_id,
        hazard_type=hazard_type,
        risk_class=risk_class,
        score=score,
        confidence=0.85,
        lead_time_hours=24,
        freshness=(
            FreshnessStatus.STALE
            if prediction_status == PredictionStatus.STALE
            else FreshnessStatus.FRESH
        ),
        prediction_status=prediction_status,
        readiness_reason=None,
        assessed_at=now,
        model_version="test-v1",
        provenance=ProvenanceMeta(
            source_id="src-cwc-01",
            source_name="Test Telemetry",
            licence="GODL",
            is_demo_fixture=True,
            ingested_at=now,
        ),
    )
    RiskAssessmentRepository(db_session).save(contract)
    return contract


def _make_priority(
    *,
    hazard_type: HazardType,
    risk_class: RiskClass,
    priority_level: str,
    priority_score: float,
    prediction_status: PredictionStatus = PredictionStatus.READY,
    location_id: str = "JK-BAN-01",
) -> PriorityAssessment:
    return PriorityAssessment(
        location_id=location_id,
        evaluated_at=datetime.now(UTC),
        hazard_score=priority_score,
        hazard_risk_class=risk_class,
        exposure_score=0.7,
        impact_score=0.7,
        priority_score=priority_score,
        coverage_status=ExposureCoverageStatus.COMPLETE,
        priority_level=priority_level,
        confidence=0.85,
        freshness=(
            FreshnessStatus.STALE
            if prediction_status == PredictionStatus.STALE
            else FreshnessStatus.FRESH
        ),
        prediction_status=prediction_status,
        weights_used={"hazard_weight": 0.5, "impact_weight": 0.5},
        breakdown={"hazard_effective": priority_score, "impact_total": 0.7},
        explanation=[f"{hazard_type.value}: {priority_level}"],
    )


def test_duplicate_prevention_escalation_resolution_and_new_event(db_session) -> None:
    """Verify full alert lifecycle: create, deduplicate, escalate, resolve, and re-open."""
    service = AlertService(AlertRepository(db_session))

    # 1. First high flood risk creates one alert
    a1 = _make_assessment(
        db_session,
        risk_id="risk-flood-1",
        hazard_type=HazardType.FLOOD,
        risk_class=RiskClass.HIGH,
        score=0.78,
    )
    p1 = _make_priority(
        hazard_type=HazardType.FLOOD,
        risk_class=RiskClass.HIGH,
        priority_level="HIGH",
        priority_score=0.74,
    )
    alert_1 = service.generate_for_assessment(a1, p1)
    assert alert_1 is not None
    assert alert_1.status == AlertStatus.ACTIVE
    assert alert_1.priority_level == "HIGH"
    assert len(service.list_alerts(location_id="JK-BAN-01")) == 1

    # 2. Repeated high flood evaluation updates existing alert (no duplicate)
    a2 = _make_assessment(
        db_session,
        risk_id="risk-flood-2",
        hazard_type=HazardType.FLOOD,
        risk_class=RiskClass.HIGH,
        score=0.80,
    )
    alert_2 = service.generate_for_assessment(a2, p1)
    assert alert_2 is not None
    assert alert_2.alert_id == alert_1.alert_id
    assert alert_2.risk_id == "risk-flood-2"
    assert len(service.list_alerts(location_id="JK-BAN-01")) == 1

    # Operator acknowledges alert; subsequent escalation must preserve acknowledgement
    service.acknowledge_alert(alert_1.alert_id, "operator1", note="Monitoring Jhelum")

    # 3. Flood risk increases to CRITICAL -> existing alert updated in-place
    a3 = _make_assessment(
        db_session,
        risk_id="risk-flood-3",
        hazard_type=HazardType.FLOOD,
        risk_class=RiskClass.HIGH,
        score=0.95,
    )
    p3 = _make_priority(
        hazard_type=HazardType.FLOOD,
        risk_class=RiskClass.HIGH,
        priority_level="CRITICAL",
        priority_score=0.92,
    )
    alert_3 = service.generate_for_assessment(a3, p3)
    assert alert_3 is not None
    assert alert_3.alert_id == alert_1.alert_id
    assert alert_3.priority_level == "CRITICAL"
    assert "CRITICAL" in alert_3.title
    assert alert_3.status == AlertStatus.ACKNOWLEDGED
    assert alert_3.acknowledged_by == "operator1"
    assert alert_3.safe_verification_count == 0
    assert len(service.list_alerts(location_id="JK-BAN-01")) == 1

    # 4. Stale safe reading must NOT resolve the alert
    a_stale = _make_assessment(
        db_session,
        risk_id="risk-flood-stale",
        hazard_type=HazardType.FLOOD,
        risk_class=RiskClass.LOW,
        score=0.10,
        prediction_status=PredictionStatus.STALE,
    )
    p_stale = _make_priority(
        hazard_type=HazardType.FLOOD,
        risk_class=RiskClass.LOW,
        priority_level="LOW",
        priority_score=0.20,
        prediction_status=PredictionStatus.STALE,
    )
    stale_res = service.generate_for_assessment(a_stale, p_stale)
    assert stale_res is not None
    assert stale_res.status == AlertStatus.ACKNOWLEDGED
    assert stale_res.safe_verification_count == 0

    # 5. Risk becomes safe -> requires 2 verified READY safe evaluations to resolve
    a_safe_1 = _make_assessment(
        db_session,
        risk_id="risk-flood-safe-1",
        hazard_type=HazardType.FLOOD,
        risk_class=RiskClass.LOW,
        score=0.12,
    )
    p_safe = _make_priority(
        hazard_type=HazardType.FLOOD,
        risk_class=RiskClass.LOW,
        priority_level="LOW",
        priority_score=0.22,
    )
    first_safe = service.generate_for_assessment(a_safe_1, p_safe)
    assert first_safe is not None
    assert first_safe.status == AlertStatus.ACKNOWLEDGED
    assert first_safe.safe_verification_count == 1

    a_safe_2 = _make_assessment(
        db_session,
        risk_id="risk-flood-safe-2",
        hazard_type=HazardType.FLOOD,
        risk_class=RiskClass.LOW,
        score=0.08,
    )
    resolved = service.generate_for_assessment(a_safe_2, p_safe)
    assert resolved is not None
    assert resolved.alert_id == alert_1.alert_id
    assert resolved.status == AlertStatus.RESOLVED
    assert resolved.safe_verification_count == 2

    # 6. A new disaster event occurs later -> creates a brand-new alert
    a_new = _make_assessment(
        db_session,
        risk_id="risk-flood-new-event",
        hazard_type=HazardType.FLOOD,
        risk_class=RiskClass.HIGH,
        score=0.84,
    )
    p_new = _make_priority(
        hazard_type=HazardType.FLOOD,
        risk_class=RiskClass.HIGH,
        priority_level="HIGH",
        priority_score=0.80,
    )
    new_alert = service.generate_for_assessment(a_new, p_new)
    assert new_alert is not None
    assert new_alert.alert_id != alert_1.alert_id
    assert new_alert.status == AlertStatus.ACTIVE
    all_alerts = service.list_alerts(location_id="JK-BAN-01")
    assert len(all_alerts) == 2


def test_workflow_generates_independent_flood_and_avalanche_alerts(
    db_session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """When both flood and avalanche are elevated, RiskWorkflowService creates two alerts."""
    now = datetime.now(UTC)
    db_session.add_all(
        [
            ObservationModel(
                observation_id="obs-ban-rain-1",
                location_id="JK-BAN-01",
                source_id="src-cwc-01",
                observed_at=now - timedelta(minutes=10),
                metric="rain_mm",
                value=70.0,
                unit="mm",
                idempotency_key="ban-rain-1",
                is_demo_fixture=False,
                ingested_at=now,
            ),
            ObservationModel(
                observation_id="obs-ban-river-1",
                location_id="JK-BAN-01",
                source_id="src-cwc-01",
                observed_at=now - timedelta(minutes=5),
                metric="river_level_m",
                value=5.8,
                unit="m",
                idempotency_key="ban-river-1",
                is_demo_fixture=False,
                ingested_at=now,
            ),
        ]
    )
    db_session.commit()

    workflow = RiskWorkflowService(db_session)

    # Return HIGH avalanche assessment alongside flood so both pathways are evaluated
    def _mock_assess_avalanche(features, *, source_meta=None):  # type: ignore[no-untyped-def]
        return _make_assessment(
            db_session,
            risk_id=f"risk-aval-{datetime.now(UTC).timestamp()}",
            hazard_type=HazardType.AVALANCHE,
            risk_class=RiskClass.HIGH,
            score=0.88,
            location_id=features.location_id,
        )

    monkeypatch.setattr(workflow._orchestrator, "assess_avalanche", _mock_assess_avalanche)

    res1 = workflow.evaluate_location(
        "JK-BAN-01",
        trigger_alert=True,
        cutoff_at=now - timedelta(seconds=10),
    )
    assert len(res1.alerts) == 2
    hazards = {a.hazard_type for a in res1.alerts}
    assert hazards == {HazardType.FLOOD, HazardType.AVALANCHE}

    # Repeated evaluation updates both existing alerts without creating duplicates
    res2 = workflow.evaluate_location(
        "JK-BAN-01",
        trigger_alert=True,
        cutoff_at=now,
    )
    assert len(res2.alerts) == 2
    all_ban_alerts = AlertRepository(db_session).list_alerts(location_id="JK-BAN-01")
    assert len(all_ban_alerts) == 2
