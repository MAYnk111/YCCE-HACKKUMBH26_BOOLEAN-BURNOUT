"""Training loop, validation, early stopping, and checkpoint persistence."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import json
import math
from pathlib import Path
import time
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
    max_consecutive_nonfinite: int = 10
    early_stop_metric: Literal["val_loss", "val_ger"] = "val_loss"
    eval_smooth_kernel: int = 3
    eval_min_segment_confidence: float = 0.10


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
    smooth_kernel: int = 3,
    min_segment_confidence: float = 0.10,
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
                    smooth_kernel=smooth_kernel,
                    min_segment_confidence=min_segment_confidence,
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
    best_epoch: int | None = None
    best_metrics: dict[str, object] = {}
    best_val_loss_overall: float | None = None
    best_val_loss_at_best: float | None = None
    stop_reason = "completed"
    error_detail: str | None = None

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
        best_path_existing = checkpoint_dir / "best.pt"
        if best_path_existing.is_file():
            try:
                best_payload = torch.load(best_path_existing, map_location="cpu", weights_only=False)
                best_epoch = int(best_payload.get("epoch", 0)) or None
                if isinstance(best_payload.get("metrics"), dict):
                    best_metrics = dict(best_payload["metrics"])
            except Exception:  # noqa: BLE001
                pass
        elif isinstance(resume_payload.get("metrics"), dict):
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
        epoch_t0 = time.perf_counter()
        current_lr = round(float(optimizer.param_groups[0]["lr"]), 8)
        if use_cuda:
            torch.cuda.reset_peak_memory_stats(device)

        model.train()
        train_loss_sum = 0.0
        train_steps = 0
        nonfinite_skipped = 0
        consecutive_nonfinite = 0
        aborted_reason: str | None = None
        optimizer.zero_grad(set_to_none=True)

        total_batches = len(train_loader)
        try:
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
                    consecutive_nonfinite += 1
                    optimizer.zero_grad(set_to_none=True)
                    if consecutive_nonfinite >= max(1, int(train_config.max_consecutive_nonfinite)):
                        aborted_reason = "stopped_nonfinite_train_loss"
                        error_detail = f"Encountered {consecutive_nonfinite} consecutive non-finite training batches."
                        break
                    continue

                consecutive_nonfinite = 0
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

            if aborted_reason is None and train_steps == 0:
                aborted_reason = "stopped_nonfinite_train_loss"
                error_detail = "All batches in epoch produced non-finite loss."

            if aborted_reason is not None:
                stop_reason = aborted_reason
                epoch_dur = round(time.perf_counter() - epoch_t0, 3)
                peak_gpu_mb = round(torch.cuda.max_memory_allocated(device) / (1024.0 * 1024.0), 2) if use_cuda else 0.0
                vram_now = query_cuda_vram_mb() if use_cuda else {"free_mb": 0.0}
                history.append(
                    {
                        "epoch": epoch,
                        "learning_rate": current_lr,
                        "epoch_duration_s": epoch_dur,
                        "peak_gpu_memory_mb": peak_gpu_mb,
                        "vram_free_mb": vram_now["free_mb"],
                        "train_loss": None,
                        "val_loss": None,
                        "nonfinite_skipped": nonfinite_skipped,
                        "val_metrics": {},
                        "note": stop_reason,
                    }
                )
                break

            if train_steps > 0:
                scheduler.step()
            train_loss = round(train_loss_sum / max(train_steps, 1), 4)
            val_loss, val_metrics = evaluate_model(
                model,
                val_loader,
                vocab,
                task=train_config.task,
                temporal_subsample=model_config.temporal_subsample,
                smooth_kernel=train_config.eval_smooth_kernel,
                min_segment_confidence=train_config.eval_min_segment_confidence,
                device=device,
            )
        except torch.cuda.OutOfMemoryError as exc:
            optimizer.zero_grad(set_to_none=True)
            if use_cuda:
                torch.cuda.empty_cache()
            stop_reason = "stopped_cuda_oom"
            error_detail = str(exc)
            break
        except RuntimeError as exc:
            optimizer.zero_grad(set_to_none=True)
            if "out of memory" in str(exc).lower():
                if use_cuda:
                    torch.cuda.empty_cache()
                stop_reason = "stopped_cuda_oom"
            else:
                stop_reason = "stopped_data_error"
            error_detail = str(exc)
            break
        except (KeyError, ValueError, OSError, EOFError) as exc:
            optimizer.zero_grad(set_to_none=True)
            stop_reason = "stopped_data_error"
            error_detail = f"{type(exc).__name__}: {exc}"
            break

        epoch_dur = round(time.perf_counter() - epoch_t0, 3)
        peak_gpu_mb = round(torch.cuda.max_memory_allocated(device) / (1024.0 * 1024.0), 2) if use_cuda else 0.0
        vram_now = query_cuda_vram_mb() if use_cuda else {"free_mb": 0.0}

        if not math.isfinite(val_loss):
            stop_reason = "stopped_nonfinite_val_loss"
            history.append(
                {
                    "epoch": epoch,
                    "learning_rate": current_lr,
                    "epoch_duration_s": epoch_dur,
                    "peak_gpu_memory_mb": peak_gpu_mb,
                    "vram_free_mb": vram_now["free_mb"],
                    "train_loss": train_loss,
                    "val_loss": None,
                    "nonfinite_skipped": nonfinite_skipped,
                    "val_metrics": val_metrics,
                    "note": stop_reason,
                }
            )
            break

        if best_val_loss_overall is None or val_loss < best_val_loss_overall:
            best_val_loss_overall = val_loss

        if train_config.early_stop_metric == "val_ger" and "ger" in val_metrics:
            cur_ger = float(val_metrics["ger"])  # type: ignore[arg-type]
            # Primary selection on validation GER; break ties using validation CTC loss.
            if early_stopper.best_loss is None or cur_ger < (early_stopper.best_loss - early_stopper.min_delta):
                is_best = early_stopper.step(cur_ger)
                best_val_loss_at_best = val_loss
            elif abs(cur_ger - early_stopper.best_loss) <= early_stopper.min_delta and (
                best_val_loss_at_best is None or val_loss < (best_val_loss_at_best - 1e-4)
            ):
                is_best = True
                early_stopper.counter = 0
                best_val_loss_at_best = val_loss
            else:
                is_best = early_stopper.step(cur_ger)
        else:
            is_best = early_stopper.step(val_loss)
            if is_best:
                best_val_loss_at_best = val_loss
        history.append(
            {
                "epoch": epoch,
                "learning_rate": current_lr,
                "epoch_duration_s": epoch_dur,
                "peak_gpu_memory_mb": peak_gpu_mb,
                "vram_free_mb": vram_now["free_mb"],
                "train_loss": train_loss,
                "val_loss": val_loss,
                "nonfinite_skipped": nonfinite_skipped,
                "val_metrics": val_metrics,
            }
        )

        if is_best:
            best_epoch = epoch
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
        print(
            f"[epoch {epoch:03d}/{train_config.epochs:03d}] "
            f"lr={current_lr:.6g} train_loss={train_loss:.4f} val_loss={val_loss:.4f} "
            f"ger={val_metrics.get('ger')} ser={val_metrics.get('sequence_error_rate')} "
            f"dur={epoch_dur:.2f}s peak_vram={peak_gpu_mb:.1f}MB{' [BEST]' if is_best else ''}",
            flush=True,
        )
        if early_stopper.should_stop:
            stop_reason = "early_stopped"
            break

    (checkpoint_dir / "training_history.json").write_text(
        json.dumps(history, indent=2),
        encoding="utf-8",
    )
    vram_after = query_cuda_vram_mb()
    return {
        "device": str(device),
        "amp_enabled": amp_enabled,
        "vram_before_mb": vram_before,
        "vram_after_mb": vram_after,
        "vram_guard_note": vram_guard_note,
        "stop_reason": stop_reason,
        "error_detail": error_detail,
        "epochs_completed": len(history),
        "early_stop_metric": train_config.early_stop_metric,
        "best_epoch": best_epoch,
        "best_selection_score": early_stopper.best_loss,
        "best_val_loss": best_val_loss_overall if best_val_loss_overall is not None else early_stopper.best_loss,
        "best_checkpoint_val_loss": best_val_loss_at_best,
        "best_metrics": best_metrics,
        "best_checkpoint": str(best_path),
        "last_checkpoint": str(last_path),
        "history": history,
        "train_config": asdict(train_config),
        "model_config": model_config.to_dict(),
    }
