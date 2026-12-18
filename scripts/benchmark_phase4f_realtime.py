"""Measure real Phase 4F streaming, translation, avatar scheduling, WS delivery, and buffer timings."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient

from cedalion.core.config import Settings
from cedalion.language.gloss_reconstructor import GlossReconstructor
from cedalion.language.text_to_isl import TextToISLConverter
from cedalion.main import create_app
from cedalion.ml.streaming_recognizer import MockStreamingRecognizer, PatientStreamingPipeline
from cedalion.schemas.sign_recognition import LandmarkFrame, LandmarkPoint
from cedalion.signkit.adapter import SignKitAdapter
from cedalion.signkit.sync_queue import AvatarSyncController
from cedalion.speech.streaming_doctor import DoctorStreamingSession

REPO_ROOT = Path(__file__).resolve().parent.parent


def _mk_frames(n: int, step_ms: int = 66) -> list[LandmarkFrame]:
    pts_h = [LandmarkPoint(x=0.1, y=0.2, z=0.0) for _ in range(21)]
    pts_p = [LandmarkPoint(x=0.0, y=0.0, z=0.0, visibility=1.0) for _ in range(33)]
    pts_p[11] = LandmarkPoint(x=-0.2, y=0.0, z=0.0, visibility=1.0)
    pts_p[12] = LandmarkPoint(x=0.2, y=0.0, z=0.0, visibility=1.0)
    return [LandmarkFrame(frame_index=i, timestamp_ms=i * step_ms, pose=pts_p, left_hand=pts_h, right_hand=pts_h, face_nonmanual=[]) for i in range(n)]


def main() -> int:
    data_dir = Path(os.environ.get("CEDALION_DATA_DIR", r"C:\Users\ADMIN\cedalion_data"))
    reconstructor = GlossReconstructor()

    # 1. Patient streaming frame capture-to-event + buffer/backpressure telemetry (MockStreamingRecognizer)
    pipe = PatientStreamingPipeline(
        MockStreamingRecognizer([("FEVER", 0.90), ("FEVER", 0.92), ("FEVER", 0.91), ("PAIN", 0.89)]),
        reconstructor,
        consultation_id="bench-4f",
        max_buffer_frames=24,
        window_size=8,
        stride=4,
    )
    frames = _mk_frames(20)
    t_cap0 = time.perf_counter()
    partials, _ = pipe.push_frames(frames)
    cap_to_event_ms = round((time.perf_counter() - t_cap0) * 1000.0, 3)

    # Backpressure drop benchmark
    bp_pipe = PatientStreamingPipeline(
        MockStreamingRecognizer([("HELP", 0.45)]),
        reconstructor,
        max_buffer_frames=16,
        window_size=8,
        stride=4,
        slow_inference_budget_ms=50.0,
    )
    _ = bp_pipe.push_frames(_mk_frames(24), simulated_slow_ms=120.0)

    # 2. Doctor Text-to-ISL translation + AvatarSyncController scheduling + cached Faster-Whisper STT benchmark
    settings = Settings(env="dev", auth_mode="disabled", data_dir=data_dir, recognizer_backend="openhands_slgcn", log_level="WARNING")
    app = create_app(settings)

    with TestClient(app) as client:
        c = app.state.container
        doc_sess = DoctorStreamingSession(c.speech_processor, c.text_to_isl, c.signkit_adapter, consultation_id="bench-4f")

        audio_stt_ms = None
        if c.speech_processor.is_stt_ready:
            t = np.linspace(0, 1.5, 24000, endpoint=False)
            wav = (0.2 * np.sin(2 * np.pi * 220.0 * t)).astype(np.float32)  # 1.5s non-silent audio
            doc_sess.start_stream()
            doc_sess.push_audio_waveform(wav)
            t_stt0 = time.perf_counter()
            _, _ = doc_sess.finalize_audio()
            audio_stt_ms = round((time.perf_counter() - t_stt0) * 1000.0, 2)

        t_tr0 = time.perf_counter()
        isl_evt = doc_sess.translate_text("You do not take 2.5 ml at home for 3 days.")
        trans_ms = round((time.perf_counter() - t_tr0) * 1000.0, 3)

        sync = AvatarSyncController(consultation_id="bench-4f")
        sched_evt, _ = sync.schedule_plan(isl_evt.playback_plan)

        with client.websocket_connect("/api/v1/ai/ws/consultation/bench-4f?role=patient") as ws_pat, \
             client.websocket_connect("/api/v1/ai/ws/consultation/bench-4f?role=doctor") as ws_doc:
            _ = ws_pat.receive_json(); _ = ws_pat.receive_json()
            _ = ws_doc.receive_json(); _ = ws_doc.receive_json()
            _ = ws_pat.receive_json()  # presence update after doctor joins
            t_ws0 = time.perf_counter()
            ws_pat.send_json({"type": "partial_recognition", "partial_gloss": "FEVER", "confidence": 0.90, "is_isolated_baseline": True})
            _ = ws_doc.receive_json()
            ws_delivery_ms = round((time.perf_counter() - t_ws0) * 1000.0, 3)

    metrics = {
        "hardware": {"device": settings.device, "stt_ready": bool(audio_stt_ms is not None)},
        "patient_mock_capture_to_events_ms_20_frames": cap_to_event_ms,
        "patient_mock_peak_window_inf_ms": pipe.metrics.peak_inference_latency_ms,
        "patient_buffer_max_depth": pipe.metrics.max_buffer_depth,
        "patient_overlap_dups_suppressed": pipe.metrics.duplicate_glosses_suppressed,
        "patient_backpressure_frames_dropped": bp_pipe.metrics.frames_dropped_backpressure,
        "doctor_whisper_1_5s_audio_stt_ms": audio_stt_ms,
        "doctor_text_to_isl_plus_signkit_ms": trans_ms,
        "avatar_queue_scheduling_ms": sched_evt.scheduling_latency_ms,
        "ws_ephemeral_delivery_ms": ws_delivery_ms,
        "note": "Capture/backpressure timings use MockStreamingRecognizer; OpenHands real 15-clip post-extraction baseline is 719.64 ms mean in phase4e_15clips_eval.json.",
    }
    out = Path("data/audits/phase4f_performance.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    print(json.dumps(metrics, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
