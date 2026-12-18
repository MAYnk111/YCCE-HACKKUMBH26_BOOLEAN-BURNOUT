"""Tests for Phase 4 ML models, CTC decoding, metrics, training loop, and inference engine."""

import json
from pathlib import Path

import numpy as np
import pytest
import torch
from fastapi.testclient import TestClient
from torch.utils.data import DataLoader

from cedalion.core.config import Settings
from cedalion.main import create_app
from cedalion.ml.dataset import LandmarkSample, NPZLandmarkDataset, collate_sequence_batch
from cedalion.ml.decoder import decode_ctc_with_timestamps
from cedalion.ml.metrics import compute_gloss_error_rate, compute_isolated_metrics
from cedalion.ml.models import ModelConfig, build_model
from cedalion.ml.sign_recognizer import SignRecognitionEngine
from cedalion.ml.trainer import TrainConfig, evaluate_model, load_model_checkpoint, train_model
from cedalion.ml.vocabulary import BLANK_ID, SignVocabulary
from cedalion.schemas.sign_recognition import LandmarkFrame, LandmarkPoint
from cedalion.vision.constants import FACE_NONMANUAL_COUNT, HAND_LANDMARKS, POSE_TOTAL_LANDMARKS, UNIFIED_FEAT_DIM
from cedalion.vision.features import RawLandmarkSequence


def _make_synthetic_frames(n_frames: int = 20, offset: float = 0.0) -> list[LandmarkFrame]:
    frames = []
    for i in range(n_frames):
        pose = [LandmarkPoint(x=0.5 + offset, y=0.5, z=0.0, visibility=0.95) for _ in range(POSE_TOTAL_LANDMARKS)]
        pose[11] = LandmarkPoint(x=0.4 + offset, y=0.4, z=0.0, visibility=0.99)
        pose[12] = LandmarkPoint(x=0.6 + offset, y=0.4, z=0.0, visibility=0.99)
        lh = [LandmarkPoint(x=0.3 + 0.004 * j + offset, y=0.5 + 0.005 * j, z=0.0) for j in range(HAND_LANDMARKS)]
        rh = [LandmarkPoint(x=0.7 + 0.004 * j + offset, y=0.5 + 0.005 * j, z=0.0) for j in range(HAND_LANDMARKS)]
        face = [LandmarkPoint(x=0.5 + offset, y=0.3, z=0.0) for _ in range(FACE_NONMANUAL_COUNT)]
        face[34] = LandmarkPoint(x=0.5 + offset, y=0.3, z=0.0)
        face[38] = LandmarkPoint(x=0.42 + offset, y=0.3, z=0.01)
        face[39] = LandmarkPoint(x=0.58 + offset, y=0.3, z=0.01)
        frames.append(
            LandmarkFrame(
                frame_index=i,
                timestamp_ms=i * 40,
                left_hand=lh,
                right_hand=rh,
                pose=pose,
                face=face,
            )
        )
    return frames


def test_vocabulary_roundtrip(tmp_path):
    vocab = SignVocabulary(["fever", "chest", "pain"])
    assert vocab.num_classes == 5
    ids = vocab.encode(["CHEST", "PAIN", "UNKNOWN_GLOSS"])
    assert ids == [3, 4, 1]
    assert vocab.decode_ids([0, 3, 1, 4], skip_special=True) == ["CHEST", "PAIN"]

    vpath = tmp_path / "vocab.json"
    vocab.save_json(vpath)
    loaded = SignVocabulary.load_json(vpath)
    assert loaded.token_to_id("PAIN") == 4


@pytest.mark.parametrize("arch", ["transformer", "bigru", "bilstm"])
def test_all_three_architectures_forward_shapes(arch):
    cfg = ModelConfig(arch=arch, num_classes=12, d_model=64, nhead=4, num_layers=2, dim_feedforward=128)
    model = build_model(cfg)
    x = torch.randn(2, 24, UNIFIED_FEAT_DIM)
    lengths = torch.tensor([24, 15], dtype=torch.long)
    out = model(x, lengths)
    assert out["ctc_logits"].shape == (2, 12, 12)  # 2x subsample
    assert out["isolated_logits"].shape == (2, 12)
    assert out["out_lengths"].tolist() == [12, 8]
    assert bool(out["out_mask"][1, 7]) is True
    assert bool(out["out_mask"][1, 8]) is False


def test_ctc_decoder_segments_with_timestamps_and_blank_separation():
    vocab = SignVocabulary(["CHEST", "PAIN"])
    # IDs: <BLANK>=0, <UNK>=1, CHEST=2, PAIN=3
    # Frames: [CHEST, CHEST, BLANK, CHEST, PAIN, PAIN]
    logits = np.full((6, 4), -10.0, dtype=np.float32)
    logits[0, 2] = 6.0
    logits[1, 2] = 6.0
    logits[2, BLANK_ID] = 6.0
    logits[3, 2] = 6.0
    logits[4, 3] = 6.0
    logits[5, 3] = 6.0
    ts = np.arange(12, dtype=np.int32) * 40  # 2x subsampled

    tokens, conf = decode_ctc_with_timestamps(
        logits, ts, vocab, temporal_subsample=2, smooth_kernel=1
    )
    assert [t.gloss for t in tokens] == ["CHEST", "CHEST", "PAIN"]
    assert tokens[0].start_ms == 0
    assert tokens[0].end_ms == 120
    assert tokens[1].start_ms == 240
    assert tokens[2].start_ms == 320
    assert 0.8 <= conf <= 1.0


