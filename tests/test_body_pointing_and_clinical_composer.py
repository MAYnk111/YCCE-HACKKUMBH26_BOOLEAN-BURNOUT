"""Tests for MediaPipe body pointing, sensory mapping, and clinical message combination."""

from __future__ import annotations

import numpy as np

from cedalion.language.clinical_composer import compose_clinical_message
from cedalion.schemas.sign_recognition import LandmarkFrame, LandmarkPoint
from cedalion.vision.body_pointing import (
    SENSORY_BODY_MAP,
    SUPPORTED_BODY_REGIONS,
    detect_body_pointing,
)


def _make_pose_frame(point_xy: tuple[float, float], hand: str = "right") -> LandmarkFrame:
    pose = np.zeros((33, 3), dtype=np.float32)
    pose[0] = [0.50, 0.20, 0.0]   # nose
    pose[2] = [0.53, 0.17, 0.0]   # left eye
    pose[5] = [0.47, 0.17, 0.0]   # right eye
    pose[7] = [0.57, 0.19, 0.0]   # left ear
    pose[8] = [0.43, 0.19, 0.0]   # right ear
    pose[11] = [0.60, 0.35, 0.0]  # left shoulder
    pose[12] = [0.40, 0.35, 0.0]  # right shoulder
    pose[23] = [0.57, 0.65, 0.0]  # left hip
    pose[24] = [0.43, 0.65, 0.0]  # right hip
    pose[25] = [0.57, 0.82, 0.0]  # left knee
    pose[26] = [0.43, 0.82, 0.0]  # right knee

    lh = np.zeros((21, 3), dtype=np.float32)
    rh = np.zeros((21, 3), dtype=np.float32)
    target_hand = rh if hand == "right" else lh
    target_hand[5] = [point_xy[0] + 0.03, point_xy[1] + 0.03, 0.0]
    target_hand[8] = [point_xy[0], point_xy[1], 0.0]

    def _to_pts(arr: np.ndarray) -> list[LandmarkPoint]:
        return [LandmarkPoint(x=float(r[0]), y=float(r[1]), z=float(r[2])) for r in arr]

    return LandmarkFrame(
        frame_index=1,
        timestamp_ms=40,
        pose=_to_pts(pose),
        left_hand=_to_pts(lh),
        right_hand=_to_pts(rh),
        face_nonmanual=_to_pts(np.zeros((40, 3), dtype=np.float32)),
    )


def test_supported_body_regions_and_sensory_map():
    assert len(SUPPORTED_BODY_REGIONS) == 20
    assert SENSORY_BODY_MAP["eyes"] == "Sight / vision"
    assert SENSORY_BODY_MAP["ears"] == "Hearing"
    assert SENSORY_BODY_MAP["nose"] == "Smell"
    assert SENSORY_BODY_MAP["tongue"] == "Taste"


def test_body_pointing_stomach_and_left_ear():
    # Stomach is 70% from mid_sh (0.5, 0.35) to mid_hip (0.5, 0.65) -> (0.50, 0.56)
    stomach_res = detect_body_pointing(_make_pose_frame((0.50, 0.56), hand="right"))
    assert stomach_res.region == "abdomen_stomach"
    assert stomach_res.ambiguous is False

    ear_res = detect_body_pointing(_make_pose_frame((0.57, 0.19), hand="left"))
    assert ear_res.region == "ears"
    assert ear_res.side == "left"
    assert ear_res.sensory_category == "Hearing"
    assert ear_res.sensory_prompt == "Are you having a hearing problem?"


def test_body_pointing_missing_hands_is_ambiguous():
    pts33 = [LandmarkPoint(x=0.0, y=0.0, z=0.0) for _ in range(33)]
    pts21 = [LandmarkPoint(x=0.0, y=0.0, z=0.0) for _ in range(21)]
    pts40 = [LandmarkPoint(x=0.0, y=0.0, z=0.0) for _ in range(40)]
    frame = LandmarkFrame(
        frame_index=0,
        timestamp_ms=40,
        pose=pts33,
        left_hand=pts21,
        right_hand=pts21,
        face_nonmanual=pts40,
    )
    res = detect_body_pointing(frame)
    assert res.region is None
    assert res.ambiguous is True


def test_clinical_message_combination_and_negation():
    msg1 = compose_clinical_message(
        recognised_glosses=["PAIN"],
        reconstructed_english="Patient has pain.",
        detected_body_part="abdomen_stomach",
        side="center",
        symptom_category="Pain",
        patient_confirmed=True,
        confidence=0.85,
    )
    assert msg1.combined_english == "Patient reports pain in the abdomen / stomach area."
    assert msg1.needs_clarification is False

    msg2 = compose_clinical_message(
        detected_body_part="ears",
        side="left",
        sensory_category="Hearing",
        patient_confirmed=True,
        confidence=0.90,
    )
    assert msg2.combined_english == "Patient reports difficulty hearing."

    msg3 = compose_clinical_message(
        detected_body_part="nose",
        side="center",
        patient_confirmed=False,
        confidence=0.80,
    )
    assert msg3.combined_english == "Patient indicated the nose area. Symptom not yet specified."
    assert msg3.needs_clarification is True

    msg_neg = compose_clinical_message(
        recognised_glosses=["NO", "PAIN"],
        reconstructed_english="No pain.",
        selected_3d_location="chest",
        side="center",
        symptom_category="Pain",
        patient_confirmed=True,
        confidence=0.88,
    )
    assert msg_neg.combined_english == "Patient reports no pain in the chest area."


def test_api_body_pointing_and_clinical_compose_endpoints():
    from fastapi.testclient import TestClient
    from cedalion.main import app

    client = TestClient(app)
    frame = _make_pose_frame((0.50, 0.56), hand="right")
    r1 = client.post("/api/v1/ai/recognize/body-pointing/detect", json=frame.model_dump(mode="json"))
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["region"] == "abdomen_stomach"

    r2 = client.post(
        "/api/v1/ai/recognize/clinical-message/compose",
        json={
            "recognised_glosses": ["PAIN"],
            "reconstructed_english": "Patient has pain.",
            "detected_body_part": d1["region"],
            "side": d1["side"],
            "symptom_category": "Pain",
            "patient_confirmed": True,
            "confidence": 0.85,
        },
    )
    assert r2.status_code == 200
    assert r2.json()["combined_english"] == "Patient reports pain in the abdomen / stomach area."
