"""Memory-safe PyTorch Datasets and collators for Phase 3 .npz landmark sequences."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import torch
from torch.utils.data import Dataset

from cedalion.ml.vocabulary import SignVocabulary
from cedalion.vision.features import (
    RawLandmarkSequence,
    build_temporal_features,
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
    ) -> None:
        self.samples = samples
        self.vocab = vocab
        self.include_velocity = include_velocity
        self.max_frames = max_frames if (max_frames is None or max_frames > 0) else None

    def __len__(self) -> int:
        return len(self.samples)

    def __getitem__(self, idx: int) -> dict[str, object]:
        sample = self.samples[idx]
        raw = RawLandmarkSequence.load_npz(sample.npz_path)
        feats, _ = build_temporal_features(raw, include_velocity=self.include_velocity)
        if self.max_frames is not None and len(feats) > self.max_frames:
            feats = feats[: self.max_frames]
        target_ids = self.vocab.encode(sample.gloss_sequence)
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
