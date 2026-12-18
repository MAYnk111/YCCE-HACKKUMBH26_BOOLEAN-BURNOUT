"""Tests for Firebase authentication modes and role-based access integration."""

from fastapi.testclient import TestClient

from cedalion.core.config import Settings
from cedalion.core.security import AuthContext, FirebaseAuthVerifier
from cedalion.main import create_app


def test_required_auth_rejects_missing_token():
    settings = Settings(env="test", auth_mode="required", log_level="WARNING")
    app = create_app(settings)
    with TestClient(app) as client:
        resp = client.post("/api/v1/ai/translate-to-isl", json={"text": "Hello"})
        assert resp.status_code == 401
        assert resp.json()["error_code"] == "AUTHENTICATION_ERROR"


def test_optional_auth_allows_anonymous():
    verifier = FirebaseAuthVerifier(Settings(env="test", auth_mode="optional"))
    ctx = verifier.verify_bearer_token(None)
    assert isinstance(ctx, AuthContext)
    assert ctx.uid == "anonymous"
    assert ctx.role == "guest"
    assert ctx.authenticated is False


def test_required_auth_rejects_non_bearer_scheme():
    settings = Settings(env="test", auth_mode="required", log_level="WARNING")
    app = create_app(settings)
    with TestClient(app) as client:
        resp = client.post(
            "/api/v1/ai/translate-to-isl",
            json={"text": "Hello"},
            headers={"Authorization": "Basic dXNlcjpwYXNz"},
        )
        assert resp.status_code == 401
        assert resp.json()["error_code"] == "AUTHENTICATION_ERROR"
