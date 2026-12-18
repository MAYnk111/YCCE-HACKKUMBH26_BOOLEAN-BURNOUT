"""Phase 4L verification tests for the 15 clinical expressions & Doctor->Patient workflow."""

from __future__ import annotations

import base64
import io
import wave
from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient

from cedalion.core.config import Settings
from cedalion.main import create_app
from cedalion.signkit.clinical_expressions import (
    CLINICAL_15_EXPRESSIONS,
    ClinicalExpressionEntry,
    build_clinical_15_registry_report,
    compute_expression_coverage_status,
    match_clinical_expression,
)


def _wav_b64(seconds: float = 0.6, sr: int = 16000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        samples = (np.sin(np.linspace(0, 20, int(sr * seconds))) * 3000).astype(np.int16)
        wf.writeframes(samples.tobytes())
    return buf.getvalue()


class _FakeSTT:
    def __init__(self, text: str, conf: float = 0.92, uncertain: bool = False) -> None:
        self.text = text
        self.confidence = conf
        self.is_uncertain = uncertain
        self.warnings: list[str] = [] if not uncertain else ["Uncertain mock audio"]


def test_exact_15_registry_size_unique_ids_and_honest_production_counts() -> None:
    assert len(CLINICAL_15_EXPRESSIONS) == 15
    ids = [e.expression_id for e in CLINICAL_15_EXPRESSIONS]
    phrases = [e.english_phrase for e in CLINICAL_15_EXPRESSIONS]
    assert len(set(ids)) == 15
    assert len(set(phrases)) == 15

    expected = [
        "Hello.",
        "How are you?",
        "Are you feeling pain?",
        "Where is the pain?",
        "Do you have a fever?",
        "Do you have a headache?",
        "Are you coughing?",
        "Are you feeling dizzy?",
        "Do you have difficulty breathing?",
        "How long have you had this problem?",
        "Are you taking any medicines?",
        "Do you have any allergies?",
        "Please take this medicine.",
        "Drink plenty of water.",
        "Come back for a follow-up.",
    ]
    assert phrases == expected

    report = build_clinical_15_registry_report()
    assert report["total_target_expressions"] == 15
    assert report["fully_animated_expressions"] == 0
    assert report["partially_animated_expressions"] == 0
    assert report["caption_only_expressions"] == 15
    assert report["expert_approved_expressions"] == 0
    assert report["licensing_approved_assets"] == 0
    assert report["signkit_audit"]["alphabets_excluded_from_clinical_coverage"] is True


def test_coverage_status_computation_full_partial_and_caption_only() -> None:
    approved_set = {"PAIN", "FEEL", "YOU"}
    assert compute_expression_coverage_status(("YOU", "PAIN", "FEEL"), approved_set) == "fully_animated"
    assert compute_expression_coverage_status(("YOU", "FEVER", "HAVE"), approved_set) == "partially_animated"
    assert compute_expression_coverage_status(("WATER", "DRINK"), approved_set) == "caption_only"
    assert compute_expression_coverage_status(None, approved_set) == "caption_only"

    sample_entries = [
        ClinicalExpressionEntry(
            expression_id="T_FULL",
            order_index=1,
            english_phrase="Are you feeling pain?",
            category="pain",
            draft_isl_gloss_sequence=("YOU", "PAIN", "FEEL"),
            expert_approved_isl_gloss_sequence=("YOU", "PAIN", "FEEL"),
            isl_expert_validated=True,
        ),
        ClinicalExpressionEntry(
            expression_id="T_PARTIAL",
            order_index=2,
            english_phrase="Do you have a fever?",
            category="symptom",
            draft_isl_gloss_sequence=("YOU", "FEVER", "HAVE"),
            expert_approved_isl_gloss_sequence=("YOU", "FEVER", "HAVE"),
            isl_expert_validated=False,
        ),
        ClinicalExpressionEntry(
            expression_id="T_CAP",
            order_index=3,
            english_phrase="Drink plenty of water.",
            category="instruction",
            draft_isl_gloss_sequence=("WATER", "PLENTY", "DRINK"),
            expert_approved_isl_gloss_sequence=("WATER", "PLENTY", "DRINK"),
            isl_expert_validated=False,
        ),
    ]
    fixture_rep = build_clinical_15_registry_report(
        expressions=sample_entries,
        approved_asset_glosses=approved_set,
    )
    assert fixture_rep["fully_animated_expressions"] == 1
    assert fixture_rep["partially_animated_expressions"] == 1
    assert fixture_rep["caption_only_expressions"] == 1
    assert fixture_rep["expert_approved_expressions"] == 1


def test_clinical_safety_negation_dosage_medication_allergy_emergency_and_uncertainty() -> None:
    # 1. Negated phrase must NOT coerce to #13 ("Please take this medicine.")
    neg = match_clinical_expression("Do not take this medicine.")
    assert neg["matched"] is False
    assert "negation" in neg["safety_flags"]

    # 2. Specific dosage/drug/duration must NOT coerce to #11 or #13
    med = match_clinical_expression("Please take Paracetamol 500 mg twice daily for 3 days.")
    assert med["matched"] is False
    assert "dosage_or_number" in med["safety_flags"]
    assert "medication_name" in med["safety_flags"]
    assert "frequency_or_duration" in med["safety_flags"]

    # 3. Allergy details preserved
    allergy = match_clinical_expression("You are allergic to penicillin.")
    assert allergy["matched"] is False
    assert "allergy_detail" in allergy["safety_flags"]

    # 4. Emergency symptom detection
    emerg = match_clinical_expression("Do you have difficulty breathing?")
    assert emerg["matched"] is True
    assert emerg["expression"]["expression_id"] == "CLINICAL_EXPR_09_BREATHING"
    assert "emergency_symptom" in emerg["safety_flags"]

    # 5. Low-confidence / uncertain STT must never silently snap
    unc = match_clinical_expression("Do you have a fever?", stt_confidence=0.42, is_uncertain_stt=True)
    assert unc["matched"] is False
    assert unc["clarification_required"] is True
    assert "uncertain_speech_recognition" in unc["safety_flags"]

    # 6. Unsupported OOV phrase falls back to caption_only cleanly
    oov = match_clinical_expression("Please schedule an echocardiogram next Tuesday.")
    assert oov["matched"] is False
    assert oov["coverage_status"] == "caption_only"


def test_all_15_expressions_typed_mic_playback_patient_delivery_and_confirmation(tmp_path: Path) -> None:
    app = create_app(Settings(data_dir=tmp_path, auth_mode="disabled"))

    with TestClient(app) as client:
        # Registry endpoint returns exact 15 expressions cleanly
        reg_resp = client.get("/api/v1/ai/signkit/clinical-expressions")
        assert reg_resp.status_code == 200
        reg = reg_resp.json()
        assert reg["total_target_expressions"] == 15
        assert reg["caption_only_expressions"] == 15

        # Unconfirmed doctor_confirmed=False must be rejected (no unconfirmed speech sent)
        bad_doc = client.post(
            "/api/v1/ai/demo/consultation/phase4l-room/doctor-response",
            json={
                "text": "Do you have a fever?",
                "source_mode": "mic_edited",
                "doctor_confirmed": False,
            },
        )
        assert bad_doc.status_code == 422

        # Match & preview all 15 expressions cleanly WITHOUT mutating room history
        preview_room = "phase4l-isolated-room"
        for item in reg["expressions"]:
            m_resp = client.post(
                "/api/v1/ai/signkit/clinical-expressions/match",
                json={"text": item["english_phrase"]},
            )
            assert m_resp.status_code == 200
            m_data = m_resp.json()
            assert m_data["isolated_from_clinical_history"] is True
            assert m_data["match_result"]["matched"] is True
            assert m_data["match_result"]["expression"]["expression_id"] == item["expression_id"]
            assert m_data["playback_plan"]["caption_text"] == item["english_phrase"]
            assert m_data["playback_plan"]["expert_validated_animated_count"] == 0

        room_state = client.get(f"/api/v1/ai/demo/consultation/{preview_room}/state")
        assert room_state.status_code == 200
        assert room_state.json()["history"] == []

        # Live Patient <-> Doctor WebSocket + Faster-Whisper STT -> confirmation -> Patient display
        app.state.container.speech_processor._stt_loaded = True  # noqa: SLF001
        app.state.container.speech_processor.transcribe_waveform = (  # type: ignore[method-assign]
            lambda audio: _FakeSTT("Are you feeling pain?", conf=0.93)
        )

        with client.websocket_connect("/api/v1/ai/ws/consultation/phase4l-live?role=patient") as ws_pat, \
             client.websocket_connect("/api/v1/ai/ws/consultation/phase4l-live?role=doctor") as ws_doc:
            for ws in (ws_pat, ws_doc):
                assert ws.receive_json()["type"] == "room_sync"
                assert ws.receive_json()["type"] == "presence_update"
            # Consume patient presence broadcast sent when doctor joined
            assert ws_pat.receive_json()["type"] == "presence_update"

            # 1. Mic stream -> stop with auto_send=False -> requires doctor confirmation!
            b64_wav = base64.b64encode(_wav_b64()).decode("ascii")
            ws_doc.send_json({"type": "doctor_audio_chunk", "encoding": "wav", "sample_rate_hz": 16000, "audio_b64": b64_wav})
            _ = ws_doc.receive_json()
            ws_doc.send_json({"type": "doctor_audio_stop", "auto_send": False})
            fin = ws_doc.receive_json()
            while fin["type"] != "doctor_audio_finalized":
                fin = ws_doc.receive_json()
            assert fin["auto_sent"] is False
            assert fin["requires_doctor_confirmation"] is True
            assert fin["transcript_event"]["transcript"] == "Are you feeling pain?"

            # 2. Doctor confirms & sends (same downstream pathway as typed input!)
            send_resp = client.post(
                "/api/v1/ai/demo/consultation/phase4l-live/doctor-response",
                json={
                    "text": "Please take Paracetamol 500 mg twice daily for 3 days.",
                    "source_mode": "mic_edited",
                    "stt_confidence": 0.93,
                    "doctor_confirmed": True,
                },
            )
            assert send_resp.status_code == 200
            pat_evt = ws_pat.receive_json()
            while pat_evt["type"] != "consultation_message":
                pat_evt = ws_pat.receive_json()
            dp = pat_evt["message"]["payload"]
            assert dp["doctor_confirmed"] is True
            assert "500" in dp["isl_glosses"] and "MG" in dp["isl_glosses"]
            assert "PARACETAMOL" in dp["isl_glosses"]
            assert "3" in dp["isl_glosses"] and "DAY" in dp["isl_glosses"]
            assert dp["expression_coverage_status"] == "caption_only"


def test_doctor_and_patient_ui_have_phase4l_controls_and_no_auto_send_bypass() -> None:
    root = Path(__file__).resolve().parents[1] / "src" / "cedalion" / "signkit"
    doc_html = (root / "doctor.html").read_text(encoding="utf-8")
    pat_html = (root / "patient.html").read_text(encoding="utf-8")

    # Doctor UI confirmation & controls
    assert 'id="chk-auto-send"' not in doc_html
    assert 'id="chk-doc-confirm"' in doc_html
    assert 'id="btn-clear-transcript"' in doc_html
    assert 'id="expr-select"' in doc_html
    assert 'id="doc-preview-canvas"' in doc_html
    assert 'id="btn-doc-play"' in doc_html
    assert 'id="btn-doc-replay"' in doc_html

    # Patient UI controls & progress display
    assert 'id="pat-current-expr"' in pat_html
    assert 'id="pat-progress-bar"' in pat_html
    assert 'id="btn-play"' in pat_html
    assert 'id="btn-pause"' in pat_html
    assert 'id="btn-replay"' in pat_html
    assert 'id="btn-avatar-reset"' in pat_html
