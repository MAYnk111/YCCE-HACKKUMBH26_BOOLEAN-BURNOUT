"""Integration tests for real local FAISS + SentenceTransformers RAG, APScheduler firing, and optional live Gemini/LangSmith."""

from __future__ import annotations

import os
import time
from datetime import datetime, timezone
from pathlib import Path

import pytest

from cedalion.agents.config import AgentSettings
from cedalion.agents.graph import AgentOrchestrator
from cedalion.agents.llm import GeminiStructuredExtractor
from cedalion.agents.rag import PatientScopedVectorRAG, SentenceTransformerEmbeddingProvider
from cedalion.agents.scheduler import PersistentReminderScheduler
from cedalion.agents.schemas import MedicalMemoRecord, ProcessConsultationRequest, TranscriptSegment
from cedalion.agents.storage import AgentsSQLiteStore
from cedalion.core.security import AuthContext


def _can_load_minilm() -> bool:
    try:
        provider = SentenceTransformerEmbeddingProvider("sentence-transformers/all-MiniLM-L6-v2")
        vec = provider.embed(["clinical fever medication"])
        return vec.shape[1] == 384
    except Exception:
        return False


def test_real_apscheduler_synthetic_reminder_fires_and_writes_local_notification(tmp_path: Path):
    settings = AgentSettings(agents_data_dir=tmp_path)
    store = AgentsSQLiteStore(tmp_path / "live_sched.db")
    rag = PatientScopedVectorRAG(
        rag_dir=tmp_path / "rag_sched",
        embedder=SentenceTransformerEmbeddingProvider(settings.embedding_model),
    )
    scheduler = PersistentReminderScheduler(store=store, timezone_name="Asia/Kolkata")
    scheduler.start()
    orch = AgentOrchestrator(
        settings=settings,
        store=store,
        rag=rag,
        scheduler=scheduler,
    )
    try:
        rem = orch.trigger_synthetic_test_reminder(
            patient_id="patient-sched-1",
            doctor_id="doc-sched-1",
            consultation_id="consult-sched-1",
            title="Hydration Integration Check",
            delay_seconds=2,
        )
        assert rem.approved_by_doctor is True
        deadline = time.time() + 6.0
        notifications = []
        while time.time() < deadline:
            notifications = store.list_notifications(patient_id="patient-sched-1")
            if notifications:
                break
            time.sleep(0.25)

        assert len(notifications) == 1
        assert notifications[0]["channel"] == "local_notification_adapter"
        assert notifications[0]["status"] == "delivered_local"
        assert "Hydration Integration Check" in notifications[0]["title"]
    finally:
        scheduler.shutdown()


