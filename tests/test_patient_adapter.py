"""Tests for isolated per-patient CTC head adaptation and fallback."""

from __future__ import annotations

from pathlib import Path

import torch

from cedalion.ml.models import CedalionCTCTransformer, ModelConfig
from cedalion.ml.patient_adapter import PatientAdapterManager


def test_patient_adapter_isolation_and_reset(tmp_path: Path):
    cfg = ModelConfig(arch="transformer", input_dim=654, num_classes=10, d_model=64, nhead=4, num_layers=2, dim_feedforward=128)
    model = CedalionCTCTransformer(cfg)
    mgr = PatientAdapterManager(tmp_path / "patients")

    feats = [torch.randn(20, 654)]
    targets = [torch.tensor([2, 3], dtype=torch.long)]

    res = mgr.adapt_patient_head(model, "patient_a", feats, targets, epochs=2, device="cpu")
    assert res.patient_id == "patient_a"
    assert mgr.has_adapter("patient_a") is True
    assert mgr.has_adapter("patient_b") is False

    # Patient B falls back to general model
    assert mgr.apply_adapter(model, "patient_b", device="cpu") is False
    # Patient A loads its isolated adapter
    assert mgr.apply_adapter(model, "patient_a", device="cpu") is True

    # Reset restores fallback
    assert mgr.reset_profile("patient_a") is True
    assert mgr.has_adapter("patient_a") is False
