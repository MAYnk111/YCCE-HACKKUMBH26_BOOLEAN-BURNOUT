"""Tests for AI4Bharat OpenHands 75/27-keypoint adapter, config selection, and checkpoint inference."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import numpy as np
import pytest

from cedalion.core.config import Settings
from cedalion.ml.openhands_adapter import (
    OPENHANDS_MINIMAL_27_INDICES,
    OPENHANDS_SHOULDER_PAIR,
    OpenHandsSubprocessRunner,
    load_openhands_include_glosses,
    map_openhands_word_to_cedalion_gloss,
    raw_sequence_to_openhands_75,
    select_and_normalize_openhands_27,
)
from cedalion.vision.features import RawLandmarkSequence

OPENHANDS_VENV_PY = Path(r"C:\Users\ADMIN\cedalion_data\.venv_openhands\Scripts\python.exe")
OPENHANDS_TRAIN_CSV = Path(
    r"C:\Users\ADMIN\cedalion_data\models\openhands\include_metadata\Train_Test_Split\train_include.csv"
)
OPENHANDS_SLGCN_CFG = Path(
    r"C:\Users\ADMIN\cedalion_data\models\openhands\include_slgcn\include\sl_gcn\config.yaml"
)
OPENHANDS_SLGCN_CKPT = Path(
    r"C:\Users\ADMIN\cedalion_data\models\openhands\include_slgcn\include\sl_gcn\epoch=112-step=12203.ckpt"
)


def _make_synthetic_raw_seq(t_len: int = 24) -> RawLandmarkSequence:
    rng = np.random.default_rng(42)
    pose = rng.uniform(0.2, 0.8, size=(t_len, 33, 4)).astype(np.float32)
    # Place distinct non-zero left/right shoulders at pose indices 11 and 12
    pose[:, 11, 0] = 0.35
    pose[:, 11, 1] = 0.40
    pose[:, 12, 0] = 0.65
    pose[:, 12, 1] = 0.40
    lh = rng.uniform(0.1, 0.9, size=(t_len, 21, 3)).astype(np.float32)
    rh = rng.uniform(0.1, 0.9, size=(t_len, 21, 3)).astype(np.float32)
    face = np.zeros((t_len, 40, 3), dtype=np.float32)
    valid_mask = np.ones((t_len, 4), dtype=bool)
    timestamps_ms = (np.arange(t_len, dtype=np.int32) * 33)
    return RawLandmarkSequence(
        pose=pose,
        left_hand=lh,
        right_hand=rh,
        face_nonmanual=face,
        valid_mask=valid_mask,
        timestamps_ms=timestamps_ms,
    )


def test_raw_sequence_to_openhands_75_mapping() -> None:
    seq = _make_synthetic_raw_seq(12)
    pose_75 = raw_sequence_to_openhands_75(seq)
    assert pose_75.shape == (2, 12, 75)
    assert pose_75.dtype == np.float32
    np.testing.assert_allclose(pose_75[:, :, :33], np.transpose(seq.pose[:, :, :2], (2, 0, 1)))
    np.testing.assert_allclose(pose_75[:, :, 33:54], np.transpose(seq.left_hand[:, :, :2], (2, 0, 1)))
    np.testing.assert_allclose(pose_75[:, :, 54:75], np.transpose(seq.right_hand[:, :, :2], (2, 0, 1)))

    empty_seq = _make_synthetic_raw_seq(0)
    assert raw_sequence_to_openhands_75(empty_seq).shape == (2, 0, 75)


def test_select_and_normalize_openhands_27() -> None:
    seq = _make_synthetic_raw_seq(18)
    pose_75 = raw_sequence_to_openhands_75(seq)
    norm_27 = select_and_normalize_openhands_27(pose_75, num_frames=120, scale_factor=1.0)
    assert len(OPENHANDS_MINIMAL_27_INDICES) == 27
    assert norm_27.shape == (2, 120, 27)
    assert np.isfinite(norm_27).all()

    i1, i2 = OPENHANDS_SHOULDER_PAIR
    mid = ((norm_27[:, :, i1] + norm_27[:, :, i2]) / 2.0).mean(axis=1)
    np.testing.assert_allclose(mid, [0.0, 0.0], atol=1e-5)
    dist = np.sqrt(np.sum((norm_27[:, :, i1] - norm_27[:, :, i2]) ** 2, axis=0)).mean()
    assert dist == pytest.approx(1.0, abs=1e-5)

    with pytest.raises(ValueError, match="Expected pose_75 shape"):
        select_and_normalize_openhands_27(np.zeros((3, 10, 75), dtype=np.float32))


def test_settings_recognizer_backend_config() -> None:
    default_settings = Settings()
    assert default_settings.recognizer_backend == "cedalion_ctc_transformer"

    oh_settings = Settings(
        recognizer_backend="openhands_slgcn",
        openhands_python_path=OPENHANDS_VENV_PY,
        openhands_checkpoint_dir=OPENHANDS_SLGCN_CKPT.parent,
    )
    assert oh_settings.recognizer_backend == "openhands_slgcn"
    assert oh_settings.openhands_python_path == OPENHANDS_VENV_PY
    assert oh_settings.openhands_checkpoint_dir == OPENHANDS_SLGCN_CKPT.parent


def test_openhands_gloss_map_and_real_checkpoint_inference() -> None:
    if not (
        OPENHANDS_VENV_PY.is_file()
        and OPENHANDS_TRAIN_CSV.is_file()
        and OPENHANDS_SLGCN_CFG.is_file()
        and OPENHANDS_SLGCN_CKPT.is_file()
    ):
        pytest.skip("Isolated OpenHands environment/checkpoints not accessible in current environment")

    try:
        glosses = load_openhands_include_glosses(OPENHANDS_TRAIN_CSV)
    except PermissionError:
        pytest.skip("Isolated OpenHands data directory blocked by sandbox permissions")
    assert len(glosses) == 263
    assert map_openhands_word_to_cedalion_gloss("1. loud") == "LOUD"

    seq = _make_synthetic_raw_seq(30)
    pose_75 = raw_sequence_to_openhands_75(seq)
    cedalion_27 = select_and_normalize_openhands_27(pose_75, num_frames=120)

    # Verify numerical parity against OpenHands' native PoseSelect + UniformSubsampling + Normalize
    parity_script = (
        "import json, sys, numpy as np, torch; "
        "from torchvision.transforms import Compose; "
        "from openhands.datasets.pose_transforms import PoseSelect, PoseUniformSubsampling, CenterAndScaleNormalize; "
        "arr = np.array(json.loads(sys.stdin.read()), dtype=np.float32); "
        "t = Compose([PoseSelect('mediapipe_holistic_minimal_27'), PoseUniformSubsampling(120), "
        "CenterAndScaleNormalize('shoulder_mediapipe_holistic_minimal_27')]); "
        "out = t({'frames': torch.tensor(arr)})['frames'].numpy(); "
        "print(json.dumps(out.tolist()))"
    )
    res = subprocess.run(
        [str(OPENHANDS_VENV_PY), "-c", parity_script],
        input=json.dumps(pose_75.tolist()),
        text=True,
        capture_output=True,
        check=True,
    )
    oh_27 = np.array(json.loads(res.stdout.strip().splitlines()[-1]), dtype=np.float32)
    max_diff = float(np.max(np.abs(cedalion_27 - oh_27)))
    assert max_diff < 1e-5

    # Verify SL-GCN checkpoint loads and produces top-3 class predictions
    runner = OpenHandsSubprocessRunner(OPENHANDS_VENV_PY, OPENHANDS_SLGCN_CFG, OPENHANDS_SLGCN_CKPT)
    assert runner.is_available
    pred = runner.predict_from_pose27(cedalion_27, top_k=3)
    assert len(pred["top_indices"]) == 3
    assert len(pred["top_probs"]) == 3
    assert all(0 <= idx < 263 for idx in pred["top_indices"])
    assert all(0.0 <= prob <= 1.0 for prob in pred["top_probs"])
    assert sum(pred["top_probs"]) <= 1.001
