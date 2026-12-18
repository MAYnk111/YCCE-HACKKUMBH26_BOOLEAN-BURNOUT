"""Shared API schemas for health, readiness, errors, and confidence levels."""

from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class ConfidenceLevel(str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class ComponentStatus(str, Enum):
    READY = "ready"
    BASELINE_ONLY = "baseline_only"
    NOT_LOADED = "not_loaded"
    DEGRADED = "degraded"


class ErrorResponse(BaseModel):
    error_code: str
    message: str
    details: dict[str, Any] = Field(default_factory=dict)
    request_id: str
    timestamp: datetime


class HealthResponse(BaseModel):
    status: str = "ok"
    service: str
    version: str
    env: str
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ComponentReadiness(BaseModel):
    name: str
    status: ComponentStatus
    phase: str
    detail: str


class ReadinessResponse(BaseModel):
    ready_for_core_api: bool
    ready_for_full_inference: bool
    auth_mode: str
    device: str
    components: list[ComponentReadiness]
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
