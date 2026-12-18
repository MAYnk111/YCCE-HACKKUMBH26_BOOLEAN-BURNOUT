"""Reproducible training script for Cedalion isolated and continuous ISL models."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from torch.utils.data import DataLoader

from cedalion.data.loaders import load_include_github_splits, load_include_label_map, scan_isl_csltr_directory
from cedalion.ml.dataset import LandmarkSample, NPZLandmarkDataset, collate_sequence_batch
from cedalion.ml.models import ModelConfig
from cedalion.ml.phase4d_prep import validate_ctc_feature_manifest
from cedalion.ml.trainer import TrainConfig, train_model
from cedalion.ml.vocabulary import SignVocabulary
from cedalion.vision.constants import UNIFIED_FEAT_DIM


def _load_include_samples(data_dir: Path, subset: str) -> tuple[list[LandmarkSample], list[LandmarkSample], SignVocabulary]:
    records = load_include_github_splits(data_dir, subset=subset, check_video_files=False)
    landmarks_root = data_dir / "include" / "landmarks"
    train_s: list[LandmarkSample] = []
    val_s: list[LandmarkSample] = []

    for rec in records:
        npz = landmarks_root / rec.split / Path(rec.relative_path).with_suffix(".npz")
        if not npz.is_file():
            continue
        sample = LandmarkSample(sample_id=rec.sample_id, npz_path=npz, gloss_sequence=[rec.label.upper()])
        if rec.split == "train":
            train_s.append(sample)
        elif rec.split == "val":
            val_s.append(sample)

    fname = "label_map_include50.json" if subset == "include50" else "label_map_include.json"
    label_map_path = data_dir / "include" / "metadata" / "github" / "label_maps" / fname
    vocab = SignVocabulary.from_include_label_map(label_map_path) if label_map_path.is_file() else SignVocabulary()
    return train_s, val_s, vocab


def _load_manifest_samples(manifest_path: Path) -> tuple[list[LandmarkSample], list[LandmarkSample], SignVocabulary]:
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    vocab = SignVocabulary(tokens=data.get("vocab", []))
    train_s: list[LandmarkSample] = []
    val_s: list[LandmarkSample] = []
    for item in data.get("samples", []):
        glosses = [str(g).upper() for g in item["gloss_sequence"]]
        for g in glosses:
            vocab.add_token(g)
        sample = LandmarkSample(
            sample_id=str(item["sample_id"]),
            npz_path=Path(item["npz_path"]),
            gloss_sequence=glosses,
        )
        if item.get("split") == "val":
            val_s.append(sample)
        elif item.get("split") == "train":
            train_s.append(sample)
    return train_s, val_s, vocab


def main() -> int:
    parser = argparse.ArgumentParser(description="Train Cedalion ISL recognition model.")
    parser.add_argument("--dataset", choices=["include", "include50", "isl_csltr", "manifest"], required=True)
    parser.add_argument("--manifest", type=Path, default=None, help="JSON manifest path when --dataset=manifest.")
    parser.add_argument("--arch", choices=["transformer", "bigru", "bilstm"], default="transformer")
    parser.add_argument("--task", choices=["isolated", "ctc"], default="ctc")
    parser.add_argument("--epochs", type=int, default=30)
    parser.add_argument("--batch-size", type=int, default=16)
    parser.add_argument("--val-batch-size", type=int, default=1)
    parser.add_argument("--max-frames", type=int, default=0, help="Max sequence frames (<=0 disables truncation).")
    parser.add_argument("--lr", type=float, default=3e-4)
    parser.add_argument("--patience", type=int, default=7)
    parser.add_argument("--d-model", type=int, default=256)
    parser.add_argument("--num-layers", type=int, default=4)
    parser.add_argument("--nhead", type=int, default=4)
    parser.add_argument("--subsample", type=int, choices=[1, 2], default=2)
    parser.add_argument("--no-amp", action="store_true")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--grad-accum", type=int, default=1, help="Gradient accumulation steps for low VRAM.")
    parser.add_argument("--resume", type=Path, default=None, help="Optional checkpoint (e.g. last.pt) to resume.")
    parser.add_argument("--save-every", type=int, default=0, help="Save periodic epoch_N.pt every N epochs.")
    parser.add_argument("--min-free-vram-mb", type=int, default=1500, help="Free VRAM headroom guard for live demo.")
    parser.add_argument("--early-stop-metric", choices=["val_loss", "val_ger"], default="val_loss")
    parser.add_argument("--eval-smooth-kernel", type=int, default=3)
    parser.add_argument("--eval-min-conf", type=float, default=0.10)
    parser.add_argument("--augment", action="store_true", help="Enable training-only landmark jitter and speed augmentation.")
    parser.add_argument("--jitter-prob", type=float, default=0.5)
    parser.add_argument("--jitter-sigma", type=float, default=0.01)
    parser.add_argument("--speed-min", type=float, default=0.9)
    parser.add_argument("--speed-max", type=float, default=1.1)
    parser.add_argument("--skip-manifest-validation", action="store_true")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=Path(os.environ.get("CEDALION_DATA_DIR", r"C:\Users\ADMIN\cedalion_data")),
    )
    parser.add_argument("--checkpoint-dir", type=Path, default=Path("./checkpoints"))
    args = parser.parse_args()

    if args.dataset in {"include", "include50"}:
        train_s, val_s, vocab = _load_include_samples(args.data_dir, args.dataset)
    elif args.dataset == "isl_csltr":
        records = scan_isl_csltr_directory(args.data_dir)
        if not records:
            print("No ISL-CSLTR raw corpus or extracted .npz landmarks found on disk.", file=sys.stderr)
            return 2
        print("Use --dataset manifest with ISL-CSLTR signer-independent split manifest after extraction.", file=sys.stderr)
        return 2
    else:
        if not args.manifest or not args.manifest.is_file():
            print("--manifest must point to a valid JSON manifest.", file=sys.stderr)
            return 1
        if not args.skip_manifest_validation:
            report = validate_ctc_feature_manifest(args.manifest, subsample=args.subsample)
            if not report["passed"]:
                print(f"Manifest validation failed: {report['issues']}", file=sys.stderr)
                return 2
        train_s, val_s, vocab = _load_manifest_samples(args.manifest)

    if not train_s or not val_s:
        print(
            f"No extracted .npz landmark samples found for '{args.dataset}' "
            f"(train={len(train_s)}, val={len(val_s)}). "
            "Run Phase 2 dataset download + Phase 3 scripts/extract_landmarks.py first.",
            file=sys.stderr,
        )
        return 2

    max_frames = None if args.max_frames <= 0 else args.max_frames
    train_ds = NPZLandmarkDataset(
        train_s,
        vocab,
        max_frames=max_frames,
        augment=args.augment,
        jitter_prob=args.jitter_prob,
        jitter_sigma=args.jitter_sigma,
        speed_min=args.speed_min,
        speed_max=args.speed_max,
        temporal_subsample=args.subsample,
        augment_seed=args.seed,
    )
    val_ds = NPZLandmarkDataset(val_s, vocab, max_frames=max_frames, augment=False)
    train_loader = DataLoader(train_ds, batch_size=args.batch_size, shuffle=True, collate_fn=collate_sequence_batch)
    val_loader = DataLoader(val_ds, batch_size=args.val_batch_size, shuffle=False, collate_fn=collate_sequence_batch)

    model_cfg = ModelConfig(
        arch=args.arch,
        input_dim=UNIFIED_FEAT_DIM,
        num_classes=vocab.num_classes,
        d_model=args.d_model,
        nhead=args.nhead,
        num_layers=args.num_layers,
        dim_feedforward=args.d_model * 2,
        temporal_subsample=args.subsample,
    )
    train_cfg = TrainConfig(
        task=args.task,
        epochs=args.epochs,
        batch_size=args.batch_size,
        learning_rate=args.lr,
        patience=args.patience,
        grad_accum_steps=args.grad_accum,
        use_amp=not args.no_amp,
        seed=args.seed,
        save_every_epochs=args.save_every,
        min_free_vram_mb=args.min_free_vram_mb,
        early_stop_metric=args.early_stop_metric,
        eval_smooth_kernel=args.eval_smooth_kernel,
        eval_min_segment_confidence=args.eval_min_conf,
    )

    result = train_model(
        model_cfg,
        train_cfg,
        vocab,
        train_loader,
        val_loader,
        args.checkpoint_dir,
        resume_from=args.resume,
    )
    summary_path = args.checkpoint_dir / "train_summary.json"
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"Training complete. Best val_loss={result['best_val_loss']}, summary={summary_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
