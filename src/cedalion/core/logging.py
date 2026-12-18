"""Structured, PII-safe logging with request and session correlation."""

from __future__ import annotations

import contextvars
import json
import logging
import re
from datetime import datetime, timezone
from typing import Any

request_id_ctx: contextvars.ContextVar[str] = contextvars.ContextVar("request_id", default="-")
session_id_ctx: contextvars.ContextVar[str] = contextvars.ContextVar("session_id", default="-")

_SENSITIVE_KEY_PATTERN = re.compile(
    r"(token|authorization|secret|api[_-]?key|password|credential)",
    re.IGNORECASE,
)
_BEARER_PATTERN = re.compile(r"Bearer\s+[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE)


def redact_sensitive_text(text: str) -> str:
    """Scrub bearer tokens or common credential fragments from log messages."""
    return _BEARER_PATTERN.sub("Bearer [REDACTED]", text)


def sanitize_log_payload(data: Any, *, redact_clinical: bool = True) -> Any:
    """Recursively mask sensitive keys and optionally clinical text fields."""
    if isinstance(data, dict):
        sanitized: dict[str, Any] = {}
        for k, v in data.items():
            key_str = str(k)
            if _SENSITIVE_KEY_PATTERN.search(key_str):
                sanitized[key_str] = "[REDACTED]"
            elif redact_clinical and key_str.lower() in {
                "transcript",
                "clinical_text",
                "patient_text",
                "notes",
                "symptoms",
            }:
                sanitized[key_str] = "[CLINICAL_TEXT_REDACTED]"
            else:
                sanitized[key_str] = sanitize_log_payload(v, redact_clinical=redact_clinical)
        return sanitized
    if isinstance(data, list):
        return [sanitize_log_payload(item, redact_clinical=redact_clinical) for item in data]
    if isinstance(data, str):
        return redact_sensitive_text(data)
    return data


class ContextFilter(logging.Filter):
    """Attach request_id/session_id and scrub bearer tokens on every log record."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_ctx.get()
        record.session_id = session_id_ctx.get()
        if isinstance(record.msg, str):
            record.msg = redact_sensitive_text(record.msg)
        return True


class JsonFormatter(logging.Formatter):
    """Emit structured JSON log lines suitable for production aggregation."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": getattr(record, "request_id", "-"),
            "session_id": getattr(record, "session_id", "-"),
        }
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(level: str = "INFO", json_logs: bool = False) -> None:
    """Configure root and cedalion package logging."""
    root = logging.getLogger()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))

    # Avoid duplicate handlers on repeated app creation (e.g. in tests)
    for existing in list(root.handlers):
        root.removeHandler(existing)

    handler = logging.StreamHandler()
    handler.addFilter(ContextFilter())
    if json_logs:
        handler.setFormatter(JsonFormatter())
    else:
        handler.setFormatter(
            logging.Formatter(
                "%(asctime)s | %(levelname)-8s | %(name)s | req=%(request_id)s sess=%(session_id)s | %(message)s"
            )
        )
    root.addHandler(handler)
