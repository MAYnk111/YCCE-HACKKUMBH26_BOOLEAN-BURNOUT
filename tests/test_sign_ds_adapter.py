"""Tests for SignDSAdapter isolated-sign recognition backend."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from cedalion.ml.sign_ds_adapter import (
    DEFAULT_SIGN_DS_CHECKPOINT,
    EXPECTED_FEATURE_DIM,
    UNCERTAIN_MESSAGE,
    SignDSAdapter,
)

SAMPLE_FEAT_PATH = Path(r"C:\Users\ADMIN\cedalion_data\sign_ds\features\sign_ds_000.npy")


def test_missing_checkpoint_returns_error(tmp_path: Path) -> None:
    adapter = SignDSAdapter(checkpoint_path=tmp_path / "does_not_exist.pt", device="cpu")
    assert adapter.is_available is False
    status = adapter.status_summary()
    assert status["available"] is False
    assert status["loaded"] is False

    dummy = np.zeros((10, EXPECTED_FEATURE_DIM), dtype=np.float32)
    res = adapter.predict_features(dummy, threshold=0.45)
    assert res.status == "error"
    assert res.recognized_keyword is None
    assert res.error is not None


def test_insufficient_frames_returns_clean_status() -> None:
    adapter = SignDSAdapter(device="cpu")
    too_short = np.zeros((2, EXPECTED_FEATURE_DIM), dtype=np.float32)
    res = adapter.predict_features(too_short, threshold=0.45)
    assert res.status == "insufficient_frames"
    assert res.recognized_keyword is None


def test_invalid_feature_dim_returns_error() -> None:
    adapter = SignDSAdapter(device="cpu")
    wrong_dim = np.zeros((10, 128), dtype=np.float32)
    res = adapter.predict_features(wrong_dim, threshold=0.45)
    assert res.status == "error"
    assert "654" in res.message


@pytest.mark.skipif(
    not (DEFAULT_SIGN_DS_CHECKPOINT.is_file() and SAMPLE_FEAT_PATH.is_file()),
    reason="Local sign_ds checkpoint/features not present",
)
def test_real_checkpoint_and_threshold_uncertainty() -> None:
    adapter = SignDSAdapter(checkpoint_path=DEFAULT_SIGN_DS_CHECKPOINT)
    assert adapter.is_available is True

    feats = np.load(SAMPLE_FEAT_PATH).astype(np.float32)
    assert feats.ndim == 2 and feats.shape[1] == EXPECTED_FEATURE_DIM

    res = adapter.predict_features(feats, threshold=0.45, top_k=5)
    assert res.status in {"recognised", "uncertain"}
    assert res.num_classes == 24
    assert len(res.top_predictions) == 5
    assert 0.0 <= res.confidence <= 1.0
    assert res.feature_shape == [int(feats.shape[0]), EXPECTED_FEATURE_DIM]

    # Forcing a very high threshold must return "Uncertain — please repeat"
    unc = adapter.predict_features(feats, threshold=0.99999, top_k=5)
    assert unc.status == "uncertain"
    assert unc.recognized_keyword is None
    assert unc.message == UNCERTAIN_MESSAGE
