"""Post-selection evaluation of CedalionCTCTransformer on the Phase 4G internal test split."""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import torch
from torch.utils.data import DataLoader

from cedalion.ml.dataset import LandmarkSample, NPZLandmarkDataset, collate_sequence_batch
from cedalion.ml.decoder import decode_ctc_with_timestamps
from cedalion.ml.metrics import compute_ctc_per_gloss_metrics, compute_gloss_error_rate
from cedalion.ml.trainer import load_model_checkpoint, query_cuda_vram_mb


def evaluate_phase4g_test(
    checkpoint_path: Path,
    manifest_path: Path,
    *,
    split: str = "test",
    device_str: str = "cuda",
) -> dict[str, object]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("protocol") != "internal_split_unverified_signers":
        raise ValueError(f"Unexpected protocol: {manifest.get('protocol')}")

    device = torch.device(device_str if (device_str == "cuda" and torch.cuda.is_available()) else "cpu")
    model, model_cfg, vocab, ckpt_payload = load_model_checkpoint(checkpoint_path, device=str(device))

    samples = [
        LandmarkSample(
            sample_id=str(item["sample_id"]),
            npz_path=Path(item["npz_path"]),
            gloss_sequence=[str(g).upper() for g in item["gloss_sequence"]],
        )
        for item in manifest.get("samples", [])
        if item.get("split") == split
    ]
    if not samples:
        raise ValueError(f"No samples found for split={split!r}")

    ds = NPZLandmarkDataset(samples, vocab, max_frames=None)
    loader = DataLoader(ds, batch_size=1, shuffle=False, collate_fn=collate_sequence_batch)

    ctc_loss_fn = torch.nn.CTCLoss(blank=0, zero_infinity=True)
    losses: list[float] = []
    refs: list[list[str]] = []
    hyps_pipeline: list[list[str]] = []
    hyps_raw: list[list[str]] = []
    predictions: list[dict[str, object]] = []
    latencies_ms: list[float] = []

    if device.type == "cuda":
        torch.cuda.reset_peak_memory_stats(device)

    with torch.no_grad():
        for batch in loader:
            t0 = time.perf_counter()
            feats = batch["features"].to(device)
            lengths = batch["lengths"].to(device)
            outputs = model(feats, lengths)
            log_probs = torch.nn.functional.log_softmax(outputs["ctc_logits"].float(), dim=-1).transpose(0, 1)
            loss = ctc_loss_fn(
                log_probs,
                batch["flat_targets"].cpu(),
                outputs["out_lengths"].cpu(),
                batch["target_lengths"].cpu(),
            )
            if device.type == "cuda":
                torch.cuda.synchronize(device)
            latencies_ms.append((time.perf_counter() - t0) * 1000.0)
            losses.append(float(loss.item()))

            logits_np = outputs["ctc_logits"][0, : int(outputs["out_lengths"][0])].detach().cpu().numpy()
            ts_np = batch["timestamps_ms"][0]
            ref = [g.upper() for g in batch["gloss_sequences"][0]]

            toks_pipe, conf_pipe = decode_ctc_with_timestamps(
                logits_np, ts_np, vocab, temporal_subsample=model_cfg.temporal_subsample, smooth_kernel=3, min_segment_confidence=0.10
            )
            toks_raw, conf_raw = decode_ctc_with_timestamps(
                logits_np, ts_np, vocab, temporal_subsample=model_cfg.temporal_subsample, smooth_kernel=1, min_segment_confidence=0.0
            )

            hyp_p = [t.gloss for t in toks_pipe]
            hyp_r = [t.gloss for t in toks_raw]
            refs.append(ref)
            hyps_pipeline.append(hyp_p)
            hyps_raw.append(hyp_r)
            predictions.append(
                {
                    "sample_id": batch["sample_ids"][0],
                    "num_frames": int(lengths[0].item()),
                    "reference": ref,
                    "predicted_pipeline": hyp_p,
                    "confidence_pipeline": conf_pipe,
                    "predicted_raw_greedy": hyp_r,
                    "confidence_raw_greedy": conf_raw,
                    "exact_match_pipeline": ref == hyp_p,
                    "exact_match_raw_greedy": ref == hyp_r,
                    "ctc_loss": round(float(loss.item()), 4),
                }
            )

    peak_vram_mb = round(torch.cuda.max_memory_allocated(device) / (1024.0 * 1024.0), 2) if device.type == "cuda" else 0.0
    pipe_ger = compute_gloss_error_rate(refs, hyps_pipeline)
    raw_ger = compute_gloss_error_rate(refs, hyps_raw)
    pipe_per_gloss = compute_ctc_per_gloss_metrics(refs, hyps_pipeline)
    raw_per_gloss = compute_ctc_per_gloss_metrics(refs, hyps_raw)

    return {
        "protocol": "internal_split_unverified_signers",
        "signer_independence_verified": False,
        "disclaimer": (
            "Signer identities are unknown in ISL-CSLTR; signer leakage between splits cannot be ruled out. "
            "Metrics represent an internal closed-benchmark baseline, NOT signer-independent or clinically validated performance."
        ),
        "checkpoint": str(checkpoint_path),
        "checkpoint_epoch": int(ckpt_payload.get("epoch", 0)),
        "checkpoint_best_val_loss": ckpt_payload.get("val_loss"),
        "split": split,
        "num_samples": len(samples),
        "mean_ctc_loss": round(float(np.mean(losses)), 4),
        "pipeline_decoder_metrics": {**pipe_ger, **{k: v for k, v in pipe_per_gloss.items() if k != "per_gloss"}},
        "raw_greedy_decoder_metrics": {**raw_ger, **{k: v for k, v in raw_per_gloss.items() if k != "per_gloss"}},
        "per_gloss_pipeline": pipe_per_gloss["per_gloss"],
        "per_gloss_raw_greedy": raw_per_gloss["per_gloss"],
        "latency_ms_mean": round(float(np.mean(latencies_ms)), 2),
        "latency_ms_p95": round(float(np.percentile(latencies_ms, 95)), 2),
        "peak_eval_vram_mb": peak_vram_mb,
        "vram_after_mb": query_cuda_vram_mb(),
        "predictions": predictions,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate Phase 4G best checkpoint on internal test split.")
    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--split", default="test")
    parser.add_argument("--device", default="cuda")
    parser.add_argument("--output-json", type=Path, required=True)
    args = parser.parse_args()

    res = evaluate_phase4g_test(args.checkpoint, args.manifest, split=args.split, device_str=args.device)
    args.output_json.parent.mkdir(parents=True, exist_ok=True)
    args.output_json.write_text(json.dumps(res, indent=2), encoding="utf-8")
    summary = {k: v for k, v in res.items() if k not in {"predictions", "per_gloss_pipeline", "per_gloss_raw_greedy"}}
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