def test_isolated_and_continuous_metrics():
    logits = np.array([[5.0, 1.0, 0.0], [0.0, 1.0, 5.0], [1.0, 4.0, 3.0]], dtype=np.float32)
    iso = compute_isolated_metrics([0, 2, 2], logits, num_classes=3)
    assert iso["top1_accuracy"] == round(2 / 3, 4)
    assert iso["top3_accuracy"] == 1.0

    ger = compute_gloss_error_rate(
        [["I", "CHEST", "PAIN"], ["FEVER", "NO"]],
        [["I", "STOMACH", "PAIN"], ["FEVER"]],
    )
    assert ger["substitutions"] == 1
    assert ger["deletions"] == 1
    assert ger["ger"] == round(2 / 5, 4)


def test_end_to_end_synthetic_training_checkpoint_and_ws_inference(tmp_path):
    # Create synthetic .npz files on disk in tmp_path (never fake real dataset numbers)
    vocab = SignVocabulary(["CHEST", "PAIN", "FEVER"])
    npz_dir = tmp_path / "npz"
    samples: list[LandmarkSample] = []

    for idx, (offset, glosses) in enumerate(
        [
            (0.0, ["CHEST", "PAIN"]),
            (0.02, ["CHEST", "PAIN"]),
            (0.25, ["FEVER"]),
            (0.27, ["FEVER"]),
        ]
    ):
        frames = _make_synthetic_frames(24, offset=offset)
        raw = RawLandmarkSequence(
            pose=np.stack([[[p.x, p.y, p.z, p.visibility] for p in f.pose] for f in frames]).astype(np.float16),
            left_hand=np.stack([[[p.x, p.y, p.z] for p in f.left_hand] for f in frames]).astype(np.float16),
            right_hand=np.stack([[[p.x, p.y, p.z] for p in f.right_hand] for f in frames]).astype(np.float16),
            face_nonmanual=np.stack([[[p.x, p.y, p.z] for p in f.face] for f in frames]).astype(np.float16),
            valid_mask=np.ones((24, 4), dtype=bool),
            timestamps_ms=np.array([f.timestamp_ms for f in frames], dtype=np.int32),
        )
        p = npz_dir / f"s_{idx}.npz"
        raw.save_npz(p)
        samples.append(LandmarkSample(sample_id=f"s_{idx}", npz_path=p, gloss_sequence=glosses))

    train_loader = DataLoader(NPZLandmarkDataset(samples, vocab), batch_size=2, shuffle=True, collate_fn=collate_sequence_batch)
    val_loader = DataLoader(NPZLandmarkDataset(samples, vocab), batch_size=2, shuffle=False, collate_fn=collate_sequence_batch)

    mcfg = ModelConfig(arch="transformer", num_classes=vocab.num_classes, d_model=64, nhead=4, num_layers=2, dim_feedforward=128)
    tcfg = TrainConfig(task="ctc", epochs=4, batch_size=2, patience=3, use_amp=False, device="cpu")
    ckpt_dir = tmp_path / "ckpts"

    summary = train_model(mcfg, tcfg, vocab, train_loader, val_loader, ckpt_dir)
    assert Path(summary["best_checkpoint"]).is_file()
    assert (ckpt_dir / "last.pt").is_file()

    # Load into SignRecognitionEngine & verify buffered inference + FastAPI readiness
    engine = SignRecognitionEngine(ckpt_dir, device="cpu")
    engine.load_checkpoint(ckpt_dir / "best.pt")
    assert engine.is_model_loaded is True

    engine.start_session("test-sess")
    for fr in _make_synthetic_frames(16, offset=0.0):
        engine.push_frame("test-sess", fr)
    tokens, conf = engine.recognize_buffered("test-sess")
    assert isinstance(tokens, list)
    assert conf is not None

    # Verify AppContainer auto-loads best.pt when present in checkpoints_dir
    app = create_app(Settings(env="test", auth_mode="disabled", checkpoints_dir=ckpt_dir, log_level="WARNING"))
    with TestClient(app) as client:
        readiness = client.get("/api/v1/ai/readiness").json()
        comps = {c["name"]: c for c in readiness["components"]}
        assert comps["sign_recognition"]["status"] == "ready"

        with client.websocket_connect("/api/v1/ai/ws/sign-recognition?session_id=s-live") as ws:
            ack = ws.receive_json()
            assert ack["model_ready"] is True
            for fr in _make_synthetic_frames(12, offset=0.0):
                ws.send_json({"type": "landmark_frame", "frame": fr.model_dump(mode="json")})
                _ = ws.receive_json()
            ws.send_json({"type": "end_of_utterance"})
            res = ws.receive_json()
            assert res["model_ready"] is True
            assert res["type"] in {"final_translation", "clarification_required"}
