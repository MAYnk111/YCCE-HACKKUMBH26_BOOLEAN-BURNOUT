"""Tests for Phase 4B real-data evaluation pipeline, metrics, failed-video handling, and OpenHands batch runner."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pytest

from cedalion.ml.metrics import compute_subset_classification_report
from cedalion.ml.openhands_adapter import (
    OpenHandsSubprocessRunner,
    load_openhands_include_glosses,
    map_openhands_word_to_cedalion_gloss,
    raw_sequence_to_openhands_75,
    select_and_normalize_openhands_27,
)
from cedalion.vision.extractor import MediaPipeHolisticExtractor
from cedalion.vision.features import RawLandmarkSequence
from cedalion.vision.pipeline import extract_video_to_npz

OPENHANDS_VENV_PY = Path(r"C:\Users\ADMIN\cedalion_data\.venv_openhands\Scripts\python.exe")
OPENHANDS_TRAIN_CSV = Path(
    r"C:\Users\ADMIN\cedalion_data\models\openhands\include_metadata\Train_Test_Split\train_include.csv"
)
OPENHANDS_TEST_CSV = Path(
    r"C:\Users\ADMIN\cedalion_data\models\openhands\include_metadata\Train_Test_Split\test_include.csv"
)
OPENHANDS_SLGCN_CFG = Path(
    r"C:\Users\ADMIN\cedalion_data\models\openhands\include_slgcn\include\sl_gcn\config.yaml"
)
OPENHANDS_SLGCN_CKPT = Path(
    r"C:\Users\ADMIN\cedalion_data\models\openhands\include_slgcn\include\sl_gcn\epoch=112-step=12203.ckpt"
)
MP_MODEL = Path(r"C:\Users\ADMIN\cedalion_data\models\mediapipe\holistic_landmarker.task")


def test_subset_classification_report_calculations() -> None:
    # 3 samples across classes 0 ("LAPTOP"), 1 ("RADIO"); class 2 ("CAMERA") not in y_true
    y_true = [0, 0, 1]
    logits = np.array(
        [
            [5.0, 1.0, 0.0],  # pred 0 -> correct top1, top3
            [0.5, 4.0, 2.0],  # pred 1 -> wrong top1, top3 ok (0 is #3)
            [0.0, 5.0, 1.0],  # pred 1 -> correct top1, top3
        ],
        dtype=np.float32,
    )
    report = compute_subset_classification_report(y_true, logits, {0: "LAPTOP", 1: "RADIO", 2: "CAMERA"})
    assert report["num_samples"] == 3
    assert report["num_evaluated_classes"] == 2
    assert report["top1_accuracy"] == pytest.approx(2 / 3, abs=1e-4)
    assert report["top3_accuracy"] == pytest.approx(1.0, abs=1e-4)
    # Class 0: TP=1, FP=0, FN=1 => P=1.0, R=0.5, F1=2/3
    # Class 1: TP=1, FP=1, FN=0 => P=0.5, R=1.0, F1=2/3
    assert report["macro_precision"] == pytest.approx(0.75, abs=1e-4)
    assert report["macro_recall"] == pytest.approx(0.75, abs=1e-4)
    assert report["macro_f1"] == pytest.approx(2 / 3, abs=1e-4)
    assert report["confusion_labels"] == ["LAPTOP", "RADIO"]
    assert report["confusion_matrix"] == [[1, 1], [0, 1]]


def test_zero_shoulder_and_missing_hands_stay_finite_in_openhands_27() -> None:
    pose = np.zeros((10, 33, 4), dtype=np.float32)
    lh = np.zeros((10, 21, 3), dtype=np.float32)
    rh = np.zeros((10, 21, 3), dtype=np.float32)
    face = np.zeros((10, 40, 3), dtype=np.float32)
    raw = RawLandmarkSequence(
        pose=pose,
        left_hand=lh,
        right_hand=rh,
        face_nonmanual=face,
        valid_mask=np.zeros((10, 4), dtype=bool),
        timestamps_ms=np.arange(10, dtype=np.int32) * 40,
    )
    p75 = raw_sequence_to_openhands_75(raw)
    assert p75.shape == (2, 10, 75)
    p27_native = select_and_normalize_openhands_27(p75, num_frames=None)
    assert p27_native.shape == (2, 10, 27)
    assert np.isfinite(p27_native).all()


def test_failed_and_synthetic_video_decoding_handling(tmp_path: Path) -> None:
    # 1. Valid synthetic .avi decoding via OpenCV
    ok_video = tmp_path / "valid.avi"
    writer = cv2.VideoWriter(str(ok_video), cv2.VideoWriter_fourcc(*"MJPG"), 25.0, (320, 240))
    assert writer.isOpened()
    frame = np.full((240, 320, 3), 128, dtype=np.uint8)
    for _ in range(5):
        writer.write(frame)
    writer.release()

    ok_cap = cv2.VideoCapture(str(ok_video))
    assert ok_cap.isOpened()
    read_count = 0
    while True:
        ret, _ = ok_cap.read()
        if not ret:
            break
        read_count += 1
    ok_cap.release()
    assert read_count == 5

    # 2. Failed/corrupt video decoding handling
    bad_video = tmp_path / "corrupt.mov"
    bad_video.write_bytes(b"not a real video stream")

    cap = cv2.VideoCapture(str(bad_video))
    assert not cap.isOpened()
    cap.release()

    if not MP_MODEL.is_file():
        pytest.skip("MediaPipe holistic_landmarker.task not accessible")
    try:
        extractor = MediaPipeHolisticExtractor(MP_MODEL, video_mode=False)
    except PermissionError:
        pytest.skip("MediaPipe model file blocked by sandbox permissions")

    with extractor:
        res = extract_video_to_npz(bad_video, tmp_path / "corrupt.npz", extractor, skip_existing=False)
    assert res.status == "corrupt_or_unreadable"
    assert res.output_npz is None


def test_openhands_train_test_gloss_alignment_and_batch_runner() -> None:
    if not (
        OPENHANDS_VENV_PY.is_file()
        and OPENHANDS_TRAIN_CSV.is_file()
        and OPENHANDS_TEST_CSV.is_file()
        and OPENHANDS_SLGCN_CFG.is_file()
        and OPENHANDS_SLGCN_CKPT.is_file()
    ):
        pytest.skip("OpenHands assets not present")

    try:
        tr_g = load_openhands_include_glosses(OPENHANDS_TRAIN_CSV)
        te_g = load_openhands_include_glosses(OPENHANDS_TEST_CSV)
    except PermissionError:
        pytest.skip("Isolated OpenHands metadata blocked by sandbox permissions")

    assert len(tr_g) == 263 and len(te_g) == 263
    assert [map_openhands_word_to_cedalion_gloss(g) for g in tr_g] == [
        map_openhands_word_to_cedalion_gloss(g) for g in te_g
    ]

    runner = OpenHandsSubprocessRunner(OPENHANDS_VENV_PY, OPENHANDS_SLGCN_CFG, OPENHANDS_SLGCN_CKPT)
    c1 = np.random.default_rng(1).normal(size=(2, 48, 27)).astype(np.float32)
    c2 = np.random.default_rng(2).normal(size=(2, 65, 27)).astype(np.float32)
    out = runner.predict_batch_pose27([c1, c2], top_k=3)
    assert len(out["logits"]) == 2
    assert len(out["logits"][0]) == 263
    assert len(out["infer_ms_per_clip"]) == 2
    assert out["load_ms"] > 0
