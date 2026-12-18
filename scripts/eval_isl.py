"""Evaluation script for trained Cedalion ISL checkpoints (isolated and CTC)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import torch
from torch.utils.data import DataLoader

from cedalion.ml.dataset import LandmarkSample, NPZLandmarkDataset, collate_sequence_batch
from cedalion.ml.trainer import evaluate_model, load_model_checkpoint


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate a trained ISL checkpoint on a split manifest.")
    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--split", default="test")
    parser.add_argument("--task", choices=["isolated", "ctc"], default="ctc")
    parser.add_argument("--batch-size", type=int, default=1)
    parser.add_argument("--max-frames", type=int, default=0, help="Max sequence frames (<=0 disables truncation).")
    parser.add_argument("--output-json", type=Path, default=None)
    args = parser.parse_args()

    if not args.checkpoint.is_file():
        print(f"Checkpoint not found: {args.checkpoint}", file=sys.stderr)
        return 1
    if not args.manifest.is_file():
        print(f"Manifest not found: {args.manifest}", file=sys.stderr)
        return 1

    device = "cuda" if torch.cuda.is_available() else "cpu"
    model, model_cfg, vocab, _ = load_model_checkpoint(args.checkpoint, device=device)

    data = json.loads(args.manifest.read_text(encoding="utf-8"))
    samples = [
        LandmarkSample(
            sample_id=str(item["sample_id"]),
            npz_path=Path(item["npz_path"]),
            gloss_sequence=[str(g).upper() for g in item["gloss_sequence"]],
        )
        for item in data.get("samples", [])
        if item.get("split") == args.split
    ]
    if not samples:
        print(f"No samples found for split='{args.split}' in {args.manifest}.", file=sys.stderr)
        return 2

    max_frames = None if args.max_frames <= 0 else args.max_frames
    loader = DataLoader(
        NPZLandmarkDataset(samples, vocab, max_frames=max_frames),
        batch_size=args.batch_size,
        shuffle=False,
        collate_fn=collate_sequence_batch,
    )
    val_loss, metrics = evaluate_model(
        model,
        loader,
        vocab,
        task=args.task,
        temporal_subsample=model_cfg.temporal_subsample,
        device=torch.device(device),
    )
    report = {"checkpoint": str(args.checkpoint), "split": args.split, "task": args.task, "loss": val_loss, "metrics": metrics}
    print(json.dumps(report, indent=2))
    if args.output_json:
        args.output_json.parent.mkdir(parents=True, exist_ok=True)
        args.output_json.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
