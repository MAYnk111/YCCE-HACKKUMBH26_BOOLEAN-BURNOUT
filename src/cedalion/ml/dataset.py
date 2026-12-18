"""Memory-safe PyTorch Datasets and collators for Phase 3 .npz landmark sequences."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import torch
from torch.utils.data import Dataset

from cedalion.ml.vocabulary import SignVocabulary
from cedalion.vision.constants import DEFAULT_TARGET_FPS, SPATIAL_FEAT_DIM, STATIC_FEAT_DIM
from cedalion.vision.features import (
    RawLandmarkSequence,
    build_temporal_features,
    compute_spatial_velocity,
    pad_and_mask_batch,
)


@dataclass(frozen=True)
class LandmarkSample:
    sample_id: str
    npz_path: Path
    gloss_sequence: list[str]


class NPZLandmarkDataset(Dataset):
    """Streams one compressed .npz landmark file per sample on demand (low RAM footprint)."""

    def __init__(
        self,
        samples: list[LandmarkSample],
        vocab: SignVocabulary,
        *,
        include_velocity: bool = True,
        max_frames: int | None = 300,
        augment: bool = False,
        jitter_prob: float = 0.5,
        jitter_sigma: float = 0.01,
        speed_min: float = 0.9,
        speed_max: float = 1.1,
        temporal_subsample: int = 2,
        augment_seed: int = 42,
    ) -> None:
        self.samples = samples
        self.vocab = vocab
        self.include_velocity = include_velocity
        self.max_frames = max_frames if (max_frames is None or max_frames > 0) else None
        self.augment = augment
        self.jitter_prob = float(jitter_prob)
        self.jitter_sigma = float(jitter_sigma)
        self.speed_min = float(speed_min)
        self.speed_max = float(speed_max)
        self.temporal_subsample = max(1, int(temporal_subsample))
        self._rng = np.random.default_rng(augment_seed)

    def __len__(self) -> int:
        return len(self.samples)

    def __getitem__(self, idx: int) -> dict[str, object]:
        sample = self.samples[idx]
        raw = RawLandmarkSequence.load_npz(sample.npz_path)
        target_ids = self.vocab.encode(sample.gloss_sequence)

        if self.augment and len(raw.timestamps_ms) > 1 and self.speed_min <= self.speed_max:
            speed = float(self._rng.uniform(self.speed_min, self.speed_max))
            t_orig = len(raw.timestamps_ms)
            min_ctc_frames = max(
                2,
                (2 * len(target_ids) - 1) if self.temporal_subsample == 2 else len(target_ids),
            )
            new_t = max(min_ctc_frames, int(round(t_orig / speed)))
            if self.max_frames is not None:
                new_t = min(self.max_frames, new_t)
            if new_t != t_orig:
                res_idx = np.linspace(0, t_orig - 1, num=new_t).round().astype(np.int64)
                raw = RawLandmarkSequence(
                    pose=raw.pose[res_idx],
                    left_hand=raw.left_hand[res_idx],
                    right_hand=raw.right_hand[res_idx],
                    face_nonmanual=raw.face_nonmanual[res_idx],
                    valid_mask=raw.valid_mask[res_idx],
                    timestamps_ms=np.round(
                        np.arange(new_t, dtype=np.float64) * (1000.0 / DEFAULT_TARGET_FPS)
                    ).astype(np.int32),
                )
            feats, valid = build_temporal_features(raw, include_velocity=self.include_velocity, target_fps=None)
        else:
            feats, valid = build_temporal_features(raw, include_velocity=self.include_velocity)

        if self.augment and self.jitter_sigma > 0.0 and self._rng.random() < self.jitter_prob and len(feats) > 0:
            feats = feats.copy()
            spatial = feats[:, :SPATIAL_FEAT_DIM]
            noise = self._rng.normal(0.0, self.jitter_sigma, size=spatial.shape).astype(np.float32)
            # Zero jitter on missing/invalid landmark streams so occluded hands stay zeroed.
            noise[:, :75] *= valid[:, 0:1]
            noise[:, 75:138] *= valid[:, 1:2]
            noise[:, 138:201] *= valid[:, 2:3]
            noise[:, 201:321] *= valid[:, 3:4]
            spatial += noise
            if self.include_velocity:
                feats[:, STATIC_FEAT_DIM:] = compute_spatial_velocity(spatial, valid)

        if self.max_frames is not None and len(feats) > self.max_frames:
            feats = feats[: self.max_frames]
        return {
            "sample_id": sample.sample_id,
            "features": feats,
            "target_ids": target_ids,
            "gloss_sequence": sample.gloss_sequence,
            "timestamps_ms": raw.timestamps_ms[: len(feats)],
        }


def collate_sequence_batch(batch: list[dict[str, object]]) -> dict[str, object]:
    """Collate variable-length feature sequences for both isolated and CTC training."""
    feats_list = [item["features"] for item in batch]  # type: ignore[misc]
    padded, attn_mask, lengths = pad_and_mask_batch(feats_list)

    target_seqs: list[list[int]] = [item["target_ids"] for item in batch]  # type: ignore[misc]
    target_lengths = torch.tensor([len(t) for t in target_seqs], dtype=torch.long)
    flat_targets = torch.tensor([tid for seq in target_seqs for tid in seq], dtype=torch.long)
    isolated_targets = torch.tensor([seq[0] if seq else 1 for seq in target_seqs], dtype=torch.long)

    return {
        "sample_ids": [item["sample_id"] for item in batch],
        "features": torch.from_numpy(padded),
        "attention_mask": torch.from_numpy(attn_mask),
        "lengths": torch.from_numpy(lengths),
        "flat_targets": flat_targets,
        "target_lengths": target_lengths,
        "isolated_targets": isolated_targets,
        "gloss_sequences": [item["gloss_sequence"] for item in batch],
        "timestamps_ms": [item["timestamps_ms"] for item in batch],
    }
