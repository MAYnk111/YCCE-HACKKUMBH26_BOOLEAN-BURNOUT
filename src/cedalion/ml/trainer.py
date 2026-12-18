"""Training loop, validation, early stopping, and checkpoint persistence."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import json
import math
from pathlib import Path
from typing import Literal

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from torch.utils.data import DataLoader

from cedalion.ml.decoder import decode_ctc_with_timestamps
from cedalion.ml.metrics import compute_gloss_error_rate, compute_isolated_metrics
from cedalion.ml.models import ModelConfig, build_model
from cedalion.ml.vocabulary import BLANK_ID, SignVocabulary


@dataclass
class TrainConfig:
    task: Literal["isolated", "ctc"] = "ctc"
    epochs: int = 30
    batch_size: int = 16
    learning_rate: float = 3e-4
    weight_decay: float = 1e-4
    patience: int = 7
    min_delta: float = 1e-4
    grad_clip: float = 1.0
    grad_accum_steps: int = 1
    use_amp: bool = True
    seed: int = 42
    device: str = "cuda"
    save_every_epochs: int = 0
    min_free_vram_mb: int = 0
    allow_cpu_fallback_on_low_vram: bool = True


def query_cuda_vram_mb() -> dict[str, float]:
    """Inspect free/total/used GPU VRAM in MiB on device 0 without allocating tensors."""
    if not torch.cuda.is_available():
        return {"available": 0.0, "free_mb": 0.0, "total_mb": 0.0, "used_mb": 0.0}
    try:
        free_b, total_b = torch.cuda.mem_get_info(0)
        free_mb = round(free_b / (1024.0 * 1024.0), 2)
        total_mb = round(total_b / (1024.0 * 1024.0), 2)
        return {
            "available": 1.0,
            "free_mb": free_mb,
            "total_mb": total_mb,
            "used_mb": round(total_mb - free_mb, 2),
        }
    except Exception:  # noqa: BLE001
        return {"available": 0.0, "free_mb": 0.0, "total_mb": 0.0, "used_mb": 0.0}


class EarlyStopping:
    """Stop training when monitored validation loss fails to improve."""

    def __init__(self, patience: int = 7, min_delta: float = 1e-4) -> None:
        self.patience = patience
        self.min_delta = min_delta
        self.best_loss: float | None = None
        self.counter = 0
        self.should_stop = False

    def step(self, val_loss: float) -> bool:
        """Return True if this epoch achieved a new best validation loss."""
        if self.best_loss is None or val_loss < (self.best_loss - self.min_delta):
            self.best_loss = val_loss
            self.counter = 0
            return True
        self.counter += 1
        if self.counter >= self.patience:
            self.should_stop = True
        return False


def save_checkpoint(
    path: Path,
    *,
    model: nn.Module,
    model_config: ModelConfig,
    vocab: SignVocabulary,
    epoch: int,
    val_loss: float,
    metrics: dict[str, object],
    optimizer: torch.optim.Optimizer | None = None,
    scheduler: object | None = None,
    scaler: object | None = None,
    early_stop_best_loss: float | None = None,
    early_stop_counter: int = 0,
    history: list[dict[str, object]] | None = None,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload: dict[str, object] = {
        "model_state_dict": model.state_dict(),
        "model_config": model_config.to_dict(),
        "vocabulary": vocab.to_dict(),
        "epoch": epoch,
        "val_loss": val_loss,
        "metrics": metrics,
        "early_stop_best_loss": early_stop_best_loss,
        "early_stop_counter": early_stop_counter,
        "history": history or [],
    }
    if optimizer is not None:
        payload["optimizer_state_dict"] = optimizer.state_dict()
    if scheduler is not None and hasattr(scheduler, "state_dict"):
        payload["scheduler_state_dict"] = scheduler.state_dict()
    if scaler is not None and hasattr(scaler, "state_dict"):
        payload["scaler_state_dict"] = scaler.state_dict()
    torch.save(payload, path)


def load_model_checkpoint(
    path: Path,
    *,
    device: str = "cpu",
) -> tuple[nn.Module, ModelConfig, SignVocabulary, dict[str, object]]:
    payload = torch.load(path, map_location=device, weights_only=False)
    model_cfg = ModelConfig.from_dict(payload["model_config"])
    vocab = SignVocabulary.from_dict(payload["vocabulary"])
    model = build_model(model_cfg)
    model.load_state_dict(payload["model_state_dict"])
    model.to(device)
    model.eval()
    return model, model_cfg, vocab, payload


def _compute_batch_loss(
    outputs: dict[str, torch.Tensor],
    batch: dict[str, object],
    *,
    task: Literal["isolated", "ctc"],
    ctc_loss_fn: nn.CTCLoss,
    ce_loss_fn: nn.CrossEntropyLoss,
    device: torch.device,
) -> torch.Tensor:
    if task == "isolated":
        targets = batch["isolated_targets"].to(device)  # type: ignore[union-attr]
        return ce_loss_fn(outputs["isolated_logits"], targets)

    log_probs = F.log_softmax(outputs["ctc_logits"].float(), dim=-1).transpose(0, 1)  # (T, B, V)
    input_lengths = outputs["out_lengths"].cpu()
    flat_targets = batch["flat_targets"].cpu()  # type: ignore[union-attr]
    target_lengths = batch["target_lengths"].cpu()  # type: ignore[union-attr]
    return ctc_loss_fn(log_probs, flat_targets, input_lengths, target_lengths)


@torch.no_grad()
def evaluate_model(
    model: nn.Module,
    loader: DataLoader,
    vocab: SignVocabulary,
    *,
    task: Literal["isolated", "ctc"],
    temporal_subsample: int = 2,
    device: torch.device,
) -> tuple[float, dict[str, object]]:
    model.eval()
    ctc_loss_fn = nn.CTCLoss(blank=BLANK_ID, zero_infinity=True)
    ce_loss_fn = nn.CrossEntropyLoss()

    total_loss = 0.0
    steps = 0
    iso_targets: list[int] = []
    iso_logits: list[np.ndarray] = []
    ctc_refs: list[list[str]] = []
    ctc_hyps: list[list[str]] = []

    for batch in loader:
        feats = batch["features"].to(device)  # type: ignore[union-attr]
        lengths = batch["lengths"].to(device)  # type: ignore[union-attr]
        outputs = model(feats, lengths)
        loss = _compute_batch_loss(
            outputs,
            batch,
            task=task,
            ctc_loss_fn=ctc_loss_fn,
            ce_loss_fn=ce_loss_fn,
            device=device,
        )
        total_loss += float(loss.item())
        steps += 1

        if task == "isolated":
            iso_targets.extend(batch["isolated_targets"].tolist())  # type: ignore[union-attr]
            iso_logits.append(outputs["isolated_logits"].detach().cpu().numpy())
        else:
            logits_np = outputs["ctc_logits"].detach().cpu().numpy()
            out_lens = outputs["out_lengths"].detach().cpu().tolist()
            refs = batch["gloss_sequences"]  # type: ignore[assignment]
            ts_list = batch["timestamps_ms"]  # type: ignore[assignment]
            for i in range(len(refs)):
                cur_logits = logits_np[i, : out_lens[i]]
                tokens, _ = decode_ctc_with_timestamps(
                    cur_logits,
                    ts_list[i],
                    vocab,
                    temporal_subsample=temporal_subsample,
                )
                ctc_refs.append([g.upper() for g in refs[i]])
                ctc_hyps.append([t.gloss for t in tokens])

    mean_loss = total_loss / max(steps, 1)
    if task == "isolated":
        stacked = np.concatenate(iso_logits, axis=0) if iso_logits else np.zeros((0, vocab.num_classes))
        metrics = compute_isolated_metrics(iso_targets, stacked, num_classes=vocab.num_classes)
    else:
        metrics = compute_gloss_error_rate(ctc_refs, ctc_hyps)
    return round(mean_loss, 4), metrics


def train_model(
    model_config: ModelConfig,
    train_config: TrainConfig,
    vocab: SignVocabulary,
    train_loader: DataLoader,
    val_loader: DataLoader,
    checkpoint_dir: Path,
    *,
    resume_from: Path | None = None,
) -> dict[str, object]:
    """Train model with AdamW, AMP (on CUDA), VRAM isolation guard, early stopping, and resume."""
    torch.manual_seed(train_config.seed)
    np.random.seed(train_config.seed)

    vram_before = query_cuda_vram_mb()
    vram_guard_note: str | None = None
    use_cuda = train_config.device == "cuda" and torch.cuda.is_available()
    if use_cuda and train_config.min_free_vram_mb > 0 and vram_before["free_mb"] < train_config.min_free_vram_mb:
        msg = (
            f"Free VRAM {vram_before['free_mb']} MiB < required min_free_vram_mb={train_config.min_free_vram_mb} MiB; "
            "protecting live demo priority."
        )
        if not train_config.allow_cpu_fallback_on_low_vram:
            raise RuntimeError(msg)
        use_cuda = False
        vram_guard_note = f"{msg} Fell back to CPU."

    device = torch.device("cuda" if use_cuda else "cpu")
    amp_enabled = use_cuda and train_config.use_amp

    model = build_model(model_config).to(device)
    optimizer = torch.optim.AdamW(
        model.parameters(),
        lr=train_config.learning_rate,
        weight_decay=train_config.weight_decay,
    )
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=max(1, train_config.epochs))
    scaler = torch.amp.GradScaler("cuda", enabled=amp_enabled)
    ctc_loss_fn = nn.CTCLoss(blank=BLANK_ID, zero_infinity=True)
    ce_loss_fn = nn.CrossEntropyLoss()
    early_stopper = EarlyStopping(patience=train_config.patience, min_delta=train_config.min_delta)

    history: list[dict[str, object]] = []
    start_epoch = 1
    best_metrics: dict[str, object] = {}

    if resume_from is not None and resume_from.is_file():
        resume_payload = torch.load(resume_from, map_location=device, weights_only=False)
        model.load_state_dict(resume_payload["model_state_dict"])
        if "optimizer_state_dict" in resume_payload:
            optimizer.load_state_dict(resume_payload["optimizer_state_dict"])
        if "scheduler_state_dict" in resume_payload:
            scheduler.load_state_dict(resume_payload["scheduler_state_dict"])
        if amp_enabled and "scaler_state_dict" in resume_payload and resume_payload["scaler_state_dict"]:
            scaler.load_state_dict(resume_payload["scaler_state_dict"])
        start_epoch = int(resume_payload.get("epoch", 0)) + 1
        early_stopper.best_loss = resume_payload.get("early_stop_best_loss")
        early_stopper.counter = int(resume_payload.get("early_stop_counter", 0))
        history = list(resume_payload.get("history", []))
        if isinstance(resume_payload.get("metrics"), dict):
            best_metrics = dict(resume_payload["metrics"])

    checkpoint_dir.mkdir(parents=True, exist_ok=True)
    (checkpoint_dir / "experiment_config.json").write_text(
        json.dumps(
            {
                "model_config": model_config.to_dict(),
                "train_config": asdict(train_config),
                "resolved_device": str(device),
                "amp_enabled": amp_enabled,
                "vram_before_mb": vram_before,
                "vram_guard_note": vram_guard_note,
                "resumed_from": str(resume_from) if resume_from else None,
                "start_epoch": start_epoch,
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    best_path = checkpoint_dir / "best.pt"
    last_path = checkpoint_dir / "last.pt"

    accum = max(1, int(train_config.grad_accum_steps))
    for epoch in range(start_epoch, train_config.epochs + 1):
        model.train()
        train_loss_sum = 0.0
        train_steps = 0
        nonfinite_skipped = 0
        optimizer.zero_grad(set_to_none=True)

        total_batches = len(train_loader)
        for batch_idx, batch in enumerate(train_loader, start=1):
            feats = batch["features"].to(device)
            lengths = batch["lengths"].to(device)

            with torch.amp.autocast("cuda", enabled=amp_enabled):
                outputs = model(feats, lengths)
                loss = _compute_batch_loss(
                    outputs,
                    batch,
                    task=train_config.task,
                    ctc_loss_fn=ctc_loss_fn,
                    ce_loss_fn=ce_loss_fn,
                    device=device,
                )

            if not torch.isfinite(loss):
                nonfinite_skipped += 1
                optimizer.zero_grad(set_to_none=True)
                continue

            scaled_loss = loss / accum
            scaler.scale(scaled_loss).backward()

            if batch_idx % accum == 0 or batch_idx == total_batches:
                scaler.unscale_(optimizer)
                torch.nn.utils.clip_grad_norm_(model.parameters(), train_config.grad_clip)
                scaler.step(optimizer)
                scaler.update()
                optimizer.zero_grad(set_to_none=True)

            train_loss_sum += float(loss.item())
            train_steps += 1

        if train_steps > 0:
            scheduler.step()
        train_loss = round(train_loss_sum / max(train_steps, 1), 4)
        val_loss, val_metrics = evaluate_model(
            model,
            val_loader,
            vocab,
            task=train_config.task,
            temporal_subsample=model_config.temporal_subsample,
            device=device,
        )

        if not math.isfinite(val_loss):
            history.append(
                {
                    "epoch": epoch,
                    "train_loss": train_loss,
                    "val_loss": None,
                    "nonfinite_skipped": nonfinite_skipped,
                    "val_metrics": val_metrics,
                    "note": "stopped_on_nonfinite_val_loss",
                }
            )
            break

        is_best = early_stopper.step(val_loss)
        history.append(
            {
                "epoch": epoch,
                "train_loss": train_loss,
                "val_loss": val_loss,
                "nonfinite_skipped": nonfinite_skipped,
                "val_metrics": val_metrics,
            }
        )

        if is_best:
            best_metrics = val_metrics
            save_checkpoint(
                best_path,
                model=model,
                model_config=model_config,
                vocab=vocab,
                epoch=epoch,
                val_loss=val_loss,
                metrics=val_metrics,
                optimizer=optimizer,
                scheduler=scheduler,
                scaler=scaler if amp_enabled else None,
                early_stop_best_loss=early_stopper.best_loss,
                early_stop_counter=early_stopper.counter,
                history=history,
            )

        save_checkpoint(
            last_path,
            model=model,
            model_config=model_config,
            vocab=vocab,
            epoch=epoch,
            val_loss=val_loss,
            metrics=val_metrics,
            optimizer=optimizer,
            scheduler=scheduler,
            scaler=scaler if amp_enabled else None,
            early_stop_best_loss=early_stopper.best_loss,
            early_stop_counter=early_stopper.counter,
            history=history,
        )
        if train_config.save_every_epochs > 0 and (epoch % train_config.save_every_epochs == 0):
            save_checkpoint(
                checkpoint_dir / f"epoch_{epoch}.pt",
                model=model,
                model_config=model_config,
                vocab=vocab,
                epoch=epoch,
                val_loss=val_loss,
                metrics=val_metrics,
                optimizer=optimizer,
                scheduler=scheduler,
                scaler=scaler if amp_enabled else None,
                early_stop_best_loss=early_stopper.best_loss,
                early_stop_counter=early_stopper.counter,
                history=history,
            )

        (checkpoint_dir / "training_history.json").write_text(
            json.dumps(history, indent=2),
            encoding="utf-8",
        )
        if early_stopper.should_stop:
            break

    vram_after = query_cuda_vram_mb()
    return {
        "device": str(device),
        "amp_enabled": amp_enabled,
        "vram_before_mb": vram_before,
        "vram_after_mb": vram_after,
        "vram_guard_note": vram_guard_note,
        "epochs_completed": len(history),
        "best_val_loss": early_stopper.best_loss,
        "best_metrics": best_metrics,
        "best_checkpoint": str(best_path),
        "last_checkpoint": str(last_path),
        "history": history,
        "train_config": asdict(train_config),
        "model_config": model_config.to_dict(),
    }
