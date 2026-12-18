"""Read-only Phase 4G.1 CTC error analysis & diagnostic plot generator.

Does NOT modify any checkpoints, run training, or alter evaluation baselines.
"""

from __future__ import annotations

import json
import math
from collections import Counter, defaultdict
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import torch

from cedalion.ml.dataset import LandmarkSample, NPZLandmarkDataset, collate_sequence_batch
from cedalion.ml.decoder import decode_ctc_with_timestamps, smooth_frame_probabilities
from cedalion.ml.metrics import align_gloss_sequence, compute_gloss_error_rate
from cedalion.ml.trainer import load_model_checkpoint
from cedalion.vision.features import RawLandmarkSequence, build_temporal_features

REPO_ROOT = Path(__file__).resolve().parent.parent
EXP_DIR = Path(r"C:\Users\ADMIN\cedalion_data\experiments\phase4g_internal_ctc")
MANIFEST_PATH = Path(r"C:\Users\ADMIN\cedalion_data\datasets\isl_csltr\metadata\internal_benchmark_manifest.json")
EVAL_TEST_PATH = REPO_ROOT / "data" / "audits" / "phase4g_ctc_eval_test.json"
OUT_JSON = REPO_ROOT / "data" / "audits" / "phase4g_ctc_error_analysis.json"
PLOTS_DIR = REPO_ROOT / "data" / "audits" / "plots"


