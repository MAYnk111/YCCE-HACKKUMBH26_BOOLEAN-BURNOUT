"""Parameter-efficient, isolated per-patient adaptation for CedalionCTCTransformer."""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass
from pathlib import Path

import torch
import torch.nn as nn

from cedalion.ml.models import CedalionCTCTransformer
from cedalion.ml.vocabulary import BLANK_ID


@dataclass(frozen=True)
class PatientAdaptationResult:
    patient_id: str
    num_calibration_clips: int
    epochs: int
    final_loss: float
    adapter_path: Path


class PatientAdapterManager:
    """Manages isolated per-patient CTC head adapters with general-model fallback."""

    def __init__(self, profiles_root: Path) -> None:
        self.profiles_root = profiles_root
        self.profiles_root.mkdir(parents=True, exist_ok=True)

    def _patient_dir(self, patient_id: str) -> Path:
        safe_id = "".join(c for c in patient_id if c.isalnum() or c in ("-", "_"))
        if not safe_id:
            raise ValueError("Invalid patient_id.")
        return self.profiles_root / safe_id

    def adapter_path(self, patient_id: str) -> Path:
        return self._patient_dir(patient_id) / "ctc_head_adapter.pt"

    def has_adapter(self, patient_id: str) -> bool:
        return self.adapter_path(patient_id).is_file()

    def reset_profile(self, patient_id: str) -> bool:
        """Delete a patient's adaptation profile, restoring general-model fallback."""
        pdir = self._patient_dir(patient_id)
        if pdir.exists():
            shutil.rmtree(pdir)
            return True
        return False

    def adapt_patient_head(
        self,
        model: CedalionCTCTransformer,
        patient_id: str,
        calibration_features: list[torch.Tensor],
        calibration_targets: list[torch.Tensor],
        *,
        epochs: int = 5,
        lr: float = 1e-3,
        device: str = "cpu",
    ) -> PatientAdaptationResult:
        """Freeze shared encoder and fine-tune only ctc_head on verified calibration clips."""
        if not calibration_features or len(calibration_features) != len(calibration_targets):
            raise ValueError("Calibration features and targets must be non-empty and aligned.")

        model = model.to(device)
        for param in model.parameters():
            param.requires_grad = False
        for param in model.ctc_head.parameters():
            param.requires_grad = True

        optimizer = torch.optim.AdamW(model.ctc_head.parameters(), lr=lr, weight_decay=1e-4)
        ctc_loss_fn = nn.CTCLoss(blank=BLANK_ID, zero_infinity=True)

        model.train()
        final_loss = 0.0
        for _ in range(epochs):
            ep_loss = 0.0
            for feats, tgt in zip(calibration_features, calibration_targets):
                x = feats.unsqueeze(0).to(device)
                x_len = torch.tensor([feats.shape[0]], dtype=torch.long, device=device)
                t_len = torch.tensor([tgt.shape[0]], dtype=torch.long, device=device)
                optimizer.zero_grad()
                out = model(x, x_len)
                log_probs = torch.log_softmax(out["ctc_logits"], dim=-1).transpose(0, 1)
                loss = ctc_loss_fn(log_probs, tgt.to(device), out["out_lengths"], t_len)
                loss.backward()
                nn.utils.clip_grad_norm_(model.ctc_head.parameters(), 1.0)
                optimizer.step()
                ep_loss += float(loss.item())
            final_loss = ep_loss / len(calibration_features)

        pdir = self._patient_dir(patient_id)
        pdir.mkdir(parents=True, exist_ok=True)
        apath = self.adapter_path(patient_id)
        torch.save({"ctc_head_state_dict": model.ctc_head.state_dict()}, apath)
        (pdir / "metadata.json").write_text(
            json.dumps(
                {
                    "patient_id": patient_id,
                    "num_calibration_clips": len(calibration_features),
                    "epochs": epochs,
                    "final_loss": round(final_loss, 4),
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        return PatientAdaptationResult(
            patient_id=patient_id,
            num_calibration_clips=len(calibration_features),
            epochs=epochs,
            final_loss=round(final_loss, 4),
            adapter_path=apath,
        )

    def apply_adapter(self, model: CedalionCTCTransformer, patient_id: str, device: str = "cpu") -> bool:
        """Load patient-specific ctc_head weights if present; otherwise keep general model."""
        apath = self.adapter_path(patient_id)
        if not apath.is_file():
            return False
        ckpt = torch.load(apath, map_location=device, weights_only=True)
        model.ctc_head.load_state_dict(ckpt["ctc_head_state_dict"])
        return True
