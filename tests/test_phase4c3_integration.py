"""Tests for Phase 4C.3 OpenHands clinical integration, safety rules, APIs, WebSocket, and baseline preservation."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from cedalion.core.config import Settings
from cedalion.language.clinical_lexicon import CLINICAL_LEXICON
from cedalion.language.gloss_reconstructor import GlossReconstructor
from cedalion.language.text_to_isl import TextToISLConverter
from cedalion.main import create_app
from cedalion.ml.clinical_recognition import (
    ClinicalRecognitionPipeline,
    classify_clinical_gloss_mapping,
)
from cedalion.ml.openhands_adapter import select_and_normalize_openhands_27
from cedalion.safety.clinical_safety import ClinicalSafetyGuard
from cedalion.schemas.sign_recognition import LandmarkFrame, LandmarkPoint
from cedalion.vision.constants import FACE_NONMANUAL_COUNT, HAND_LANDMARKS, POSE_TOTAL_LANDMARKS
from cedalion.vision.features import RawLandmarkSequence


def _make_valid_frames(n_frames: int = 18, *, include_hands: bool = True) -> list[LandmarkFrame]:
    frames: list[LandmarkFrame] = []
    for i in range(n_frames):
        pose = [LandmarkPoint(x=0.5, y=0.5, z=0.0, visibility=0.95) for _ in range(POSE_TOTAL_LANDMARKS)]
        pose[11] = LandmarkPoint(x=0.35, y=0.40, z=0.0, visibility=0.99)
        pose[12] = LandmarkPoint(x=0.65, y=0.40, z=0.0, visibility=0.99)
        lh = [LandmarkPoint(x=0.30 + 0.003 * j, y=0.50 + 0.004 * j, z=0.0) for j in range(HAND_LANDMARKS)] if include_hands else []
        rh = [LandmarkPoint(x=0.70 + 0.003 * j, y=0.50 + 0.004 * j, z=0.0) for j in range(HAND_LANDMARKS)] if include_hands else []
        face = [LandmarkPoint(x=0.50, y=0.30, z=0.0) for _ in range(FACE_NONMANUAL_COUNT)]
        frames.append(
            LandmarkFrame(
                frame_index=i,
                timestamp_ms=i * 40,
                left_hand=lh,
                right_hand=rh,
                pose=pose,
                face=face,
                image_width=1920,
                image_height=1080,
            )
        )
    return frames


def test_1_openhands_native_variable_length_never_120_forced() -> None:
    pose_75 = np.random.default_rng(7).uniform(0.2, 0.8, size=(2, 47, 75)).astype(np.float32)
    pose_75[:, :, 11] = [[0.35], [0.4]]
    pose_75[:, :, 12] = [[0.65], [0.4]]
    native = select_and_normalize_openhands_27(pose_75, num_frames=None)
    assert native.shape == (2, 47, 27)
    assert np.isfinite(native).all()


def test_2_and_3_recognition_output_format_and_valid_invalid_landmarks() -> None:
    captured_shapes: list[tuple[int, ...]] = []

    def fake_predict(pose_27: np.ndarray, top_k: int) -> dict[str, object]:
        captured_shapes.append(pose_27.shape)
        return {"top_indices": [0, 1, 2][:top_k], "top_probs": [0.92, 0.05, 0.03][:top_k]}

    safety = ClinicalSafetyGuard(Settings())
    pipe = ClinicalRecognitionPipeline(
        GlossReconstructor(safety_guard=safety),
        predict_fn=fake_predict,
        gloss_list=["87.Doctor", "30.Hospital", "3.Medicine"],
    )

    # Valid variable length frames (18 != 120)
    out_ok = pipe.recognize_frames(_make_valid_frames(18, include_hands=True), top_k=3)
    assert captured_shapes == [(2, 18, 27)]
    assert out_ok.recognized_sign == "DOCTOR"
    assert out_ok.confidence == pytest.approx(0.92, abs=1e-4)
    assert out_ok.clinical_mapping_status == "verified_equivalent"
    assert out_ok.needs_confirmation is False
    assert len(out_ok.top_predictions) == 3

    # Missing hands still executes safely with warning
    out_no_hands = pipe.recognize_frames(_make_valid_frames(12, include_hands=False), top_k=3)
    assert any("No hands detected" in w for w in out_no_hands.warnings)

    # Empty & NaN sequences rejected safely
    assert pipe.recognize_frames([]).recognized_sign is None
    nan_seq = RawLandmarkSequence(
        pose=np.full((5, 33, 4), np.nan, dtype=np.float32),
        left_hand=np.zeros((5, 21, 3), dtype=np.float32),
        right_hand=np.zeros((5, 21, 3), dtype=np.float32),
        face_nonmanual=np.zeros((5, 40, 3), dtype=np.float32),
        valid_mask=np.ones((5, 4), dtype=bool),
        timestamps_ms=np.arange(5, dtype=np.int32) * 40,
    )
    out_nan = pipe.recognize_raw_sequence(nan_seq)
    assert out_nan.recognized_sign is None
    assert out_nan.needs_confirmation is True


def test_4_and_5_clinical_gloss_mapping_and_unsupported_clarification() -> None:
    assert classify_clinical_gloss_mapping("87.Doctor", is_from_include=True)[1] == "verified_equivalent"
    assert classify_clinical_gloss_mapping("3.Medicine", is_from_include=True)[1] == "verified_equivalent"
    for raw_mismatch in ("88.cold", "26.hard", "23.high", "24.low", "86.fast", "85.slow"):
        _, status, _ = classify_clinical_gloss_mapping(raw_mismatch, is_from_include=True)
        assert status == "semantic_mismatch"
    for raw_verify in ("88.Patient", "94.good", "95.bad"):
        _, status, _ = classify_clinical_gloss_mapping(raw_verify, is_from_include=True)
        assert status == "needs_clip_verification"

    pipe = ClinicalRecognitionPipeline(
        GlossReconstructor(ClinicalSafetyGuard(Settings())),
        predict_fn=lambda a, k: {"top_indices": [0, 1], "top_probs": [0.95, 0.05]},
        gloss_list=["88.cold", "56. Laptop"],
    )
    cold_out = pipe.recognize_frames(_make_valid_frames(15))
    assert cold_out.recognized_sign == "COLD"
    assert cold_out.clinical_mapping_status == "semantic_mismatch"
    assert cold_out.needs_confirmation is True
    assert cold_out.clarification_prompt is not None and "Ambiguous clinical mapping" in cold_out.clarification_prompt

    # Unsupported / non-clinical INCLUDE class flags clarification
    laptop_out = pipe.build_output_from_topk(top_indices=[1], top_probs=[0.99], frames_processed=50, valid_hand_frames=45)
    assert laptop_out.recognized_sign == "LAPTOP"
    assert laptop_out.clinical_mapping_status == "general_include_non_clinical"
    assert laptop_out.needs_confirmation is True


def test_6_and_7_negation_duration_and_dosage_preservation() -> None:
    recon = GlossReconstructor(ClinicalSafetyGuard(Settings()))
    neg = recon.reconstruct_clinical(["I", "COUGH", "HAVE", "NO"], non_manual_cues=["head_shake"], utterance_confidence=0.92)
    assert "not" in neg.clinical_english.lower()
    assert neg.sov_frame["negated"] is True

    dur = recon.reconstruct_clinical(["I", "FEVER", "THREE", "DAY"], utterance_confidence=0.91)
    assert "three day" in dur.clinical_english.lower()

    conv = TextToISLConverter().convert("Do not take 500 mg tablet for 3 days")
    assert "500" in conv.glosses and "MG" in conv.glosses and "3" in conv.glosses and "NOT" in conv.glosses


def test_8_and_9_api_errors_player_ui_and_full_patient_to_doctor_flow() -> None:
    app = create_app(Settings(env="test", auth_mode="disabled", log_level="WARNING"))
    with TestClient(app) as client:
        # Inject deterministic recognition stub on container.clinical_recognizer cleanly
        app.state.container.clinical_recognizer = ClinicalRecognitionPipeline(
            app.state.container.gloss_reconstructor,
            predict_fn=lambda a, k: {"top_indices": [0, 1], "top_probs": [0.91, 0.06]},
            gloss_list=["98.sick", "87.Doctor"],
        )
        app.state.container.sign_recognizer.set_openhands_pipeline(app.state.container.clinical_recognizer)

        # REST landmarks end-to-end
        frames_json = [fr.model_dump(mode="json") for fr in _make_valid_frames(16)]
        resp = client.post("/api/v1/ai/recognize/landmarks", json={"frames": frames_json, "top_k": 2})
        assert resp.status_code == 200
        body = resp.json()
        assert body["recognized_sign"] == "SICK"
        assert body["clinical_mapping_status"] == "verified_equivalent"
        assert "sick" in body["clinical_english"].lower()
        assert len(body["top_predictions"]) == 2
        assert body["model_ready"] is True

        # WS sign-recognition end-to-end via OpenHands pipeline
        with client.websocket_connect("/api/v1/ai/ws/sign-recognition?session_id=ws-oh-1") as ws:
            ack = ws.receive_json()
            assert ack["model_ready"] is True
            ws.send_json({"type": "landmark_frame", "sequence_id": 1, "frame": frames_json[0]})
            assert ws.receive_json()["type"] == "frame_ack"
            ws.send_json({"type": "end_of_utterance", "sequence_id": 2})
            evt = ws.receive_json()
            assert evt["type"] == "final_translation"
            assert "sick" in evt["clinical_english"].lower()
            assert "top_predictions" in evt["sov_frame"]

        # Error handling: corrupt video -> structured 422/503 without crashing app
        bad_vid = client.post(
            "/api/v1/ai/recognize/video",
            files={"video": ("bad.mov", b"corrupt-bytes", "video/quicktime")},
        )
        assert bad_vid.status_code in {422, 503}

        # Error handling: empty video -> 422
        empty_vid = client.post(
            "/api/v1/ai/recognize/video",
            files={"video": ("empty.mp4", b"", "video/mp4")},
        )
        assert empty_vid.status_code == 422

        # Player UI exposes patient sign recognition elements safely
        html = client.get("/api/v1/ai/signkit/player").text
        assert "/api/v1/ai/recognize/video" in html
        assert "recog-clarify" in html


def test_10_phase4c3_eval_preserves_15_video_baseline() -> None:
    eval_path = Path("data/audits/phase4c3_eval.json")
    assert eval_path.is_file()
    data = json.loads(eval_path.read_text(encoding="utf-8"))
    base = data["baseline_metrics_preserved"]
    assert base["num_videos"] == 15
    assert base["num_classes"] == 5
    assert base["top1_accuracy"] == pytest.approx(0.8667, abs=1e-4)
    assert base["top3_accuracy"] == pytest.approx(1.0, abs=1e-4)
    assert sum(data["clinical_safety_checks"]["89_lexicon_audit_counts"].values()) == len(CLINICAL_LEXICON)
    assert data["clinical_safety_checks"]["fabricated_medical_claims"] == 0
    assert data["clinical_safety_checks"]["nan_landmark_safe_rejected"] is True
    assert data["clinical_safety_checks"]["cold_semantic_mismatch_flagged"] is True
