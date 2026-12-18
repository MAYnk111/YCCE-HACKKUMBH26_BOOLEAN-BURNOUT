"""Deterministic Phase 4F real-time Patient <-> Doctor integration tests (synthetic/mock fixtures)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient

from cedalion.core.config import Settings
from cedalion.language.gloss_reconstructor import GlossReconstructor
from cedalion.language.text_to_isl import TextToISLConverter
from cedalion.main import create_app
from cedalion.ml.clinical_recognition import ClinicalRecognitionPipeline
from cedalion.ml.streaming_recognizer import (
    CedalionCTCStreamingBackend,
    MockStreamingRecognizer,
    OpenHandsIsolatedStreamingBackend,
    PatientStreamingPipeline,
)
from cedalion.schemas.realtime_events import (
    ConnectionStatusEvent,
    LandmarkBatchEvent,
    REALTIME_SCHEMA_VERSION,
)
from cedalion.schemas.sign_recognition import LandmarkFrame, LandmarkPoint
from cedalion.signkit.adapter import SignKitAdapter
from cedalion.signkit.sync_queue import AvatarSyncController
from cedalion.speech.streaming_doctor import DoctorStreamingSession

REPO_ROOT = Path(__file__).resolve().parent.parent


def _mk_frames(count: int, *, start_ts_ms: int = 0, step_ms: int = 67) -> list[LandmarkFrame]:
    pts_hand = [LandmarkPoint(x=0.1, y=0.2, z=0.0) for _ in range(21)]
    pts_pose = [LandmarkPoint(x=0.0, y=0.0, z=0.0, visibility=1.0) for _ in range(33)]
    pts_pose[11] = LandmarkPoint(x=-0.2, y=0.0, z=0.0, visibility=1.0)
    pts_pose[12] = LandmarkPoint(x=0.2, y=0.0, z=0.0, visibility=1.0)
    return [
        LandmarkFrame(
            frame_index=i,
            timestamp_ms=start_ts_ms + i * step_ms,
            pose=pts_pose,
            left_hand=pts_hand,
            right_hand=pts_hand,
            face_nonmanual=[],
        )
        for i in range(count)
    ]


# ---------------------------------------------------------------------------
# Group A: Patient-to-Doctor Streaming Pipeline Tests
# ---------------------------------------------------------------------------
def test_a_patient_streaming_overlap_dedup_backpressure_and_gaps() -> None:
    # 1. Multi-sign synthetic sequence with overlapping window dedup
    # Buffer window=8, stride=4, stability_count=2.
    # Windows emit: FEVER, FEVER (stable #1), FEVER (overlap dedup), PAIN, PAIN (stable #2)
    mock_backend = MockStreamingRecognizer(
        [("FEVER", 0.90), ("FEVER", 0.91), ("FEVER", 0.92), ("PAIN", 0.89), ("PAIN", 0.90)]
    )
    pipe = PatientStreamingPipeline(
        mock_backend,
        GlossReconstructor(),
        consultation_id="p4f-room",
        max_buffer_frames=20,
        window_size=8,
        stride=4,
        stability_count=2,
    )
    # 24 continuous frames (66ms apart) -> 5 overlapping windows: start=0..16
    frames = _mk_frames(24, start_ts_ms=0, step_ms=66)
    batch_evt = LandmarkBatchEvent(consultation_id="p4f-room", frames=frames, capture_fps=15.0)
    assert batch_evt.schema_version == REALTIME_SCHEMA_VERSION

    partials, uncertainties = pipe.push_frames(frames)
    assert len(partials) == 5
    assert uncertainties == []
    assert pipe.metrics.max_buffer_depth == 20  # bounded ring buffer respected
    assert pipe.metrics.duplicate_glosses_suppressed >= 1  # 3rd FEVER suppressed across overlapping window

    final_evt = pipe.finalize_utterance()
    assert final_evt.gloss_sequence == ["FEVER", "PAIN"]
    assert final_evt.is_isolated_baseline is False

    # 2. Camera frame gap & backpressure drop handling
    pipe2 = PatientStreamingPipeline(
        MockStreamingRecognizer([("HELP", 0.42), ("HELP", 0.40)]),
        GlossReconstructor(),
        max_buffer_frames=16,
        window_size=8,
        stride=4,
        slow_inference_budget_ms=50.0,
    )
    gap_frames = _mk_frames(6, start_ts_ms=0, step_ms=66) + _mk_frames(10, start_ts_ms=1500, step_ms=66)
    partials_slow, unc_slow = pipe2.push_frames(gap_frames, simulated_slow_ms=120.0)
    assert pipe2.metrics.frames_dropped_camera_gap >= 1
    assert pipe2.metrics.frames_dropped_backpressure > 0
    assert len(unc_slow) >= 1  # low confidence (0.42) triggers UncertaintyConfirmationEvent

    final_unc = pipe2.finalize_utterance()
    assert final_unc.needs_confirmation is True
    assert final_unc.clarification_prompt is not None


def test_a_isolated_openhands_guardrail_and_untrained_ctc_gate() -> None:
    oh_pipe = ClinicalRecognitionPipeline(
        GlossReconstructor(),
        predict_fn=lambda arr, k: {"top_indices": [0, 1], "top_probs": [0.92, 0.05]},
        gloss_list=["98.sick", "87.Doctor"],
    )
    isolated_backend = OpenHandsIsolatedStreamingBackend(oh_pipe)
    stream = PatientStreamingPipeline(isolated_backend, GlossReconstructor(), window_size=8, stride=4, stability_count=2)
    stream.push_frames(_mk_frames(12))
    out = stream.finalize_utterance()
    # Critical rule: isolated OpenHands never claims continuous multi-sign fluency
    assert out.is_isolated_baseline is True
    assert out.needs_confirmation is True
    assert "isolated" in (out.clarification_prompt or "").lower()

    # Untrained CedalionCTCStreamingBackend stays gated off
    ctc = CedalionCTCStreamingBackend(checkpoint_ready=True)
    assert ctc.is_ready is False
    ctc_out = ctc.predict_window(_mk_frames(4)[0] and __import__("cedalion.vision.features", fromlist=["frames_to_raw_sequence"]).frames_to_raw_sequence(_mk_frames(4)))
    assert ctc_out.needs_confirmation is True
    assert ctc_out.gloss is None


# ---------------------------------------------------------------------------
# Group B: Doctor-to-Patient Live Audio, Translation & Avatar Sync Tests
# ---------------------------------------------------------------------------
@dataclass
class _StubSTTResult:
    text: str
    confidence: float = 0.88
    is_uncertain: bool = False
    warnings: list[str] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.warnings is None:
            self.warnings = []


class _MockStreamingSTT:
    is_stt_ready = True

    def __init__(self, responses: list[str]) -> None:
        self._responses = responses
        self._idx = 0

    def transcribe_waveform(self, audio_f32: np.ndarray) -> _StubSTTResult:
        txt = self._responses[min(self._idx, len(self._responses) - 1)]
        self._idx += 1
        return _StubSTTResult(text=txt, confidence=0.89, is_uncertain=False)


def test_b_doctor_streaming_partial_dedup_interruption_and_avatar_sync() -> None:
    # 1. Partial duplicate suppression & final dosage/negation conversion
    stt = _MockStreamingSTT(
        [
            "Take 2.5 ml",
            "Take 2.5 ml",  # duplicate unchanged partial -> must be suppressed
            "Do not take 2.5 ml at home for 3 days.",
        ]
    )
    doc = DoctorStreamingSession(stt, TextToISLConverter(), SignKitAdapter(REPO_ROOT / "external" / "Sign-Kit"), consultation_id="p4f-doc")
    doc.start_stream()

    p1 = doc.push_audio_waveform(np.ones(8000, dtype=np.float32) * 0.1)
    assert p1 is not None and p1.phase == "partial" and p1.transcript == "Take 2.5 ml"

    p2 = doc.push_audio_waveform(np.ones(4000, dtype=np.float32) * 0.1)
    assert p2 is None  # duplicate partial suppressed cleanly
    assert doc.metrics.duplicate_partials_suppressed == 1

    final_stt, isl_evt = doc.finalize_audio()
    assert final_stt.phase == "final"
    assert isl_evt is not None and isl_evt.playback_plan is not None
    assert "2.5" in isl_evt.isl_glosses and "ML" in isl_evt.isl_glosses and "NOT" in isl_evt.isl_glosses
    assert "HOME" in isl_evt.isl_glosses

    # 2. Avatar queue order, unsupported fallback, pause/resume, stale generation cancel, neutral reset
    sync = AvatarSyncController(consultation_id="p4f-doc")
    sched_evt, steps = sync.schedule_plan(isl_evt.playback_plan)
    assert sched_evt.status == "queued"
    assert [s.gloss for s in steps] == isl_evt.isl_glosses
    home_idx = next(i for i, s in enumerate(steps) if s.gloss == "HOME")
    not_idx = next(i for i, s in enumerate(steps) if s.gloss == "NOT")
    assert steps[home_idx].available is True and steps[home_idx].subtitle_event.supported_animation is True
    assert steps[not_idx].available is False and steps[not_idx].subtitle_event.supported_animation is False

    old_gen = sync.generation_id
    s0 = sync.advance_step(old_gen)
    assert hasattr(s0, "gloss") and s0.playback_event.status == "playing"
    p_evt = sync.pause()
    assert p_evt.status == "paused"
    r_evt = sync.resume()
    assert r_evt.status == "resumed"

    # Interrupt / reset invalidates old generation_id so stale ticks cancel safely
    rst_evt = sync.cancel_and_reset()
    assert rst_evt.status == "reset"
    stale = sync.advance_step(old_gen)
    assert stale.status == "cancelled"

    # 3. Mic interruption & typed fallback verification
    doc.start_stream()
    _ = doc.push_audio_waveform(np.ones(8000, dtype=np.float32) * 0.1)
    int_evt = doc.interrupt_stream()
    assert int_evt is not None and int_evt.interrupted is True
    typed_evt = doc.translate_text("You go home", source_mode="typed")
    assert typed_evt.isl_glosses == ["YOU", "GO", "HOME"]


# ---------------------------------------------------------------------------
# Group C: Full Duplex Shared Consultation & Reconnection Tests
# ---------------------------------------------------------------------------
def test_c_full_duplex_ws_simultaneous_routing_ordering_and_reconnect() -> None:
    app = create_app(Settings(env="test", auth_mode="disabled", log_level="WARNING"))
    conn_evt = ConnectionStatusEvent(consultation_id="duplex-1", role="patient", state="connected")
    assert conn_evt.schema_version == REALTIME_SCHEMA_VERSION

    with TestClient(app) as client:
        with client.websocket_connect("/api/v1/ai/ws/consultation/duplex-1?role=patient") as ws_pat, \
             client.websocket_connect("/api/v1/ai/ws/consultation/duplex-1?role=doctor") as ws_doc:
            sync_pat = ws_pat.receive_json()
            assert sync_pat["schema_version"] == "1.0.0"
            _ = ws_pat.receive_json()  # presence when patient joined
            sync_doc = ws_doc.receive_json()
            assert sync_doc["type"] == "room_sync"
            _ = ws_doc.receive_json()  # presence when doctor joined
            _ = ws_pat.receive_json()  # presence update to patient when doctor joined

            # Ephemeral live partial sign + doctor live partial transcript in both directions
            ws_pat.send_json({"type": "partial_recognition", "partial_gloss": "FEVER", "confidence": 0.88, "is_stable": False, "is_isolated_baseline": True})
            ws_doc.send_json({"type": "doctor_transcript", "phase": "partial", "transcript": "Do you have fever?"})

            doc_msgs = [ws_doc.receive_json(), ws_doc.receive_json()]
            pat_msgs = [ws_pat.receive_json(), ws_pat.receive_json()]
            assert [m["room_event_seq"] for m in doc_msgs] == sorted(m["room_event_seq"] for m in doc_msgs)
            assert any(m["type"] == "partial_recognition" and m["partial_gloss"] == "FEVER" for m in doc_msgs)
            assert any(m["type"] == "doctor_transcript" and m["transcript"] == "Do you have fever?" for m in pat_msgs)

            # Finalized REST broadcasts from both sides simultaneously with idempotent dedup
            r_pat = client.post(
                "/api/v1/ai/demo/consultation/duplex-1/patient-recognition",
                json={
                    "message_id": "fd-pat-1",
                    "recognized_sign": "FEVER",
                    "confidence": 0.90,
                    "confidence_level": "high",
                    "clinical_mapping_status": "verified_equivalent",
                    "clinical_english": "I have fever.",
                    "needs_confirmation": False,
                },
            )
            r_doc = client.post(
                "/api/v1/ai/demo/consultation/duplex-1/doctor-response",
                json={"message_id": "fd-doc-1", "text": "You rest at home for 3 days.", "source_mode": "typed"},
            )
            assert r_pat.status_code == 200 and r_doc.status_code == 200

            b_doc = [ws_doc.receive_json(), ws_doc.receive_json()]
            b_pat = [ws_pat.receive_json(), ws_pat.receive_json()]
            assert [m["message"]["message_id"] for m in b_doc] == ["fd-pat-1", "fd-doc-1"]
            assert [m["message"]["message_id"] for m in b_pat] == ["fd-pat-1", "fd-doc-1"]

        # Patient reconnects cleanly and receives exact non-duplicated session history
        with client.websocket_connect("/api/v1/ai/ws/consultation/duplex-1?role=patient") as ws_pat2:
            resync = ws_pat2.receive_json()
            assert [m["message_id"] for m in resync["history"]] == ["fd-pat-1", "fd-doc-1"]
