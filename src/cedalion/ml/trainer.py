"""Training loop, validation, early stopping, and checkpoint persistence."""

from __future__ import annotations

from dataclasses import asdict, dataclass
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
    use_amp: bool = True
    seed: int = 42
    device: str = "cuda"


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
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    torch.save(
        {
            "model_state_dict": model.state_dict(),
            "model_config": model_config.to_dict(),
            "vocabulary": vocab.to_dict(),
            "epoch": epoch,
            "val_loss": val_loss,
            "metrics": metrics,
        },
        path,
    )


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
) -> dict[str, object]:
    """Train model with AdamW, AMP (on CUDA), early stopping, and best checkpoint saving."""
    torch.manual_seed(train_config.seed)
    np.random.seed(train_config.seed)

    use_cuda = train_config.device == "cuda" and torch.cuda.is_available()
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
    best_path = checkpoint_dir / "best.pt"
    last_path = checkpoint_dir / "last.pt"
    best_metrics: dict[str, object] = {}

    for epoch in range(1, train_config.epochs + 1):
        model.train()
        train_loss_sum = 0.0
        train_steps = 0

        for batch in train_loader:
            feats = batch["features"].to(device)
            lengths = batch["lengths"].to(device)
            optimizer.zero_grad(set_to_none=True)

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

            scaler.scale(loss).backward()
            scaler.unscale_(optimizer)
            torch.nn.utils.clip_grad_norm_(model.parameters(), train_config.grad_clip)
            scaler.step(optimizer)
            scaler.update()

            train_loss_sum += float(loss.item())
            train_steps += 1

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

        is_best = early_stopper.step(val_loss)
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
            )

        save_checkpoint(
            last_path,
            model=model,
            model_config=model_config,
            vocab=vocab,
            epoch=epoch,
            val_loss=val_loss,
            metrics=val_metrics,
        )
        history.append({"epoch": epoch, "train_loss": train_loss, "val_loss": val_loss, "val_metrics": val_metrics})
        if early_stopper.should_stop:
            break

    return {
        "device": str(device),
        "amp_enabled": amp_enabled,
        "epochs_completed": len(history),
        "best_val_loss": early_stopper.best_loss,
        "best_metrics": best_metrics,
        "best_checkpoint": str(best_path),
        "history": history,
        "train_config": asdict(train_config),
        "model_config": model_config.to_dict(),
    }