def _collect_split_logits_stats(
    model: torch.nn.Module,
    vocab,
    samples_meta: list[dict],
    *,
    device: torch.device,
    temporal_subsample: int,
) -> dict[str, object]:
    """Run read-only forward pass on a split to measure CTC blank rate, spike widths, and smoothing effects."""
    ds_samples = [
        LandmarkSample(
            sample_id=str(s["sample_id"]),
            npz_path=Path(s["npz_path"]),
            gloss_sequence=[str(g).upper() for g in s["gloss_sequence"]],
        )
        for s in samples_meta
    ]
    ds = NPZLandmarkDataset(ds_samples, vocab, max_frames=None)

    blank_probs_all: list[float] = []
    argmax_blank_fracs: list[float] = []
    spike_widths_raw: list[int] = []
    spike_confs_raw: list[float] = []
    matched_spike_confs: list[float] = []
    unmatched_spike_confs: list[float] = []
    len_ratios_raw: list[float] = []
    len_ratios_pipe: list[float] = []
    empty_raw_count = 0
    empty_pipe_count = 0

    # Decoder ablation counts on this split:
    # A: raw_greedy (k=1, c=0.0)
    # B: smooth_only (k=3, c=0.0)
    # C: thresh_only (k=1, c=0.10)
    # D: pipeline (k=3, c=0.10)
    refs_all: list[list[str]] = []
    hyps_a: list[list[str]] = []
    hyps_b: list[list[str]] = []
    hyps_c: list[list[str]] = []
    hyps_d: list[list[str]] = []

    per_sample_details: list[dict[str, object]] = []

    with torch.no_grad():
        for idx in range(len(ds)):
            item = ds[idx]
            meta = samples_meta[idx]
            feats_np: np.ndarray = item["features"]  # type: ignore[assignment]
            ts_np: np.ndarray = item["timestamps_ms"]  # type: ignore[assignment]
            ref = [g.upper() for g in item["gloss_sequence"]]  # type: ignore[attr-defined]

            batch = collate_sequence_batch([item])
            out = model(batch["features"].to(device), batch["lengths"].to(device))
            out_len = int(out["out_lengths"][0].item())
            logits_np = out["ctc_logits"][0, :out_len].detach().cpu().numpy()

            shifted = logits_np - np.max(logits_np, axis=-1, keepdims=True)
            probs = np.exp(shifted)
            probs = (probs / np.sum(probs, axis=-1, keepdims=True)).astype(np.float32)

            pred_ids = np.argmax(probs, axis=-1)
            blank_frac = float(np.mean(pred_ids == 0))
            mean_p_blank = float(np.mean(probs[:, 0]))
            blank_probs_all.append(mean_p_blank)
            argmax_blank_fracs.append(blank_frac)

            # Measure raw non-blank segment widths (in subsampled encoder steps)
            cur_id = None
            cur_len = 0
            for t in range(out_len):
                cid = int(pred_ids[t])
                if cid == 0:
                    if cur_id is not None:
                        spike_widths_raw.append(cur_len)
                        cur_id = None
                        cur_len = 0
                elif cid == cur_id:
                    cur_len += 1
                else:
                    if cur_id is not None:
                        spike_widths_raw.append(cur_len)
                    cur_id = cid
                    cur_len = 1
            if cur_id is not None:
                spike_widths_raw.append(cur_len)

            toks_a, conf_a = decode_ctc_with_timestamps(
                logits_np, ts_np, vocab, temporal_subsample=temporal_subsample, smooth_kernel=1, min_segment_confidence=0.0
            )
            toks_b, _ = decode_ctc_with_timestamps(
                logits_np, ts_np, vocab, temporal_subsample=temporal_subsample, smooth_kernel=3, min_segment_confidence=0.0
            )
            toks_c, _ = decode_ctc_with_timestamps(
                logits_np, ts_np, vocab, temporal_subsample=temporal_subsample, smooth_kernel=1, min_segment_confidence=0.10
            )
            toks_d, conf_d = decode_ctc_with_timestamps(
                logits_np, ts_np, vocab, temporal_subsample=temporal_subsample, smooth_kernel=3, min_segment_confidence=0.10
            )

            ha = [t.gloss for t in toks_a]
            hb = [t.gloss for t in toks_b]
            hc = [t.gloss for t in toks_c]
            hd = [t.gloss for t in toks_d]
            refs_all.append(ref)
            hyps_a.append(ha)
            hyps_b.append(hb)
            hyps_c.append(hc)
            hyps_d.append(hd)

            if not ha:
                empty_raw_count += 1
            if not hd:
                empty_pipe_count += 1

            ref_set = set(ref)
            for tok in toks_a:
                spike_confs_raw.append(tok.confidence)
                if tok.gloss in ref_set:
                    matched_spike_confs.append(tok.confidence)
                else:
                    unmatched_spike_confs.append(tok.confidence)

            len_ratios_raw.append(len(ha) / max(1, len(ref)))
            len_ratios_pipe.append(len(hd) / max(1, len(ref)))

            per_sample_details.append(
                {
                    "sample_id": meta["sample_id"],
                    "sentence_folder": meta["sentence_folder"],
                    "resolution": meta.get("resolution"),
                    "npz_frames": int(len(feats_np)),
                    "out_steps": out_len,
                    "ref": ref,
                    "hyp_raw": ha,
                    "hyp_smooth_only": hb,
                    "hyp_thresh_only": hc,
                    "hyp_pipeline": hd,
                    "argmax_blank_frac": round(blank_frac, 4),
                    "mean_p_blank": round(mean_p_blank, 4),
                    "raw_token_confs": [round(t.confidence, 4) for t in toks_a],
                }
            )

    width_counts = Counter(spike_widths_raw)
    return {
        "num_samples": len(ds),
        "mean_p_blank": round(float(np.mean(blank_probs_all)), 4),
        "mean_argmax_blank_frac": round(float(np.mean(argmax_blank_fracs)), 4),
        "min_argmax_blank_frac": round(float(np.min(argmax_blank_fracs)), 4),
        "max_argmax_blank_frac": round(float(np.max(argmax_blank_fracs)), 4),
        "empty_raw_predictions": empty_raw_count,
        "empty_pipeline_predictions": empty_pipe_count,
        "mean_len_ratio_raw": round(float(np.mean(len_ratios_raw)), 4),
        "mean_len_ratio_pipeline": round(float(np.mean(len_ratios_pipe)), 4),
        "total_raw_nonblank_spikes": len(spike_widths_raw),
        "spike_width_distribution_steps": {str(k): int(width_counts[k]) for k in sorted(width_counts)},
        "one_step_spike_fraction": round(width_counts.get(1, 0) / max(1, len(spike_widths_raw)), 4),
        "raw_spike_conf_mean": round(float(np.mean(spike_confs_raw)), 4) if spike_confs_raw else 0.0,
        "raw_spike_conf_below_0_10_frac": (
            round(float(np.mean(np.array(spike_confs_raw) < 0.10)), 4) if spike_confs_raw else 0.0
        ),
        "matched_spike_conf_mean": round(float(np.mean(matched_spike_confs)), 4) if matched_spike_confs else 0.0,
        "unmatched_spike_conf_mean": round(float(np.mean(unmatched_spike_confs)), 4) if unmatched_spike_confs else 0.0,
        "decoder_ablation": {
            "A_raw_greedy_k1_c0": compute_gloss_error_rate(refs_all, hyps_a),
            "B_smooth_only_k3_c0": compute_gloss_error_rate(refs_all, hyps_b),
            "C_thresh_only_k1_c010": compute_gloss_error_rate(refs_all, hyps_c),
            "D_pipeline_k3_c010": compute_gloss_error_rate(refs_all, hyps_d),
        },
        "per_sample": per_sample_details,
    }


