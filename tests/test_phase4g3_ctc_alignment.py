"""Deterministic synthetic CTC alignment verification tests for Phase 4G.3."""

from __future__ import annotations

import numpy as np
import pytest
import torch
import torch.nn as nn
from torch.utils.data import DataLoader, Dataset

from cedalion.ml.dataset import collate_sequence_batch
from cedalion.ml.decoder import decode_ctc_with_timestamps
from cedalion.ml.models import ModelConfig, build_model
from cedalion.ml.vocabulary import BLANK_ID, SignVocabulary
from cedalion.vision.constants import UNIFIED_FEAT_DIM


class _SyntheticLocalizedCTCDataset(Dataset):
    """Generates variable-length sequences where distinct sign prototypes sit in interior windows."""

    def __init__(self, n_samples: int, vocab: SignVocabulary, *, seed: int = 123) -> None:
        rng = np.random.default_rng(seed)
        self.vocab = vocab
        # Orthogonal unit prototypes in static spatial subspace for tokens 2..vocab-1
        self.protos: dict[str, np.ndarray] = {}
        tokens = [vocab.id_to_token(i) for i in range(2, vocab.num_classes)]
        for k, tok in enumerate(tokens):
            vec = np.zeros(UNIFIED_FEAT_DIM, dtype=np.float32)
            # Distinct contiguous block of dims + velocity signature
            start = (k * 24) % 240
            vec[start : start + 16] = 2.0
            vec[333 + start : 333 + start + 16] = 1.0
            self.protos[tok] = vec

        self.items: list[dict[str, object]] = []
        for idx in range(n_samples):
            seq_len = int(rng.integers(56, 84))  # variable length so padding happens in batches
            chosen = list(rng.choice(tokens, size=3, replace=True))
            # Place 3 signs cleanly inside interior windows (away from t=0 and t=T-1)
            feats = rng.normal(0.0, 0.05, size=(seq_len, UNIFIED_FEAT_DIM)).astype(np.float32)
            # Mimic real build_temporal_features t=0 zero velocity
            feats[0, 333:] = 0.0

            centers = [int(seq_len * 0.25), int(seq_len * 0.50), int(seq_len * 0.75)]
            win_half = 4
            expected_windows: list[tuple[int, int]] = []
            for tok, c in zip(chosen, centers):
                lo, hi = max(4, c - win_half), min(seq_len - 4, c + win_half)
                feats[lo:hi] += self.protos[tok]
                expected_windows.append((lo // 2, (hi + 1) // 2))

            self.items.append(
                {
                    "sample_id": f"syn_{idx}",
                    "features": feats,
                    "target_ids": vocab.encode(chosen),
                    "gloss_sequence": chosen,
                    "timestamps_ms": np.arange(seq_len, dtype=np.int32) * 40,
                    "expected_windows": expected_windows,
                }
            )

    def __len__(self) -> int:
        return len(self.items)

    def __getitem__(self, idx: int) -> dict[str, object]:
        return self.items[idx]


@pytest.mark.parametrize("arch", ["transformer", "bigru"])
def test_synthetic_ctc_learns_interior_alignments_and_gradients(arch: str) -> None:
    """Verify loss, gradients, greedy decoding, and interior temporal alignment on synthetic data."""
    torch.manual_seed(7)
    vocab = SignVocabulary(["ALPHA", "BETA", "GAMMA", "DELTA", "EPSILON"])
    train_ds = _SyntheticLocalizedCTCDataset(48, vocab, seed=101)
    eval_ds = _SyntheticLocalizedCTCDataset(12, vocab, seed=202)

    loader = DataLoader(train_ds, batch_size=8, shuffle=True, collate_fn=collate_sequence_batch)
    cfg = ModelConfig(
        arch=arch,
        input_dim=UNIFIED_FEAT_DIM,
        num_classes=vocab.num_classes,
        d_model=64,
        nhead=4,
        num_layers=2,
        dim_feedforward=128,
        dropout=0.0,
        temporal_subsample=2,
    )
    model = build_model(cfg)
    optimizer = torch.optim.AdamW(model.parameters(), lr=3e-3)
    ctc_fn = nn.CTCLoss(blank=BLANK_ID, zero_infinity=True)

    initial_loss = None
    final_loss = None
    grad_norms_nonzero = False

    model.train()
    for epoch in range(25):
        ep_loss = 0.0
        steps = 0
        for batch in loader:
            optimizer.zero_grad()
            out = model(batch["features"], batch["lengths"])
            log_probs = torch.log_softmax(out["ctc_logits"], dim=-1).transpose(0, 1)
            loss = ctc_fn(log_probs, batch["flat_targets"], out["out_lengths"], batch["target_lengths"])
            loss.backward()
            if epoch == 0 and steps == 0:
                grad_norms_nonzero = all(
                    p.grad is not None and torch.isfinite(p.grad).all() and float(p.grad.abs().sum()) > 0.0
                    for n, p in model.named_parameters()
                    if "isolated_head" not in n and "pool_attn" not in n
                )
            optimizer.step()
            ep_loss += float(loss.item())
            steps += 1
        mean_l = ep_loss / steps
        if initial_loss is None:
            initial_loss = mean_l
        final_loss = mean_l

    assert grad_norms_nonzero, f"{arch} had zero/non-finite CTC gradients"
    assert initial_loss is not None and final_loss is not None and final_loss < initial_loss * 0.25

    # Verify held-out exact sequence decoding and INTERIOR temporal alignment (not collapsed to t=0/t=T-1)
    model.eval()
    exact_matches = 0
    interior_spikes = 0
    boundary_spikes = 0
    with torch.no_grad():
        for idx in range(len(eval_ds)):
            item = eval_ds[idx]
            b = collate_sequence_batch([item])
            out = model(b["features"], b["lengths"])
            ol = int(out["out_lengths"][0].item())
            logits_np = out["ctc_logits"][0, :ol].numpy()
            pred_ids = np.argmax(logits_np, axis=-1)
            for t in np.flatnonzero(pred_ids != BLANK_ID):
                if t <= 1 or t >= ol - 2:
                    boundary_spikes += 1
                else:
                    interior_spikes += 1
            toks, _ = decode_ctc_with_timestamps(
                logits_np, item["timestamps_ms"], vocab, temporal_subsample=2, smooth_kernel=1, min_segment_confidence=0.0
            )
            if [t.gloss for t in toks] == item["gloss_sequence"]:
                exact_matches += 1

    assert exact_matches >= 10, f"{arch} failed localized synthetic CTC ({exact_matches}/12)"
    assert interior_spikes > boundary_spikes, (
        f"{arch} collapsed to boundaries on localized synthetic data "
        f"(interior={interior_spikes}, boundary={boundary_spikes})"
    )
