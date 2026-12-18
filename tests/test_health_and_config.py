"""Tests for health, readiness, error formatting, middleware, and PII-safe logging."""

from cedalion.core.logging import redact_sensitive_text, sanitize_log_payload


def test_health_endpoint(client):
    resp = client.get("/api/v1/ai/health", headers={"X-Request-ID": "req-health-1"})
    assert resp.status_code == 200
    assert resp.headers["X-Request-ID"] == "req-health-1"
    body = resp.json()
    assert body["status"] == "ok"
    assert body["env"] == "test"
    assert body["version"] == "0.1.0"


def test_readiness_endpoint_reports_honest_phase_status(client):
    resp = client.get("/api/v1/ai/readiness")
    assert resp.status_code == 200
    body = resp.json()
    assert body["ready_for_core_api"] is True
    assert body["ready_for_full_inference"] is False
    names = {c["name"]: c for c in body["components"]}
    assert names["clinical_safety"]["status"] == "ready"
    assert names["sign_recognition"]["status"] == "not_loaded"
    assert names["speech_recognition"]["status"] == "not_loaded"
    assert names["signkit_adapter"]["status"] == "not_loaded"


def test_openapi_docs_accessible(client):
    resp = client.get("/api/v1/ai/openapi.json")
    assert resp.status_code == 200
    schema = resp.json()
    assert "/api/v1/ai/health" in schema["paths"]
    assert "/api/v1/ai/translate-to-isl" in schema["paths"]
    assert "/api/v1/ai/validate-translation" in schema["paths"]
    assert "/api/v1/ai/consultation/summary" in schema["paths"]


def test_validation_error_format(client):
    resp = client.post("/api/v1/ai/translate-to-isl", json={"text": ""})
    assert resp.status_code == 422
    body = resp.json()
    assert body["error_code"] == "REQUEST_VALIDATION_ERROR"
    assert "request_id" in body
    assert "timestamp" in body


def test_logging_redacts_tokens_and_clinical_fields():
    msg = redact_sensitive_text("Header Authorization: Bearer abc.def.ghi")
    assert "abc.def.ghi" not in msg
    assert "Bearer [REDACTED]" in msg

    payload = sanitize_log_payload(
        {"authorization": "Bearer xyz", "transcript": "chest pain", "session_id": "s1"},
        redact_clinical=True,
    )
    assert payload["authorization"] == "[REDACTED]"
    assert payload["transcript"] == "[CLINICAL_TEXT_REDACTED]"
    assert payload["session_id"] == "s1"
