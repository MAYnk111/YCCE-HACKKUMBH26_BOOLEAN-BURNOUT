"""Regression tests for DEF-01/02/03 fixes and Mentoring 3-Model Comparison integration."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
import torch
from fastapi.testclient import TestClient

from cedalion.core.config import Settings
from cedalion.language.clinical_lexicon import canonicalize_gloss
from cedalion.language.gloss_reconstructor import GlossReconstructor
from cedalion.language.text_to_isl import TextToISLConverter
from cedalion.main import create_app
from cedalion.ml.clinical_recognition import ClinicalRecognitionPipeline
from cedalion.ml.model_comparison import ModelComparisonService
from cedalion.ml.streaming_recognizer import MockStreamingRecognizer, PatientStreamingPipeline
from cedalion.safety.clinical_safety import ClinicalSafetyGuard
from cedalion.schemas.sign_recognition import LandmarkFrame, LandmarkPoint
from cedalion.vision.features import frames_to_raw_sequence


def _make_hand_frame(frame_idx: int, ts_ms: int) -> LandmarkFrame:
    pts = [LandmarkPoint(x=0.3 + i * 0.005, y=0.4, z=0.0) for i in range(21)]
    return LandmarkFrame(
        frame_index=frame_idx,
        timestamp_ms=ts_ms,
        right_hand=pts,
        pose=[LandmarkPoint(x=0.5, y=0.5, z=0.0)] * 33,
    )


def test_def01_negative_imperative_not_misclassified_as_yes_no_question():
    conv = TextToISLConverter()
    neg_imp = conv.convert("Do not take 500mg amoxicillin twice daily")
    assert neg_imp.sentence_type == "statement"
    assert "head_shake" in neg_imp.non_manual_cues
    assert "eyebrow_raise_yes_no_question" not in neg_imp.non_manual_cues
    assert neg_imp.clinical_slots["negated"] is True
    assert "500 MG" in neg_imp.clinical_slots["dosages"]

    # Explicit polar question cases must still be marked yes_no_question
    q1 = conv.convert("Do I need rest?")
    assert q1.sentence_type == "yes_no_question"
    assert "eyebrow_raise_yes_no_question" in q1.non_manual_cues

    q2 = conv.convert("Do not take tablets?")
    assert q2.sentence_type == "yes_no_question"
    assert "eyebrow_raise_yes_no_question" in q2.non_manual_cues


@pytest.mark.asyncio
async def test_def02_valid_hand_frames_and_unconfirmed_candidate_consistency():
    guard = ClinicalSafetyGuard(Settings(env="test", auth_mode="disabled"))
    recon = GlossReconstructor(guard)
    # Single-window uncertainty candidate ("HARD", 0.42) in isolated mode without reaching stability consensus
    mock_backend = MockStreamingRecognizer([("HARD", 0.42)])
    mock_backend.model_mode = "isolated"
    pipe = PatientStreamingPipeline(mock_backend, recon, window_size=4, stride=4, stability_count=2)
    pipe.push_frames([_make_hand_frame(i, i * 40) for i in range(4)])
    fin = pipe.finalize_utterance()
    assert fin.gloss_sequence == []
    assert "Unconfirmed candidate 'HARD'" in (fin.clarification_prompt or "")

    app = create_app(Settings(env="test", auth_mode="disabled", log_level="WARNING"))
    with TestClient(app):
        bridge = app.state.container.realtime_bridge
        # Inject unstable candidate into room pipeline and stream 4 frames with valid hands
        state = bridge._get_room_state("def02-room")  # noqa: SLF001
        iso_mock = MockStreamingRecognizer([("HARD", 0.42)])
        iso_mock.model_mode = "isolated"
        state.patient_pipeline = PatientStreamingPipeline(
            iso_mock,
            recon,
            window_size=4,
            stride=4,
            stability_count=2,
        )
        for i in range(4):
            await bridge.process_patient_landmark_frame("def02-room", _make_hand_frame(i, i * 40))
        _, rec = await bridge.finalize_patient_stream("def02-room")
        payload = rec.payload
        assert payload["valid_hand_frames"] == 4
        assert payload["recognized_sign"] is None
        assert payload["raw_label"] == "HARD"
        assert payload["clinical_mapping_status"] == "unconfirmed_candidate"
        assert "Unconfirmed candidate 'HARD'" in (payload["clarification_prompt"] or "")


def test_def03_and_patient_html_mentoring_ui_safe_dom_controls(client):
    doc_html = client.get("/api/v1/ai/demo/doctor").text
    assert "innerHTML" not in doc_html.split("function appendHistoryItem")[1].split("function updateLatestPatientCard")[0]
    assert "createTextNode" in doc_html

    pat_html = client.get("/api/v1/ai/demo/patient").text
    assert "Compare All Recognition Models" in pat_html
    assert "chk-compare-all" in pat_html
    assert "mentoring-compare-panel" in pat_html
    assert "compare-cards-grid" in pat_html
    assert "compare-summary" in pat_html


def test_model_comparison_handles_missing_and_incompatible_checkpoints(tmp_path):
    guard = ClinicalSafetyGuard(Settings(env="test", auth_mode="disabled"))
    recon = GlossReconstructor(guard)
    fake_oh = ClinicalRecognitionPipeline(
        recon,
        predict_fn=lambda a, k: {"top_indices": [0], "top_probs": [0.91]},
        gloss_list=["98.sick"],
    )

    bad_ckpt = tmp_path / "bad_bigru.pt"
    torch.save({"model_state_dict": {}, "model_config": {"arch": "transformer", "input_dim": 128}}, bad_ckpt)

    svc = ModelComparisonService(
        data_dir=tmp_path,
        device="cpu",
        checkpoint_overrides={
            "cedalion_ctc_transformer": tmp_path / "does_not_exist.pt",
            "tcn_bigru": bad_ckpt,
        },
    )
    raw_seq = frames_to_raw_sequence([_make_hand_frame(i, i * 40) for i in range(20)])
    out = svc.compare_raw_sequence(
        raw_seq,
        clinical_recognizer=fake_oh,
        session_id="test-missing",
        input_source="synthetic_test",
        valid_hand_frames=20,
        ground_truth_glosses=["SICK"],
        ground_truth_protocol="unit_test",
    )
    assert out["mentoring_only"] is True
    assert out["clinical_pipeline_isolated"] is True
    models = {m["model_key"]: m for m in out["models"]}
    assert models["openhands_slgcn"]["available"] is True
    assert models["openhands_slgcn"]["predicted_gloss"] == "SICK"
    assert models["cedalion_ctc_transformer"]["available"] is False
    assert "Unavailable — checkpoint missing/incompatible" in models["cedalion_ctc_transformer"]["loading_status"]
    assert models["tcn_bigru"]["available"] is False
    assert "Unavailable — checkpoint missing/incompatible" in models["tcn_bigru"]["loading_status"]


def test_real_checkpoints_and_held_out_clip_comparison_when_assets_available():
    data_dir = Path(os.environ.get("CEDALION_DATA_DIR", r"C:\Users\ADMIN\cedalion_data"))
    tr_ckpt = data_dir / "experiments" / "phase4g_internal_ctc" / "best.pt"
    bg_ckpt = data_dir / "experiments" / "phase4g_internal_ctc_v2" / "best.pt"
    mp_task = data_dir / "models" / "mediapipe" / "holistic_landmarker.task"
    if not (tr_ckpt.is_file() and bg_ckpt.is_file() and mp_task.is_file()):
        pytest.skip("Real Phase 4G checkpoints / MediaPipe model not accessible in sandbox")

    settings = Settings(
        env="test",
        auth_mode="disabled",
        data_dir=data_dir,
        recognizer_backend="openhands_slgcn",
        mediapipe_model_path=mp_task,
        whisper_download_dir=Path(r"C:\nonexistent_whisper_dir"),
        log_level="WARNING",
    )
    app = create_app(settings)
    with TestClient(app) as client:
        st_resp = client.get("/api/v1/ai/demo/mentoring/models-status")
        assert st_resp.status_code == 200
        st = st_resp.json()
        assert st["mentoring_only"] is True
        assert "internal_split_unverified_signers" in st["protocol_warning"]
        model_map = {m["model_key"]: m for m in st["models"]}
        assert model_map["openhands_slgcn"]["available"] is True
        assert model_map["cedalion_ctc_transformer"]["available"] is True
        assert model_map["tcn_bigru"]["available"] is True

        # Active production pipeline remains OpenHands-only & CTC remains disabled
        room_state = client.get("/api/v1/ai/demo/consultation/mentor-cmp-01/state").json()
        assert room_state["service_status"]["openhands_slgcn_ready"] is True
        assert room_state["service_status"]["cedalion_ctc_trained"] is False

        clips = st["held_out_test_clips"]
        isl_clip = next((c for c in clips if c["dataset"] == "isl_csltr"), None)
        assert isl_clip is not None

        cmp_resp = client.post(
            "/api/v1/ai/demo/mentoring/compare-models/test-clip",
            json={"session_id": "mentor-cmp-01", "clip_id": isl_clip["clip_id"]},
        )
        assert cmp_resp.status_code == 200
        comp = cmp_resp.json()
        assert comp["session_id"] == "mentor-cmp-01"
        assert comp["clinical_pipeline_isolated"] is True
        assert comp["frames_processed"] > 0
        assert len(comp["models"]) == 3
        for m in comp["models"]:
            assert m["available"] is True
            assert m["inference_latency_ms"] >= 0.0
            assert m["ground_truth_eval"] is not None
        for ctc_key in ("cedalion_ctc_transformer", "tcn_bigru"):
            ctc_m = next(m for m in comp["models"] if m["model_key"] == ctc_key)
            assert 0.0 <= ctc_m["blank_ratio"] <= 1.0

        # Assert experimental CTC outputs NEVER leaked into clinical consultation room history
        room_after = client.get("/api/v1/ai/demo/consultation/mentor-cmp-01/state").json()
        assert room_after["history"] == []


def test_mentoring_ai_explanations_diagrams_and_vocab_plan_endpoints(client):
    pat_html = client.get("/api/v1/ai/demo/patient").text
    for required_id in (
        "understand-ai-section",
        "diagram-patient-to-doctor",
        "diagram-doctor-to-patient",
        "explain-openhands",
        "explain-transformer",
        "explain-bigru",
        "explain-metric-distinction",
        "pat-speed-range",
        "pat-pause-range",
        "anim-coverage-banner",
        "btn-spell-az",
        "btn-avatar-reset",
        "btn-load-vocab-audit",
    ):
        assert required_id in pat_html

    doc_html = client.get("/api/v1/ai/demo/doctor").text
    assert "preview-coverage" in doc_html
    assert "fillDemoBSentence" in doc_html

    vp_resp = client.get("/api/v1/ai/demo/mentoring/vocabulary-plan")
    assert vp_resp.status_code == 200
    vp = vp_resp.json()
    ex = vp["expansion_plan"]
    assert len(ex["categories"]) == 10
    assert ex["current_signkit_words"] == ["HOME", "PERSON", "TIME", "YOU"]
    assert ex["current_signkit_alphabet_count"] == 26
    assert ex["isl_expert_approved_count"] == 0
    for cat_items in ex["items_by_category"].values():
        assert len(cat_items) >= 4
        for item in cat_items:
            for k in (
                "gloss",
                "meaning",
                "category",
                "regional_variation",
                "animation_availability",
                "source",
                "license",
                "supported_rigs",
                "duration_ms",
                "playback_speed",
                "validation_status",
                "isl_expert_approval",
            ):
                assert k in item
            assert item["isl_expert_approval"] is False

    # Allowlisted clip-video path guard
    bad_clip = client.get("/api/v1/ai/demo/mentoring/clip-video", params={"clip_id": "../../etc/passwd"})
    assert bad_clip.status_code == 404


def test_all_26_alphabet_animations_fingerspell_and_coverage_fields(client):
    # Verify A-Z opt-in fingerspelling works across the entire alphabet without touching clinical words
    f_resp = client.post(
        "/api/v1/ai/signkit/fingerspell",
        json={"text": "ABCDEFGHIJKLMNOPQRSTUVWXYZ", "avatar_id": "ybot", "speed": 0.20, "pause_ms": 200},
    )
    assert f_resp.status_code == 200
    plan = f_resp.json()
    assert plan["coverage_ratio"] == 1.0
    assert plan["mapped_asset_count"] == 26
    assert plan["expert_validated_animated_count"] == 0
    assert len(plan["steps"]) == 26
    for idx, ch in enumerate("ABCDEFGHIJKLMNOPQRSTUVWXYZ"):
        step = plan["steps"][idx]
        assert step["gloss"] == ch
        assert step["available"] is True
        assert step["animation_id"] == f"signkit:alphabet:{ch}"
        assert len(step["keyframes"]) >= 2

    # Demo B realistic clinical example preserves caption fallback & animation coverage separation
    demo_b_dosage = client.post(
        "/api/v1/ai/signkit/playback-plan",
        json={"text": "Do not take 500 mg tablet for 3 days"},
    ).json()
    assert demo_b_dosage["mapped_asset_count"] == 0
    assert demo_b_dosage["coverage_ratio"] == 0.0
    assert demo_b_dosage["expert_validated_animated_count"] == 0
    assert "NOT" in demo_b_dosage["missing_glosses"]

    demo_b_mixed = client.post(
        "/api/v1/ai/signkit/playback-plan",
        json={"text": "You have time at home"},
    ).json()
    assert demo_b_mixed["mapped_asset_count"] == 3
    assert demo_b_mixed["coverage_ratio"] == 0.75
    assert demo_b_mixed["expert_validated_animated_count"] == 0
    assert demo_b_mixed["missing_glosses"] == ["AT"]
