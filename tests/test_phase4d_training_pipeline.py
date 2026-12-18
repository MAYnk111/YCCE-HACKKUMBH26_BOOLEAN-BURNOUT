"""Tests for Phase 4D ISL-CSLTR audit/splitting, CTC feature validation, and isolated resume training."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import cv2
import numpy as np
import pytest
from torch.utils.data import DataLoader

from cedalion.ml.dataset import LandmarkSample, NPZLandmarkDataset, collate_sequence_batch
from cedalion.ml.decoder import decode_ctc_with_timestamps
from cedalion.ml.metrics import compute_ctc_per_gloss_metrics, compute_gloss_error_rate
from cedalion.ml.models import ModelConfig
from cedalion.ml.phase4d_prep import audit_and_split_isl_csltr, validate_ctc_feature_manifest
from cedalion.ml.trainer import TrainConfig, load_model_checkpoint, train_model
from cedalion.ml.vocabulary import SignVocabulary
from cedalion.vision.features import RawLandmarkSequence


def _write_tiny_avi(path: Path, frames: int = 12) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fourcc = cv2.VideoWriter_fourcc(*"MJPG")
    writer = cv2.VideoWriter(str(path), fourcc, 15.0, (64, 48))
    assert writer.isOpened()
    for i in range(frames):
        img = np.full((48, 64, 3), fill_value=(i * 15) % 255, dtype=np.uint8)
        writer.write(img)
    writer.release()


def _write_synthetic_npz(path: Path, num_frames: int, seed_offset: float) -> None:
    rng = np.random.default_rng(int(abs(seed_offset) * 100) + 7)
    pose = np.zeros((num_frames, 33, 4), dtype=np.float32)
    pose[:, 11, :3] = [-0.2, 0.0, 0.0]
    pose[:, 12, :3] = [0.2, 0.0, 0.0]
    pose[:, :, 3] = 1.0
    pose[:, 13:17, :3] = 0.05 * seed_offset
    left = rng.normal(0.05 * seed_offset, 0.01, size=(num_frames, 21, 3)).astype(np.float32)
    right = rng.normal(-0.05 * seed_offset, 0.01, size=(num_frames, 21, 3)).astype(np.float32)
    face = np.zeros((num_frames, 40, 3), dtype=np.float32)
    RawLandmarkSequence(
        pose=pose,
        left_hand=left,
        right_hand=right,
        face_nonmanual=face,
        valid_mask=np.ones((num_frames, 4), dtype=bool),
        timestamps_ms=np.arange(num_frames, dtype=np.int32) * 40,
    ).save_npz(path)


def test_audit_and_split_isl_csltr_signer_independent_and_held_out_guard(tmp_path: Path) -> None:
    raw = tmp_path / "raw"
    raw.mkdir()

    # 4 distinct signers, 1 sentence per signer + 1 duplicate video + 1 corrupt file + word images
    rows = []
    for s_idx, signer in enumerate(["Signer_1", "Signer_2", "Signer_3", "Signer_4"]):
        vp = raw / "Sentences" / signer / f"clip_{s_idx}.avi"
        _write_tiny_avi(vp, frames=10 + s_idx)
        rows.append([vp.name, signer, "I need water", "NEED WATER"])

    # Corrupt file
    corrupt = raw / "Sentences" / "Signer_1" / "broken.avi"
    corrupt.write_bytes(b"not_a_real_video_stream")
    rows.append([corrupt.name, "Signer_1", "I need water", "NEED WATER"])

    # Word image directory
    img_path = raw / "Words" / "WATER" / "w1.png"
    img_path.parent.mkdir(parents=True)
    img_path.write_bytes(b"\x89PNG\r\n\x1a\n")

    with (raw / "annotations.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["filename", "signer", "sentence", "gloss"])
        w.writerows(rows)

    audit = audit_and_split_isl_csltr(
        raw,
        held_out_include_paths={"Electronics/56. Laptop/MVI_5400.MOV"},
    )
    assert audit["usable_video_count"] == 4
    assert audit["corrupt_or_missing_count"] == 1
    assert audit["word_images"]["word_image_count"] == 1
    assert audit["annotations"]["has_word_timestamps"] is False
    assert audit["split_status"] == "ready"
    assert set(audit["split_counts"].keys()) <= {"train", "val", "test"}

    # Strict signer-independence across train / val / test
    s_train = set(audit["split_signers"].get("train", []))
    s_val = set(audit["split_signers"].get("val", []))
    s_test = set(audit["split_signers"].get("test", []))
    assert s_train & s_test == set()
    assert s_train & s_val == set()
    assert s_val & s_test == set()
    assert len(s_test) >= 1


def test_validate_ctc_feature_manifest_catches_bad_length_and_nan(tmp_path: Path) -> None:
    good_npz = tmp_path / "good.npz"
    short_npz = tmp_path / "short.npz"
    nan_npz = tmp_path / "nan.npz"

    _write_synthetic_npz(good_npz, num_frames=20, seed_offset=1.0)
    _write_synthetic_npz(short_npz, num_frames=4, seed_offset=2.0)  # floor((4+1)/2)=2 < 3 target glosses
    _write_synthetic_npz(nan_npz, num_frames=16, seed_offset=3.0)
    # Inject NaN cleanly
    with np.load(nan_npz) as z:
        d = {k: z[k] for k in z.files}
    d["left_hand"][0, 0, 0] = np.nan
    np.savez_compressed(nan_npz, **d)

    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "vocab": ["FEVER", "PAIN", "HELP"],
                "samples": [
                    {"sample_id": "g1", "split": "train", "signer_id": "S1", "npz_path": str(good_npz), "gloss_sequence": ["FEVER", "PAIN"]},
                    {"sample_id": "s1", "split": "train", "signer_id": "S1", "npz_path": str(short_npz), "gloss_sequence": ["FEVER", "PAIN", "HELP"]},
                    {"sample_id": "n1", "split": "val", "signer_id": "S2", "npz_path": str(nan_npz), "gloss_sequence": ["HELP"]},
                ],
            }
        ),
        encoding="utf-8",
    )

    rep = validate_ctc_feature_manifest(manifest, subsample=2)
    assert rep["passed"] is False
    errs = {item["sample_id"]: item["error"] for item in rep["issues"]}
    assert "ctc_length_too_short" in errs["s1"]
    assert errs["n1"] == "non_finite_features"


def test_phase4d_overfit_sanity_resume_and_vram_guard(tmp_path: Path) -> None:
    npz_a = tmp_path / "a.npz"
    npz_b = tmp_path / "b.npz"
    _write_synthetic_npz(npz_a, num_frames=24, seed_offset=2.0)
    _write_synthetic_npz(npz_b, num_frames=24, seed_offset=-2.0)

    vocab = SignVocabulary(tokens=["FEVER", "PAIN"])
    samples = [
        LandmarkSample("s1", npz_a, ["FEVER"]),
        LandmarkSample("s2", npz_b, ["PAIN"]),
    ]
    ds = NPZLandmarkDataset(samples, vocab)
    loader = DataLoader(ds, batch_size=2, shuffle=False, collate_fn=collate_sequence_batch)

    mcfg = ModelConfig(arch="transformer", num_classes=vocab.num_classes, d_model=64, nhead=4, num_layers=1, dim_feedforward=128)
    ckpt_dir = tmp_path / "exp_phase4d"

    # Train 3 epochs with periodic checkpoint + impossibly high VRAM guard to test CPU fallback safety
    res1 = train_model(
        mcfg,
        TrainConfig(
            task="ctc",
            epochs=3,
            batch_size=2,
            learning_rate=5e-3,
            use_amp=False,
            device="cuda",
            save_every_epochs=2,
            min_free_vram_mb=999999,
            allow_cpu_fallback_on_low_vram=True,
        ),
        vocab,
        loader,
        loader,
        ckpt_dir,
    )
    assert (ckpt_dir / "epoch_2.pt").is_file()
    assert (ckpt_dir / "last.pt").is_file()
    assert (ckpt_dir / "experiment_config.json").is_file()
    assert len(res1["history"]) == 3

    # Resume from epoch 3 through epoch 8 and confirm overfit loss decreases cleanly
    res2 = train_model(
        mcfg,
        TrainConfig(
            task="ctc",
            epochs=8,
            batch_size=2,
            learning_rate=5e-3,
            use_amp=False,
            device="cpu",
            save_every_epochs=4,
        ),
        vocab,
        loader,
        loader,
        ckpt_dir,
        resume_from=ckpt_dir / "last.pt",
    )
    assert len(res2["history"]) == 8
    assert res2["history"][-1]["train_loss"] < res2["history"][0]["train_loss"]
    assert (ckpt_dir / "epoch_8.pt").is_file()

    # Load best checkpoint and verify greedy CTC decoding + GER computation
    model, _, loaded_vocab, payload = load_model_checkpoint(ckpt_dir / "best.pt", device="cpu")
    assert payload["epoch"] >= 1
    batch = next(iter(loader))
    outs = model(batch["features"], batch["lengths"])
    logits_np = outs["ctc_logits"].detach().numpy()
    tokens, _ = decode_ctc_with_timestamps(logits_np[0], batch["timestamps_ms"][0], loaded_vocab, temporal_subsample=2)
    ger = compute_gloss_error_rate([["FEVER"]], [[t.gloss for t in tokens]])
    assert "ger" in ger and "exact_match" in ger and "sequence_error_rate" in ger


def test_long_sequence_untruncated_and_per_gloss_metrics(tmp_path: Path) -> None:
    long_npz = tmp_path / "long_1500.npz"
    _write_synthetic_npz(long_npz, num_frames=360, seed_offset=1.0)
    vocab = SignVocabulary(["I", "NO", "LIKE"])
    ds_no_trunc = NPZLandmarkDataset(
        [LandmarkSample("long", long_npz, ["I", "NO", "LIKE"])],
        vocab,
        max_frames=None,
    )
    item = ds_no_trunc[0]
    assert len(item["features"]) == 360

    per_gloss = compute_ctc_per_gloss_metrics(
        [["I", "NO", "LIKE"], ["I", "LIKE"]],
        [["I", "NO"], ["I", "FEVER", "LIKE"]],
    )
    assert per_gloss["per_gloss"]["I"]["matched"] == 2
    assert per_gloss["per_gloss"]["I"]["precision"] == 1.0
    assert per_gloss["per_gloss"]["LIKE"]["deletions"] == 1


def test_safe_landmark_augmentation_and_bigru_val_ger_selection(tmp_path: Path) -> None:
    npz_path = tmp_path / "aug_clip.npz"
    _write_synthetic_npz(npz_path, num_frames=16, seed_offset=1.5)
    # Mark left hand invalid so augmentation must keep left_hand channels zeroed
    with np.load(npz_path) as z:
        d = {k: z[k] for k in z.files}
    d["valid_mask"][:, 1] = False
    np.savez_compressed(npz_path, **d)
    orig_bytes = npz_path.read_bytes()

    vocab = SignVocabulary(["FEVER", "PAIN", "HELP"])
    samples = [LandmarkSample("aug", npz_path, ["FEVER", "PAIN", "HELP"])]
    ds_aug = NPZLandmarkDataset(
        samples,
        vocab,
        max_frames=None,
        augment=True,
        jitter_prob=1.0,
        jitter_sigma=0.01,
        speed_min=0.9,
        speed_max=1.1,
        temporal_subsample=2,
        augment_seed=7,
    )
    item = ds_aug[0]
    feats = item["features"]
    assert np.isfinite(feats).all()
    assert feats.shape[1] == 654
    # Must remain CTC-feasible under 2x subsampling for 3 target glosses (floor((T+1)/2) >= 3)
    assert (len(feats) + 1) // 2 >= 3
    # Invalid left hand (dims 75:138 static and 333+75:333+138 vel) must remain zeroed
    assert np.allclose(feats[:, 75:138], 0.0)
    assert np.allclose(feats[:, 333 + 75 : 333 + 138], 0.0)
    # Cached NPZ file must never be altered
    assert npz_path.read_bytes() == orig_bytes

    loader = DataLoader(ds_aug, batch_size=1, shuffle=False, collate_fn=collate_sequence_batch)
    val_loader = DataLoader(
        NPZLandmarkDataset(samples, vocab, max_frames=None, augment=False),
        batch_size=1,
        shuffle=False,
        collate_fn=collate_sequence_batch,
    )
    res = train_model(
        ModelConfig(arch="bigru", num_classes=vocab.num_classes, d_model=64, nhead=4, num_layers=2, dim_feedforward=128),
        TrainConfig(
            task="ctc",
            epochs=2,
            batch_size=1,
            learning_rate=1e-3,
            use_amp=False,
            device="cpu",
            early_stop_metric="val_ger",
            eval_smooth_kernel=1,
            eval_min_segment_confidence=0.0,
        ),
        vocab,
        loader,
        val_loader,
        tmp_path / "exp_bigru",
    )
    assert res["early_stop_metric"] == "val_ger"
    assert res["best_epoch"] in {1, 2}
    assert (tmp_path / "exp_bigru" / "best.pt").is_file()
