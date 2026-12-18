"""Tests for Phase 3 landmark extraction, normalization, missing handling, and serialization."""

import os
from pathlib import Path

import cv2
import numpy as np
import pytest

from cedalion.schemas.sign_recognition import LandmarkFrame, LandmarkPoint
from cedalion.vision.constants import (
    FACE_NONMANUAL_COUNT,
    HAND_LANDMARKS,
    POSE_LEFT_SHOULDER_IDX,
    POSE_RIGHT_SHOULDER_IDX,
    POSE_TOTAL_LANDMARKS,
    STATIC_FEAT_DIM,
    UNIFIED_FEAT_DIM,
)
from cedalion.vision.extractor import MediaPipeHolisticExtractor, assess_frame_quality
from cedalion.vision.features import (
    RawLandmarkSequence,
    build_temporal_features,
    frames_to_raw_sequence,
    interpolate_short_gaps,
    pad_and_mask_batch,
)
from cedalion.vision.normalization import (
    normalize_face_nonmanual,
    normalize_hand_frame,
    normalize_pose_frame,
)
from cedalion.vision.pipeline import StreamingFeatureBuffer, extract_video_to_npz


def _make_pose(dx: float = 0.0, dy: float = 0.0, scale: float = 1.0) -> list[LandmarkPoint]:
    pts = [LandmarkPoint(x=0.5 * scale + dx, y=0.5 * scale + dy, z=0.0, visibility=0.95) for _ in range(POSE_TOTAL_LANDMARKS)]
    # Set distinct left/right shoulders (11, 12)
    pts[POSE_LEFT_SHOULDER_IDX] = LandmarkPoint(x=0.4 * scale + dx, y=0.4 * scale + dy, z=0.0, visibility=0.99)
    pts[POSE_RIGHT_SHOULDER_IDX] = LandmarkPoint(x=0.6 * scale + dx, y=0.4 * scale + dy, z=0.0, visibility=0.99)
    return pts


def _make_hand(dx: float = 0.0, dy: float = 0.0, scale: float = 1.0) -> list[LandmarkPoint]:
    pts = []
    for i in range(HAND_LANDMARKS):
        pts.append(LandmarkPoint(x=(0.3 + 0.005 * i) * scale + dx, y=(0.5 + 0.01 * i) * scale + dy, z=0.0))
    return pts


def _make_face(mouth_open_delta: float = 0.02) -> list[LandmarkPoint]:
    # 40 points matching FACE_NONMANUAL_COUNT
    pts = [LandmarkPoint(x=0.5, y=0.3, z=0.0) for _ in range(FACE_NONMANUAL_COUNT)]
    # Local indices from constants: nose=34 (orig 1), mouth_top=26 (orig 13), mouth_bot=27 (orig 14),
    # mouth_l=22 (orig 61), mouth_r=23 (orig 291), l_temple=38 (orig 234), r_temple=39 (orig 454)
    pts[34] = LandmarkPoint(x=0.50, y=0.30, z=0.0)
    pts[38] = LandmarkPoint(x=0.42, y=0.30, z=0.02)
    pts[39] = LandmarkPoint(x=0.58, y=0.30, z=0.02)
    pts[22] = LandmarkPoint(x=0.47, y=0.36, z=0.0)
    pts[23] = LandmarkPoint(x=0.53, y=0.36, z=0.0)
    pts[26] = LandmarkPoint(x=0.50, y=0.35, z=0.0)
    pts[27] = LandmarkPoint(x=0.50, y=0.35 + mouth_open_delta, z=0.0)
    return pts


def test_pose_and_hand_normalization_translation_and_scale_invariant():
    p1 = np.array([[pt.x, pt.y, pt.z, 1.0] for pt in _make_pose(dx=0.0, dy=0.0, scale=1.0)], dtype=np.float32)
    p2 = np.array([[pt.x, pt.y, pt.z, 1.0] for pt in _make_pose(dx=0.15, dy=-0.1, scale=1.5)], dtype=np.float32)
    n1 = normalize_pose_frame(p1)
    n2 = normalize_pose_frame(p2)
    assert n1.shape == (25, 3)
    assert np.allclose(n1, n2, atol=1e-4)

    h1 = np.array([[pt.x, pt.y, pt.z] for pt in _make_hand(dx=0.0, dy=0.0, scale=1.0)], dtype=np.float32)
    h2 = np.array([[pt.x, pt.y, pt.z] for pt in _make_hand(dx=0.2, dy=0.1, scale=2.0)], dtype=np.float32)
    hn1 = normalize_hand_frame(h1)
    hn2 = normalize_hand_frame(h2)
    assert hn1.shape == (21, 3)
    assert np.allclose(hn1[0], 0.0, atol=1e-6)
    assert np.allclose(hn1, hn2, atol=1e-4)


def test_face_nonmanual_mouth_aperture_increases_when_mouth_opens():
    f_closed = np.array([[pt.x, pt.y, pt.z] for pt in _make_face(mouth_open_delta=0.005)], dtype=np.float32)
    f_open = np.array([[pt.x, pt.y, pt.z] for pt in _make_face(mouth_open_delta=0.05)], dtype=np.float32)
    _, aux_closed = normalize_face_nonmanual(f_closed)
    _, aux_open = normalize_face_nonmanual(f_open)
    # index 4 is mouth_open
    assert aux_open[4] > aux_closed[4] * 3.0


