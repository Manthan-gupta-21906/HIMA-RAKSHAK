"""API tests for public browser/SMS notification subscription routes."""

from collections.abc import Generator
from pathlib import Path

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from alembic import command
from app.api.routes.notifications import _get_db
from app.core.security import create_access_token
from app.db.session import create_db_engine, get_session_factory
from app.main import app
from app.models.location import LocationModel

BACKEND_DIR = Path(__file__).resolve().parents[2]
client = TestClient(app)


@pytest.fixture(autouse=True)
def _isolated_notifications_db(tmp_path: Path) -> Generator[None, None, None]:
    db_url = f"sqlite:///{tmp_path / 'test_notif_api.db'}"
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(cfg, "head")

    engine = create_db_engine(db_url)
    factory = get_session_factory(engine)
    with factory() as db:
        db.add(
            LocationModel(
                location_id="JK-KAT-01",
                name="Katra — Trikuta Foothills",
                admin_unit="Reasi District, J&K",
                latitude=32.9916,
                longitude=74.9318,
                geom={"type": "Point", "coordinates": [74.9318, 32.9916]},
                supported_hazards=["flood", "avalanche"],
                coverage_status="supported",
                coverage_note="Test location",
                is_demo_fixture=True,
                provenance="test",
            )
        )
        db.commit()

    def _override_get_db() -> Generator[Session, None, None]:
        db = factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[_get_db] = _override_get_db
    try:
        yield
    finally:
        app.dependency_overrides.pop(_get_db, None)
        engine.dispose()


def test_browser_and_sms_subscribe_and_unsubscribe() -> None:
    push_res = client.post(
        "/notifications/push/subscribe",
        json={
            "location_id": "JK-KAT-01",
            "hazard_types": ["flood", "avalanche"],
            "consent_given": True,
            "push_subscription": {
                "endpoint": "https://push.example/sub/1",
                "p256dh": "key-p256dh",
                "auth": "key-auth",
            },
        },
    )
    assert push_res.status_code == 201
    push_data = push_res.json()
    assert push_data["channel"] == "browser"
    assert push_data["is_active"] is True
    assert "push_endpoint" not in push_data
    assert "push_p256dh" not in push_data

    sms_res = client.post(
        "/notifications/sms/subscribe",
        json={
            "location_id": "JK-KAT-01",
            "hazard_types": ["flood"],
            "phone_number": "+919876543210",
            "consent_given": True,
        },
    )
    assert sms_res.status_code == 201
    sms_data = sms_res.json()
    assert sms_data["channel"] == "sms"
    assert sms_data["is_active"] is False
    assert sms_data["phone_verified"] is False
    assert "phone_number" not in sms_data

    del_res = client.delete(f"/notifications/{push_data['subscription_id']}")
    assert del_res.status_code == 200
    assert del_res.json()["is_active"] is False


def test_unknown_location_and_unknown_subscription_return_404() -> None:
    missing_loc = client.post(
        "/notifications/sms/subscribe",
        json={
            "location_id": "JK-UNKNOWN-99",
            "hazard_types": ["flood"],
            "phone_number": "+919876543210",
            "consent_given": True,
        },
    )
    assert missing_loc.status_code == 404

    missing_sub = client.delete("/notifications/does-not-exist")
    assert missing_sub.status_code == 404


def test_get_push_public_key(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.api.routes import notifications as notif_routes
    from app.config import Settings

    monkeypatch.setattr(
        notif_routes,
        "get_settings",
        lambda: Settings(app_env="test", jwt_secret_key="t" * 32, _env_file=None),
    )
    unconfigured = client.get("/notifications/push/public-key")
    assert unconfigured.status_code == 503

    monkeypatch.setattr(
        notif_routes,
        "get_settings",
        lambda: Settings(
            app_env="test",
            jwt_secret_key="t" * 32,
            vapid_public_key="pub-vapid-hex-key",
            vapid_private_key="priv-vapid-secret",
            _env_file=None,
        ),
    )
    ok = client.get("/notifications/push/public-key")
    assert ok.status_code == 200
    assert ok.json() == {"public_key": "pub-vapid-hex-key"}


def test_get_notification_locations_is_public() -> None:
    res = client.get("/notifications/locations")
    assert res.status_code == 200
    items = res.json()
    assert len(items) == 1
    assert items[0]["location_id"] == "JK-KAT-01"
    assert items[0]["name"] == "Katra — Trikuta Foothills"
    assert items[0]["admin_unit"] == "Reasi District, J&K"


def test_sms_otp_api_and_operator_only_endpoints() -> None:
    sms_res = client.post(
        "/notifications/sms/subscribe",
        json={
            "location_id": "JK-KAT-01",
            "hazard_types": ["flood"],
            "phone_number": "+919876543210",
            "consent_given": True,
        },
    )
    assert sms_res.status_code == 201
    sub_id = sms_res.json()["subscription_id"]

    send_res = client.post("/notifications/sms/send-otp", json={"subscription_id": sub_id})
    assert send_res.status_code == 200
    assert send_res.json()["expires_in_seconds"] == 300

    # Immediate resend hits cooldown -> 429
    cooldown_res = client.post("/notifications/sms/send-otp", json={"subscription_id": sub_id})
    assert cooldown_res.status_code == 429

    # Wrong OTP -> 400
    bad_verify = client.post(
        "/notifications/sms/verify-otp",
        json={"subscription_id": sub_id, "otp_code": "000000"},
    )
    assert bad_verify.status_code == 400

    # Public status returns aggregated counts only (no PII)
    pub_status = client.get("/notifications/public-status")
    assert pub_status.status_code == 200
    assert "active_browser_subscriptions" in pub_status.json()
    assert "phone_number" not in pub_status.json()

    # Operator-only endpoints reject unauthenticated (401) and viewer (403)
    assert client.get("/notifications/deliveries").status_code == 401
    assert client.get("/notifications/statistics").status_code == 401
    assert client.get("/notifications/subscriptions").status_code == 401

    viewer_headers = {"Authorization": f"Bearer {create_access_token('v1', 'viewer')}"}
    assert client.get("/notifications/deliveries", headers=viewer_headers).status_code == 403
    assert client.get("/notifications/statistics", headers=viewer_headers).status_code == 403
    assert client.get("/notifications/subscriptions", headers=viewer_headers).status_code == 403

    op_headers = {"Authorization": f"Bearer {create_access_token('op1', 'district_operator')}"}
    assert client.get("/notifications/deliveries", headers=op_headers).status_code == 200
    assert client.get("/notifications/statistics", headers=op_headers).status_code == 200
    subs_res = client.get("/notifications/subscriptions", headers=op_headers)
    assert subs_res.status_code == 200
    assert subs_res.json()["items"][0]["masked_phone"] == "+91******3210"
