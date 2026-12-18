"""Pytest fixtures for Cedalion AI Backend tests."""

import pytest
from fastapi.testclient import TestClient

from cedalion.core.config import Settings
from cedalion.main import create_app


@pytest.fixture
def test_settings() -> Settings:
    return Settings(
        env="test",
        auth_mode="disabled",
        log_level="WARNING",
        log_json=False,
    )


@pytest.fixture
def client(test_settings: Settings) -> TestClient:
    app = create_app(test_settings)
    with TestClient(app) as test_client:
        yield test_client
