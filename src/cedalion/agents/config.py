"""Configuration and LangSmith tracing setup for Cedalion MED-04 Agents."""

from __future__ import annotations

import hashlib
import os
from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class AgentSettings(BaseSettings):
    """Environment-backed settings for the Cedalion agentic post-consultation system."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    llm_provider: str = Field(default="gemini", validation_alias="LLM_PROVIDER")
    llm_model: str = Field(default="gemini-3.5-flash-lite", validation_alias="LLM_MODEL")
    llm_fallback_model: str = Field(
        default="gemini-3.1-flash-lite",
        validation_alias="LLM_FALLBACK_MODEL",
    )
    google_api_key: str = Field(default="", validation_alias="GOOGLE_API_KEY")
    llm_temperature: float = Field(default=0.0, ge=0.0, le=1.0, validation_alias="LLM_TEMPERATURE")
    llm_max_output_tokens: int = Field(
        default=1024,
        ge=128,
        le=8192,
        validation_alias="LLM_MAX_OUTPUT_TOKENS",
    )
    llm_max_retries: int = Field(default=1, ge=0, le=3, validation_alias="LLM_MAX_RETRIES")
    llm_thinking_budget: int = Field(default=0, ge=0, validation_alias="LLM_THINKING_BUDGET")

    langsmith_tracing: bool = Field(default=False, validation_alias="LANGSMITH_TRACING")
    langsmith_api_key: str = Field(default="", validation_alias="LANGSMITH_API_KEY")
    langsmith_project: str = Field(
        default="cedalion-agents",
        validation_alias="LANGSMITH_PROJECT",
    )

    embedding_model: str = Field(
        default="sentence-transformers/all-MiniLM-L6-v2",
        validation_alias="EMBEDDING_MODEL",
    )
    rag_top_k: int = Field(default=3, ge=1, le=10, validation_alias="RAG_TOP_K")
    rag_min_score: float = Field(default=0.25, ge=0.0, le=1.0, validation_alias="RAG_MIN_SCORE")

    app_timezone: str = Field(default="Asia/Kolkata", validation_alias="APP_TIMEZONE")
    agents_db_path: Path = Field(
        default=Path("./data/agents/cedalion_agents.db"),
        validation_alias="AGENTS_DB_PATH",
    )
    agents_rag_dir: Path = Field(
        default=Path("./data/agents/rag"),
        validation_alias="AGENTS_RAG_DIR",
    )
    agents_cache_enabled: bool = Field(default=True, validation_alias="AGENTS_CACHE_ENABLED")
    agents_trace_raw_patient_data: bool = Field(
        default=False,
        validation_alias="AGENTS_TRACE_RAW_PATIENT_DATA",
    )
    qwen_backup_enabled: bool = Field(default=True, validation_alias="QWEN_BACKUP_ENABLED")
    qwen_model_path: Path = Field(
        default=Path(r"C:\Users\ADMIN\.cache\kuru_models\Qwen2.5-3B-Instruct"),
        validation_alias="QWEN_MODEL_PATH",
    )
    qwen_max_new_tokens: int = Field(default=512, ge=64, le=2048, validation_alias="QWEN_MAX_NEW_TOKENS")

    @property
    def has_google_api_key(self) -> bool:
        return bool(self.google_api_key and self.google_api_key.strip())

    @property
    def has_langsmith_credentials(self) -> bool:
        return bool(self.langsmith_tracing and self.langsmith_api_key and self.langsmith_api_key.strip())

    def langsmith_status(self) -> dict[str, Any]:
        """Return honest runtime status of LangSmith configuration."""
        if not self.langsmith_tracing:
            return {
                "enabled": False,
                "configured": False,
                "project": self.langsmith_project,
                "raw_patient_data_disabled": not self.agents_trace_raw_patient_data,
                "detail": "LANGSMITH_TRACING=false; local structural telemetry active.",
            }
        if not self.has_langsmith_credentials:
            return {
                "enabled": False,
                "configured": False,
                "project": self.langsmith_project,
                "raw_patient_data_disabled": not self.agents_trace_raw_patient_data,
                "detail": "LANGSMITH_TRACING=true but LANGSMITH_API_KEY is missing; remote tracing disabled.",
            }
        return {
            "enabled": True,
            "configured": True,
            "project": self.langsmith_project,
            "raw_patient_data_disabled": not self.agents_trace_raw_patient_data,
            "detail": "LangSmith tracing enabled (synthetic/redacted payloads only).",
        }


def configure_langsmith_environment(settings: AgentSettings) -> dict[str, Any]:
    """Configure LangSmith environment variables safely without exposing raw clinical text."""
    status = settings.langsmith_status()
    if status["enabled"]:
        os.environ["LANGSMITH_TRACING"] = "true"
        os.environ["LANGSMITH_API_KEY"] = settings.langsmith_api_key.strip()
        os.environ["LANGSMITH_PROJECT"] = settings.langsmith_project
        os.environ["LANGCHAIN_TRACING_V2"] = "true"
    else:
        os.environ["LANGSMITH_TRACING"] = "false"
        os.environ["LANGCHAIN_TRACING_V2"] = "false"
    return status


def redact_for_trace(patient_id: str, consultation_id: str, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    """Return PII-safe hashed identifiers and structural metrics for telemetry."""
    payload: dict[str, Any] = {
        "patient_ref": hashlib.sha256(patient_id.encode("utf-8")).hexdigest()[:12],
        "consultation_id": consultation_id,
    }
    if extra:
        payload.update(extra)
    return payload


@lru_cache(maxsize=1)
def get_agent_settings() -> AgentSettings:
    """Return cached AgentSettings instance."""
    return AgentSettings()
