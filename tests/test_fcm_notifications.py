"""Tests for FCM token registration, status redaction, and missing-credentials 503."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from cedalion.api.v1 import notifications as fcm_mod
from cedalion.core.config import Settings, get_settings
from cedalion.core.security import AuthContext, get_current_user


def _build_app(tmp_path: Path) -> TestClient:
    app = FastAPI()
    test_settings = Settings(
        data_dir=tmp_path,
        auth_mode="disabled",
        firebase_project_id="helios-d184c",
        firebase_credentials_path=None,
    )
    app.dependency_overrides[get_settings] = lambda: test_settings
    app.dependency_overrides[get_current_user] = lambda: AuthContext(
        uid="pat-test-1",
        role="patient",
        auth_mode="disabled",
        authenticated=True,
    )
    app.include_router(fcm_mod.router, prefix="/api/v1/ai")
    return TestClient(app)


def test_fcm_status_and_register_never_leak_token(tmp_path: Path) -> None:
    client = _build_app(tmp_path)
    st = client.get("/api/v1/ai/notifications/fcm/status")
    assert st.status_code == 200
    body = st.json()
    assert body["project_id"] == "helios-d184c"
    assert body["credentials_configured"] is False
    assert body["registered_users_count"] == 0

    fake_token = "fcm_test_token_value_1234567890"
    reg = client.post(
        "/api/v1/ai/notifications/fcm/register",
        json={"user_id": "pat-test-1", "fcm_token": fake_token, "platform": "android"},
    )
    assert reg.status_code == 200
    assert reg.json()["registered"] is True
    assert fake_token not in reg.text

    st2 = client.get("/api/v1/ai/notifications/fcm/status")
    assert st2.json()["registered_users_count"] == 1
    assert fake_token not in st2.text


def test_send_incoming_call_without_service_account_returns_503(tmp_path: Path) -> None:
    client = _build_app(tmp_path)
    resp = client.post(
        "/api/v1/ai/notifications/fcm/send-incoming-call",
        json={
            "target_user_id": "pat-test-1",
            "call_id": "ai-call-001",
            "call_type": "ai_incoming_call",
        },
    )
    assert resp.status_code == 503
    assert "CEDALION_FIREBASE_CREDENTIALS_PATH" in resp.json()["detail"]