def test_missing_landmark_short_gap_interpolated_but_long_gap_stays_invalid():
    arr = np.zeros((12, 2, 3), dtype=np.float32)
    mask = np.zeros(12, dtype=bool)
    arr[0] = 1.0
    arr[3] = 4.0  # gap = 2 frames (<= 5) -> interpolated
    arr[11] = 10.0  # gap = 7 frames (> 5) -> NOT interpolated
    mask[[0, 3, 11]] = True

    out, out_mask = interpolate_short_gaps(arr, mask, max_gap_frames=5)
    assert bool(out_mask[1]) is True and bool(out_mask[2]) is True
    assert np.allclose(out[1], 2.0, atol=1e-5)
    assert np.allclose(out[2], 3.0, atol=1e-5)
    assert bool(out_mask[5]) is False and bool(out_mask[8]) is False
    assert np.allclose(out[5], 0.0)


def test_temporal_features_reproducible_and_batch_padding_masks():
    frames = [
        LandmarkFrame(
            frame_index=i,
            timestamp_ms=i * 40,
            left_hand=_make_hand(),
            right_hand=_make_hand(dx=0.3),
            pose=_make_pose(),
            face=_make_face(),
        )
        for i in range(10)
    ]
    raw = frames_to_raw_sequence(frames)
    f1, m1 = build_temporal_features(raw, include_velocity=True, target_fps=25.0)
    f2, m2 = build_temporal_features(raw, include_velocity=True, target_fps=25.0)
    assert f1.shape == (10, UNIFIED_FEAT_DIM)
    assert m1.shape == (10, 4)
    assert np.array_equal(f1, f2)
    assert np.array_equal(m1, m2)

    static_f, _ = build_temporal_features(raw, include_velocity=False, target_fps=None)
    assert static_f.shape == (10, STATIC_FEAT_DIM)

    padded, attn_mask, lengths = pad_and_mask_batch([f1, f1[:4]])
    assert padded.shape == (2, 10, UNIFIED_FEAT_DIM)
    assert attn_mask.shape == (2, 10)
    assert list(lengths) == [10, 4]
    assert bool(attn_mask[1, 3]) is True
    assert bool(attn_mask[1, 4]) is False
    assert np.allclose(padded[1, 4:], 0.0)


def test_npz_serialization_roundtrip_and_streaming_parity(tmp_path):
    frames = [
        LandmarkFrame(
            frame_index=i,
            timestamp_ms=i * 40,
            left_hand=_make_hand() if i != 2 else [],
            right_hand=_make_hand(dx=0.2),
            pose=_make_pose(),
            face=_make_face(),
        )
        for i in range(8)
    ]
    buf = StreamingFeatureBuffer(max_frames=32, include_velocity=True)
    for fr in frames:
        buf.push(fr)
    stream_feats, stream_mask = buf.build_features()

    raw = frames_to_raw_sequence(frames)
    npz_path = tmp_path / "clip.npz"
    raw.save_npz(npz_path)
    loaded = RawLandmarkSequence.load_npz(npz_path)
    batch_feats, batch_mask = build_temporal_features(loaded, include_velocity=True)

    assert np.array_equal(stream_mask, batch_mask)
    # float16 compression roundtrip tolerance
    assert np.allclose(stream_feats, batch_feats, atol=2e-2)


def test_frame_quality_and_video_pipeline_corrupt_and_synthetic_mp4(tmp_path):
    dark = np.zeros((240, 320, 3), dtype=np.uint8)
    q_dark = assess_frame_quality(dark)
    assert q_dark.brightness_ok is False
    assert q_dark.overall_ok is False

    bright_sharp = np.full((240, 320, 3), 130, dtype=np.uint8)
    cv2.rectangle(bright_sharp, (40, 40), (200, 180), (20, 20, 20), 3)
    q_ok = assess_frame_quality(bright_sharp)
    assert q_ok.resolution_ok is True
    assert q_ok.brightness_ok is True
    assert q_ok.sharpness_ok is True
    assert q_ok.overall_ok is True

    # Test corrupt video file handling cleanly
    bad_video = tmp_path / "corrupt.mp4"
    bad_video.write_bytes(b"not-a-valid-video")

    model_path = Path(os.environ.get("CEDALION_DATA_DIR", r"C:\Users\ADMIN\cedalion_data")) / "models" / "mediapipe" / "holistic_landmarker.task"
    try:
        with model_path.open("rb") as fh:
            fh.read(1)
    except OSError:
        pytest.skip("holistic_landmarker.task not readable from current sandbox")

    # Create a real synthetic 6-frame MP4 video
    good_video = tmp_path / "synthetic.mp4"
    writer = cv2.VideoWriter(str(good_video), cv2.VideoWriter_fourcc(*"mp4v"), 25.0, (320, 240))
    for _ in range(6):
        writer.write(bright_sharp)
    writer.release()

    with MediaPipeHolisticExtractor(model_path, video_mode=False) as extractor:
        res_bad = extract_video_to_npz(bad_video, tmp_path / "bad.npz", extractor)
        assert res_bad.status == "corrupt_or_unreadable"

        out_npz = tmp_path / "good.npz"
        res_good = extract_video_to_npz(good_video, out_npz, extractor)
        assert res_good.status == "extracted"
        assert res_good.sampled_frames == 6
        assert out_npz.is_file()
