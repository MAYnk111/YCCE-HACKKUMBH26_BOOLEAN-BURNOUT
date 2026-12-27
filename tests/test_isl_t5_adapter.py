"""Tests for experimental iSign T5-Small Motion adapter and clinical-composer route."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from cedalion.main import app
from cedalion.ml.isl_t5_adapter import ISLT5SubprocessRunner, frames_to_isl_t5_600
from cedalion.schemas.sign_recognition import LandmarkFrame, LandmarkPoint


def _sample_frame(idx: int = 0) -> LandmarkFrame:
    return LandmarkFrame(
        frame_index=idx,
        timestamp_ms=idx * 40,
        pose=[LandmarkPoint(x=0.5, y=0.5, z=0.0) for _ in range(33)],
        left_hand=[LandmarkPoint(x=0.4, y=0.6, z=0.0) for _ in range(21)],
        right_hand=[LandmarkPoint(x=0.6, y=0.6, z=0.0) for _ in range(21)],
        face_nonmanual=[LandmarkPoint(x=0.5, y=0.2, z=0.0) for _ in range(40)],
    )


def test_frames_to_isl_t5_600_shape_and_empty():
    assert frames_to_isl_t5_600([]).shape == (0, 600)
    arr = frames_to_isl_t5_600([_sample_frame(0), _sample_frame(1)])
    assert arr.shape == (2, 600)


def test_isl_t5_runner_missing_model_graceful(tmp_path: Path):
    runner = ISLT5SubprocessRunner(
        python_exe=tmp_path / "missing.exe",
        model_dir=tmp_path / "missing_model",
        inference_dir=tmp_path / "missing_inf",
    )
    assert runner.is_available is False
    res = runner.translate_frames([_sample_frame(0)])
    assert res.experimental is True
    assert res.error is not None


def test_isl_t5_translate_endpoint_routes_through_composer():
    client = TestClient(app)
    st = client.get("/api/v1/ai/recognize/isl-t5-status")
    assert st.status_code == 200
    assert st.json()["experimental"] is True

    res = client.post(
        "/api/v1/ai/recognize/isl-t5-translate",
        json={"frames": [], "detected_body_part": "chest", "patient_confirmed": False},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["experimental"] is True
    assert data["clinical_message"]["needs_clarification"] is True