def _analyze_1500_frame_clip(
    model: torch.nn.Module,
    vocab,
    manifest: dict,
    *,
    device: torch.device,
    temporal_subsample: int,
) -> dict[str, object]:
    """Inspect all 'i do not like it' samples, highlighting the 1,500-frame clip."""
    like_it_samples = [
        s for s in manifest["samples"] if s["sentence_folder"] == "i do not like it"
    ]
    results = []
    timeline_profile = None

    with torch.no_grad():
        for meta in sorted(like_it_samples, key=lambda x: (x["split"], x["sample_id"])):
            seq = RawLandmarkSequence.load_npz(Path(meta["npz_path"]))
            feats, mask = build_temporal_features(seq)
            item = NPZLandmarkDataset(
                [LandmarkSample(meta["sample_id"], Path(meta["npz_path"]), [g.upper() for g in meta["gloss_sequence"]])],
                vocab,
                max_frames=None,
            )[0]
            batch = collate_sequence_batch([item])
            out = model(batch["features"].to(device), batch["lengths"].to(device))
            out_len = int(out["out_lengths"][0].item())
            logits_np = out["ctc_logits"][0, :out_len].detach().cpu().numpy()

            shifted = logits_np - np.max(logits_np, axis=-1, keepdims=True)
            probs = np.exp(shifted)
            probs = (probs / np.sum(probs, axis=-1, keepdims=True)).astype(np.float32)

            pred_ids = np.argmax(probs, axis=-1)
            toks_raw, conf_raw = decode_ctc_with_timestamps(
                logits_np, seq.timestamps_ms, vocab, temporal_subsample=temporal_subsample, smooth_kernel=1, min_segment_confidence=0.0
            )
            toks_pipe, conf_pipe = decode_ctc_with_timestamps(
                logits_np, seq.timestamps_ms, vocab, temporal_subsample=temporal_subsample, smooth_kernel=3, min_segment_confidence=0.10
            )

            # Spatial hand motion energy (L2 norm of hand velocity dims)
            # In build_temporal_features: static=333 (spatial=321: pose=75, lh=63, rh=63, face=120; aux=12), vel=321 (pose=75, lh=63, rh=63, face=120)
            hand_vel = feats[:, 333 + 75 : 333 + 75 + 126]
            hand_motion_l2 = np.linalg.norm(hand_vel, axis=-1)

            non_blank_steps = [int(i) for i in range(out_len) if pred_ids[i] != 0]
            non_blank_tokens = [
                {
                    "step": int(i),
                    "time_s": round(float(seq.timestamps_ms[min(len(seq.timestamps_ms) - 1, i * temporal_subsample)]) / 1000.0, 2),
                    "gloss": vocab.id_to_token(int(pred_ids[i])),
                    "prob": round(float(probs[i, pred_ids[i]]), 4),
                    "p_blank": round(float(probs[i, 0]), 4),
                }
                for i in non_blank_steps
            ]

            rec = {
                "sample_id": meta["sample_id"],
                "split": meta["split"],
                "resolution": meta.get("resolution"),
                "npz_frames": int(len(feats)),
                "duration_s": round(float(seq.timestamps_ms[-1]) / 1000.0, 2),
                "out_steps": out_len,
                "hand_valid_frac": round(float(np.mean(mask[:, 1] | mask[:, 2])), 4),
                "mean_hand_motion_l2": round(float(np.mean(hand_motion_l2)), 4),
                "argmax_blank_frac": round(float(np.mean(pred_ids == 0)), 4),
                "mean_p_blank": round(float(np.mean(probs[:, 0])), 4),
                "predicted_raw": [t.gloss for t in toks_raw],
                "predicted_pipeline": [t.gloss for t in toks_pipe],
                "non_blank_steps_count": len(non_blank_steps),
                "non_blank_events": non_blank_tokens[:25],
            }
            if len(feats) >= 1000:
                # Bin into 10-second windows (250 frames each) for the 1,500-frame clip
                windows = []
                for b_idx in range(0, len(feats), 250):
                    e_idx = min(len(feats), b_idx + 250)
                    ob = b_idx // temporal_subsample
                    oe = min(out_len, (e_idx + 1) // temporal_subsample)
                    w_nb = [e for e in non_blank_tokens if ob <= e["step"] < oe]
                    windows.append(
                        {
                            "frames": f"{b_idx}-{e_idx-1}",
                            "time_s": f"{b_idx/25.0:.0f}-{e_idx/25.0:.0f}s",
                            "hand_valid_frac": round(float(np.mean(mask[b_idx:e_idx, 1] | mask[b_idx:e_idx, 2])), 4),
                            "hand_motion_mean": round(float(np.mean(hand_motion_l2[b_idx:e_idx])), 4),
                            "mean_p_blank": round(float(np.mean(probs[ob:oe, 0])), 4),
                            "non_blank_glosses": [e["gloss"] for e in w_nb],
                        }
                    )
                rec["windowed_10s_profile"] = windows
                timeline_profile = {
                    "timestamps_s": (seq.timestamps_ms / 1000.0).tolist(),
                    "hand_motion_l2": hand_motion_l2.tolist(),
                    "out_timestamps_s": [
                        float(seq.timestamps_ms[min(len(seq.timestamps_ms) - 1, i * temporal_subsample)]) / 1000.0
                        for i in range(out_len)
                    ],
                    "p_blank": probs[:, 0].tolist(),
                    "p_max_nonblank": np.max(probs[:, 1:], axis=-1).tolist(),
                    "non_blank_events": non_blank_tokens,
                }
            results.append(rec)

    return {"samples": results, "timeline_1500": timeline_profile}


def _make_plots(
    history: list[dict],
    eval_test: dict,
    train_gloss_counts: Counter,
    test_diag: dict,
    clip_1500: dict,
) -> dict[str, str]:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    paths: dict[str, str] = {}

    # 1. Training curves (Loss, GER/SER, LR)
    epochs = [int(r["epoch"]) for r in history]
    tr_loss = [float(r["train_loss"]) for r in history]
    va_loss = [float(r["val_loss"]) for r in history]
    va_ger = [float(r["val_metrics"]["ger"]) for r in history]
    va_ser = [float(r["val_metrics"]["sequence_error_rate"]) for r in history]
    lrs = [float(r["learning_rate"]) * 1e4 for r in history]

    fig, axes = plt.subplots(1, 3, figsize=(15, 4.2))
    axes[0].plot(epochs, tr_loss, marker="o", ms=3, label="Train CTC Loss")
    axes[0].plot(epochs, va_loss, marker="s", ms=3, label="Val CTC Loss")
    axes[0].axvline(13, color="green", ls="--", lw=1.2, label="Best Val Loss (Ep 13)")
    axes[0].set_title("Train vs Val CTC Loss")
    axes[0].set_xlabel("Epoch")
    axes[0].set_ylabel("CTC Loss")
    axes[0].legend(fontsize=8)
    axes[0].grid(alpha=0.3)

    axes[1].plot(epochs, va_ger, marker="o", ms=3, color="tab:orange", label="Val GER (Pipeline)")
    axes[1].plot(epochs, va_ser, marker="^", ms=3, color="tab:red", label="Val SER (Pipeline)")
    axes[1].axvline(13, color="green", ls="--", lw=1.2, label="Best Val Loss (Ep 13)")
    axes[1].set_title("Validation GER & SER Trajectory")
    axes[1].set_xlabel("Epoch")
    axes[1].set_ylabel("Error Rate")
    axes[1].set_ylim(0.5, 1.05)
    axes[1].legend(fontsize=8)
    axes[1].grid(alpha=0.3)

    axes[2].plot(epochs, lrs, marker=".", ms=4, color="tab:purple")
    axes[2].axvline(13, color="green", ls="--", lw=1.2)
    axes[2].set_title("Cosine Annealing Learning Rate")
    axes[2].set_xlabel("Epoch")
    axes[2].set_ylabel("LR (x 1e-4)")
    axes[2].grid(alpha=0.3)

    fig.tight_layout()
    p1 = PLOTS_DIR / "phase4g_training_curves.png"
    fig.savefig(p1, dpi=150)
    plt.close(fig)
    paths["training_curves"] = str(p1)

    # 2. Gloss frequency imbalance vs Raw Greedy Test Recall & F1
    pg_raw = eval_test["per_gloss_raw_greedy"]
    sorted_tr = train_gloss_counts.most_common()
    top_names = [g for g, _ in sorted_tr[:20]]
    top_vals = [c for _, c in sorted_tr[:20]]

    freqs_test = [train_gloss_counts.get(g, 0) for g in pg_raw]
    f1s_test = [pg_raw[g]["f1"] for g in pg_raw]

    fig, axes = plt.subplots(1, 2, figsize=(14, 4.5))
    axes[0].barh(top_names[::-1], top_vals[::-1], color="steelblue")
    axes[0].set_title("Top-20 Train Gloss Frequencies (Total Vocab = 168)")
    axes[0].set_xlabel("Train Token Count")
    axes[0].grid(axis="x", alpha=0.3)

    axes[1].scatter(freqs_test, f1s_test, alpha=0.65, color="darkorange", edgecolors="k", lw=0.4)
    axes[1].set_xscale("log")
    axes[1].set_title("Train Gloss Frequency vs Test Raw-Greedy F1 (n=165 Glosses)")
    axes[1].set_xlabel("Train Frequency (log scale)")
    axes[1].set_ylabel("Test F1 Score")
    axes[1].grid(alpha=0.3)

    fig.tight_layout()
    p2 = PLOTS_DIR / "phase4g_gloss_imbalance_vs_f1.png"
    fig.savefig(p2, dpi=150)
    plt.close(fig)
    paths["gloss_imbalance_vs_f1"] = str(p2)

    # 3. CTC Blank dominance, spike widths & decoder ablation
    fig, axes = plt.subplots(1, 3, figsize=(15, 4.2))
    blank_fracs = [r["argmax_blank_frac"] for r in test_diag["per_sample"]]
    axes[0].hist(blank_fracs, bins=15, color="slategray", edgecolor="white")
    axes[0].set_title("Test Sample Argmax <BLANK> Fraction")
    axes[0].set_xlabel("Fraction of Output Steps == <BLANK>")
    axes[0].set_ylabel("Test Clips")
    axes[0].grid(alpha=0.3)

    w_dist = test_diag["spike_width_distribution_steps"]
    w_keys = sorted(int(k) for k in w_dist)
    axes[1].bar([str(k) for k in w_keys], [w_dist[str(k)] for k in w_keys], color="teal")
    axes[1].set_title("Raw Non-Blank Spike Widths (Encoder Steps)")
    axes[1].set_xlabel("Consecutive Frames (1 step = 80 ms)")
    axes[1].set_ylabel("Spike Count")
    axes[1].grid(axis="y", alpha=0.3)

    abl = test_diag["decoder_ablation"]
    names = ["Raw\n(k=1,c=0)", "Smooth Only\n(k=3,c=0)", "Thresh Only\n(k=1,c=0.1)", "Pipeline\n(k=3,c=0.1)"]
    gers = [
        abl["A_raw_greedy_k1_c0"]["ger"],
        abl["B_smooth_only_k3_c0"]["ger"],
        abl["C_thresh_only_k1_c010"]["ger"],
        abl["D_pipeline_k3_c010"]["ger"],
    ]
    dels = [
        abl["A_raw_greedy_k1_c0"]["deletions"],
        abl["B_smooth_only_k3_c0"]["deletions"],
        abl["C_thresh_only_k1_c010"]["deletions"],
        abl["D_pipeline_k3_c010"]["deletions"],
    ]
    bars = axes[2].bar(names, gers, color=["#2ca02c", "#1f77b4", "#ff7f0e", "#d62728"])
    for bar, d_cnt, g_val in zip(bars, dels, gers):
        axes[2].text(bar.get_x() + bar.get_width() / 2, g_val + 0.01, f"{g_val:.3f}\n(D={d_cnt})", ha="center", va="bottom", fontsize=8)
    axes[2].set_ylim(0.6, 0.96)
    axes[2].set_title("Decoder Component Ablation on Test GER")
    axes[2].set_ylabel("Token Error Rate (GER)")
    axes[2].grid(axis="y", alpha=0.3)

    fig.tight_layout()
    p3 = PLOTS_DIR / "phase4g_ctc_blank_and_lengths.png"
    fig.savefig(p3, dpi=150)
    plt.close(fig)
    paths["ctc_blank_and_lengths"] = str(p3)

    # 4. 1,500-frame clip timeline
    prof = clip_1500["timeline_1500"]
    if prof is not None:
        fig, axes = plt.subplots(2, 1, figsize=(13, 5.5), sharex=True)
        axes[0].plot(prof["timestamps_s"], prof["hand_motion_l2"], color="navy", lw=0.8)
        axes[0].axvline(12.0, color="red", ls="--", lw=1.0, label="Old 300-frame cutoff (12.0 s)")
        axes[0].set_title("1,500-Frame Sample ('i do not like it (2).mp4'): Hand Motion Energy & CTC Output Probabilities")
        axes[0].set_ylabel("Hand Vel L2")
        axes[0].legend(fontsize=8)
        axes[0].grid(alpha=0.3)

        axes[1].plot(prof["out_timestamps_s"], prof["p_blank"], color="gray", lw=0.9, label="P(<BLANK>)")
        axes[1].plot(prof["out_timestamps_s"], prof["p_max_nonblank"], color="crimson", lw=0.9, label="Max P(non-blank)")
        for ev in prof["non_blank_events"]:
            axes[1].annotate(ev["gloss"], (ev["time_s"], ev["prob"]), fontsize=7, rotation=35, ha="left")
        axes[1].axvline(12.0, color="red", ls="--", lw=1.0)
        axes[1].set_xlabel("Time (seconds)")
        axes[1].set_ylabel("Probability")
        axes[1].set_ylim(-0.05, 1.15)
        axes[1].legend(fontsize=8)
        axes[1].grid(alpha=0.3)

        fig.tight_layout()
        p4 = PLOTS_DIR / "phase4g_1500_frame_profile.png"
        fig.savefig(p4, dpi=150)
        plt.close(fig)
        paths["clip_1500_profile"] = str(p4)

    return paths


def main() -> int:
    history = json.loads((EXP_DIR / "training_history.json").read_text(encoding="utf-8"))
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    eval_test = json.loads(EVAL_TEST_PATH.read_text(encoding="utf-8"))

    # Train gloss frequency & sentence counts
    samples_by_split: dict[str, list[dict]] = defaultdict(list)
    for s in manifest["samples"]:
        samples_by_split[s["split"]].append(s)

    train_gloss_counts: Counter[str] = Counter()
    val_gloss_counts: Counter[str] = Counter()
    test_gloss_counts: Counter[str] = Counter()
    train_sent_counts: Counter[str] = Counter()
    for s in samples_by_split["train"]:
        train_gloss_counts.update([g.upper() for g in s["gloss_sequence"]])
        train_sent_counts[s["sentence_folder"]] += 1
    for s in samples_by_split["val"]:
        val_gloss_counts.update([g.upper() for g in s["gloss_sequence"]])
    for s in samples_by_split["test"]:
        test_gloss_counts.update([g.upper() for g in s["gloss_sequence"]])

    # Load best.pt read-only
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model, mcfg, vocab, _ = load_model_checkpoint(EXP_DIR / "best.pt", device=str(device))

    train_diag = _collect_split_logits_stats(
        model, vocab, samples_by_split["train"], device=device, temporal_subsample=mcfg.temporal_subsample
    )
    val_diag = _collect_split_logits_stats(
        model, vocab, samples_by_split["val"], device=device, temporal_subsample=mcfg.temporal_subsample
    )
    test_diag = _collect_split_logits_stats(
        model, vocab, samples_by_split["test"], device=device, temporal_subsample=mcfg.temporal_subsample
    )

    # Error patterns on test (raw greedy & pipeline) from eval_test
    sub_pairs_raw: Counter[tuple[str, str]] = Counter()
    del_gloss_raw: Counter[str] = Counter()
    ins_gloss_raw: Counter[str] = Counter()
    sub_pairs_pipe: Counter[tuple[str, str]] = Counter()
    del_gloss_pipe: Counter[str] = Counter()
    ins_gloss_pipe: Counter[str] = Counter()

    for pred in eval_test["predictions"]:
        ref = pred["reference"]
        _, _, _, _, al_raw = align_gloss_sequence(ref, pred["predicted_raw_greedy"])
        for op, r_tok, h_tok in al_raw:
            if op == "S" and r_tok and h_tok:
                sub_pairs_raw[(r_tok, h_tok)] += 1
            elif op == "D" and r_tok:
                del_gloss_raw[r_tok] += 1
            elif op == "I" and h_tok:
                ins_gloss_raw[h_tok] += 1

        _, _, _, _, al_pipe = align_gloss_sequence(ref, pred["predicted_pipeline"])
        for op, r_tok, h_tok in al_pipe:
            if op == "S" and r_tok and h_tok:
                sub_pairs_pipe[(r_tok, h_tok)] += 1
            elif op == "D" and r_tok:
                del_gloss_pipe[r_tok] += 1
            elif op == "I" and h_tok:
                ins_gloss_pipe[h_tok] += 1

    # Resolution & sentence correlation check on test
    res_stats: dict[str, dict[str, object]] = defaultdict(lambda: {"refs": [], "hyps_raw": [], "hyps_pipe": []})
    test_by_id = {d["sample_id"]: d for d in test_diag["per_sample"]}
    for pred in eval_test["predictions"]:
        meta_d = test_by_id[pred["sample_id"]]
        res_k = str(meta_d.get("resolution") or "unknown")
        res_stats[res_k]["refs"].append(pred["reference"])  # type: ignore[attr-defined]
        res_stats[res_k]["hyps_raw"].append(pred["predicted_raw_greedy"])  # type: ignore[attr-defined]
        res_stats[res_k]["hyps_pipe"].append(pred["predicted_pipeline"])  # type: ignore[attr-defined]

    resolution_breakdown = {
        rk: {
            "count": len(rv["refs"]),
            "raw_greedy": compute_gloss_error_rate(rv["refs"], rv["hyps_raw"]),  # type: ignore[arg-type]
            "pipeline": compute_gloss_error_rate(rv["refs"], rv["hyps_pipe"]),  # type: ignore[arg-type]
        }
        for rk, rv in sorted(res_stats.items())
    }

    # Check train frequency buckets vs test F1 / Recall
    pg_raw = eval_test["per_gloss_raw_greedy"]
    freq_buckets: dict[str, list[dict[str, float]]] = defaultdict(list)
    unseen_in_train_test_glosses = []
    for g, st in pg_raw.items():
        tf = train_gloss_counts.get(g, 0)
        if tf == 0:
            unseen_in_train_test_glosses.append(g)
            b = "0 (unseen_in_train)"
        elif tf <= 5:
            b = "1-5"
        elif tf <= 10:
            b = "6-10"
        elif tf <= 25:
            b = "11-25"
        else:
            b = ">25"
        freq_buckets[b].append({"f1": float(st["f1"]), "recall": float(st["recall"]), "precision": float(st["precision"])})

    freq_bucket_summary = {
        b: {
            "gloss_count": len(items),
            "mean_recall": round(float(np.mean([x["recall"] for x in items])), 4),
            "mean_precision": round(float(np.mean([x["precision"] for x in items])), 4),
            "mean_f1": round(float(np.mean([x["f1"] for x in items])), 4),
        }
        for b, items in sorted(freq_buckets.items())
    }

    # Spearman-like rank correlation (Pearson on log(train_freq+1) vs recall/f1)
    tf_arr = np.array([math.log1p(train_gloss_counts.get(g, 0)) for g in pg_raw], dtype=np.float64)
    rec_arr = np.array([pg_raw[g]["recall"] for g in pg_raw], dtype=np.float64)
    f1_arr = np.array([pg_raw[g]["f1"] for g in pg_raw], dtype=np.float64)
    corr_logfreq_recall = round(float(np.corrcoef(tf_arr, rec_arr)[0, 1]), 4)
    corr_logfreq_f1 = round(float(np.corrcoef(tf_arr, f1_arr)[0, 1]), 4)

    # Check raw vocab punctuation / variant tokens
    punct_or_variant_tokens = sorted(
        g for g in train_gloss_counts if any(ch in g for ch in ".(),?!'") or g in {"DONOT", "DONT"}
    )

    clip_1500 = _analyze_1500_frame_clip(model, vocab, manifest, device=device, temporal_subsample=mcfg.temporal_subsample)
    plot_paths = _make_plots(history, eval_test, train_gloss_counts, test_diag, clip_1500)

    # Case studies (best, partial, empty, worst loss, conflicting cohort)
    enriched_cases = []
    for pred in eval_test["predictions"]:
        d = test_by_id[pred["sample_id"]]
        enriched_cases.append(
            {
                **pred,
                "resolution": d["resolution"],
                "argmax_blank_frac": d["argmax_blank_frac"],
                "mean_p_blank": d["mean_p_blank"],
                "hyp_smooth_only": d["hyp_smooth_only"],
                "hyp_thresh_only": d["hyp_thresh_only"],
                "raw_token_confs": d["raw_token_confs"],
                "train_sentence_count": train_sent_counts.get(d["sentence_folder"], 0),
            }
        )

    exact_cases = [c for c in enriched_cases if c["exact_match_raw_greedy"]]
    empty_cases = [c for c in enriched_cases if not c["predicted_raw_greedy"]]
    high_sub_cases = sorted(
        [c for c in enriched_cases if c["predicted_raw_greedy"] and not c["exact_match_raw_greedy"]],
        key=lambda x: -x["ctc_loss"],
    )[:8]

    train_vals_arr = np.array(list(train_gloss_counts.values()), dtype=np.int64)
    summary = {
        "best_epoch": 13,
        "early_stop_epoch": len(history),
        "train_vocab_imbalance": {
            "unique_train_glosses": len(train_gloss_counts),
            "total_train_tokens": int(train_vals_arr.sum()),
            "min": int(train_vals_arr.min()),
            "p25": float(np.percentile(train_vals_arr, 25)),
            "median": float(np.median(train_vals_arr)),
            "mean": round(float(train_vals_arr.mean()), 2),
            "p75": float(np.percentile(train_vals_arr, 75)),
            "max": int(train_vals_arr.max()),
            "glosses_with_le_5_occurrences": int(np.sum(train_vals_arr <= 5)),
            "glosses_with_le_10_occurrences": int(np.sum(train_vals_arr <= 10)),
            "top_20_train_glosses": train_gloss_counts.most_common(20),
            "unseen_in_train_test_glosses": unseen_in_train_test_glosses,
            "punctuation_or_variant_tokens": punct_or_variant_tokens,
            "freq_bucket_test_performance": freq_bucket_summary,
            "corr_log_train_freq_vs_test_recall": corr_logfreq_recall,
            "corr_log_train_freq_vs_test_f1": corr_logfreq_f1,
        },
        "split_diagnostics_best_pt": {
            "train": {k: v for k, v in train_diag.items() if k != "per_sample"},
            "val": {k: v for k, v in val_diag.items() if k != "per_sample"},
            "test": {k: v for k, v in test_diag.items() if k != "per_sample"},
        },
        "error_patterns_test": {
            "raw_greedy_top_deletions": del_gloss_raw.most_common(15),
            "raw_greedy_top_substitutions": [
                {"ref": r, "hyp": h, "count": c} for (r, h), c in sub_pairs_raw.most_common(20)
            ],
            "raw_greedy_top_substitutions_into_hyp": Counter(
                {h: sum(c for (r, h2), c in sub_pairs_raw.items() if h2 == h) for _, h in sub_pairs_raw}
            ).most_common(15),
            "raw_greedy_insertions": ins_gloss_raw.most_common(10),
            "pipeline_top_deletions": del_gloss_pipe.most_common(15),
            "pipeline_top_substitutions": [
                {"ref": r, "hyp": h, "count": c} for (r, h), c in sub_pairs_pipe.most_common(15)
            ],
        },
        "resolution_breakdown_test": resolution_breakdown,
        "clip_1500_analysis": clip_1500["samples"],
        "case_studies": {
            "exact_raw_matches": exact_cases,
            "empty_raw_predictions": empty_cases,
            "high_loss_non_empty": high_sub_cases,
        },
        "plots": plot_paths,
    }

    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print("Saved analysis JSON:", OUT_JSON)
    print("Plots:", plot_paths)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