@pytest.mark.skipif(
    os.environ.get("RUN_MINILM_INTEGRATION", "1") != "1",
    reason="MiniLM embedding integration disabled via RUN_MINILM_INTEGRATION",
)
def test_real_sentence_transformers_and_faiss_patient_rag(tmp_path: Path):
    try:
        embedder = SentenceTransformerEmbeddingProvider("sentence-transformers/all-MiniLM-L6-v2")
        probe = embedder.embed(["probe clinical vector"])
        assert probe.shape == (1, 384)
    except Exception as exc:
        pytest.skip(f"all-MiniLM-L6-v2 model unavailable offline/in sandbox: {exc}")

    rag = PatientScopedVectorRAG(
        rag_dir=tmp_path / "rag_minilm",
        embedder=embedder,
        default_top_k=3,
        min_score=0.15,
    )
    now = datetime.now(timezone.utc).isoformat()
    memo = MedicalMemoRecord(
        id="memo-minilm-1",
        run_id="run-minilm-1",
        consultation_id="consult-minilm-1",
        patient_id="patient-minilm-A",
        doctor_id="doc-1",
        patient_symptoms=["Persistent nocturnal dry cough"],
        doctor_observations=["Mild bronchial irritation"],
        medication_instructions=["Take dextromethorphan cough syrup 5 ml at bedtime for 4 days"],
        tests_and_care=["Warm saline gargles twice daily"],
        followup_requirements=["Return in 1 week if fever starts"],
        warnings=["Avoid cold drinks"],
        formatted_text="Dry cough treatment with dextromethorphan 5 ml at bedtime and warm saline gargles.",
        accessible_isl_text="DRY COUGH DEXTROMETHORPHAN 5 ML BEDTIME",
        isl_glosses=["COUGH", "MEDICINE"],
        source_segment_ids=["seg-1"],
        approved_by_doctor=True,
        created_at=now,
        updated_at=now,
    )
    added = rag.index_approved_memo_and_followups(memo=memo, followups=[])
    assert added == 1

    # Persisted reload from disk without re-indexing
    rag_reloaded = PatientScopedVectorRAG(
        rag_dir=tmp_path / "rag_minilm",
        embedder=embedder,
        default_top_k=3,
        min_score=0.15,
    )
    user_a = AuthContext(uid="patient-minilm-A", role="patient", auth_mode="required", authenticated=True)
    hits = rag_reloaded.search(
        patient_id="patient-minilm-A",
        query="cough syrup bedtime dosage",
        top_k=3,
        user=user_a,
    )
    assert len(hits) == 1
    assert "dextromethorphan" in hits[0].snippet.lower()
    assert hits[0].score > 0.25


@pytest.mark.skipif(
    not AgentSettings().has_google_api_key,
    reason="Live Gemini integration test skipped: GOOGLE_API_KEY not configured.",
)
def test_live_gemini_single_call_extraction(tmp_path: Path):
    settings = AgentSettings(agents_db_path=tmp_path / "live_gemini.db", agents_rag_dir=tmp_path / "rag_live")
    store = AgentsSQLiteStore(tmp_path / "live_gemini.db")
    rag = PatientScopedVectorRAG(
        rag_dir=tmp_path / "rag_live",
        embedder=SentenceTransformerEmbeddingProvider(settings.embedding_model),
        default_top_k=settings.rag_top_k,
    )
    scheduler = PersistentReminderScheduler(store=store, timezone_name=settings.app_timezone)
    scheduler.start()
    try:
        orch = AgentOrchestrator(
            settings=settings,
            store=store,
            rag=rag,
            scheduler=scheduler,
            extractor=GeminiStructuredExtractor(settings),
        )
        req = ProcessConsultationRequest(
            consultation_id="live-c1",
            patient_id="live-p1",
            doctor_id="live-d1",
            segments=[
                TranscriptSegment(
                    segment_id="seg-d1",
                    speaker="doctor",
                    text="Take Paracetamol 500 mg after meals at 08:00 for 3 days. Follow up in 4 days.",
                    confirmed=True,
                )
            ],
            use_rag=False,
        )
        run = orch.process_consultation(req)
        assert run.usage.llm_calls == 1
        assert run.usage.is_demo_fallback is False
        assert run.usage.input_tokens > 0
        assert run.usage.output_tokens > 0
        assert len(run.proposed_reminders) >= 1
        assert len(run.proposed_followups) >= 1

        # Second identical call hits persistent extraction cache (zero extra LLM calls)
        cached_run = orch.process_consultation(req)
        assert cached_run.run_id == run.run_id
    finally:
        scheduler.shutdown()


@pytest.mark.skipif(
    not AgentSettings().langsmith_api_key.strip(),
    reason="Live LangSmith test skipped: LANGSMITH_API_KEY not configured.",
)
def test_live_langsmith_synthetic_connectivity():
    from langsmith import Client

    settings = AgentSettings()
    client = Client(api_key=settings.langsmith_api_key.strip())
    # Verify authenticated control-plane read without sending any real patient data
    projects = list(client.list_projects(limit=3))
    assert isinstance(projects, list)
