"""Phase 4B Real-Data Evaluation: MediaPipe extraction, OpenHands SL-GCN metrics, and Cedalion check."""

from __future__ import annotations

import argparse
import gc
import json
import os
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import pandas as pd
import torch

from cedalion.ml.metrics import compute_isolated_metrics, compute_subset_classification_report
from cedalion.ml.models import ModelConfig, build_model
from cedalion.ml.openhands_adapter import (
    OpenHandsSubprocessRunner,
    load_openhands_include_glosses,
    map_openhands_word_to_cedalion_gloss,
    raw_sequence_to_openhands_75,
    select_and_normalize_openhands_27,
)
from cedalion.vision.extractor import MediaPipeHolisticExtractor
from cedalion.vision.features import RawLandmarkSequence, build_temporal_features
from cedalion.vision.pipeline import extract_video_to_npz


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Phase 4B real-data smoke/full evaluation on INCLUDE videos.")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=Path(os.environ.get("CEDALION_DATA_DIR", r"C:\Users\ADMIN\cedalion_data")),
    )
    parser.add_argument(
        "--output-json",
        type=Path,
        default=Path("data/audits/phase4b_real_eval.json"),
    )
    parser.add_argument("--overwrite-npz", action="store_true")
    args = parser.parse_args()

    dd = args.data_dir
    train_csv = dd / "models" / "openhands" / "include_metadata" / "Train_Test_Split" / "train_include.csv"
    test_csv = dd / "models" / "openhands" / "include_metadata" / "Train_Test_Split" / "test_include.csv"
    test50_csv = dd / "models" / "openhands" / "include_metadata" / "Train_Test_Split" / "test_include50.csv"
    mp_model = dd / "models" / "mediapipe" / "holistic_landmarker.task"
    oh_py = dd / ".venv_openhands" / "Scripts" / "python.exe"
    slgcn_cfg = dd / "models" / "openhands" / "include_slgcn" / "include" / "sl_gcn" / "config.yaml"
    slgcn_ckpt = dd / "models" / "openhands" / "include_slgcn" / "include" / "sl_gcn" / "epoch=112-step=12203.ckpt"

    for req_p in (train_csv, test_csv, mp_model, oh_py, slgcn_cfg, slgcn_ckpt):
        if not req_p.is_file():
            print(f"Missing required asset: {req_p}", file=sys.stderr)
            return 1

    gloss_list = load_openhands_include_glosses(train_csv)
    norm_gloss_to_id = {map_openhands_word_to_cedalion_gloss(g): idx for idx, g in enumerate(gloss_list)}
    id_to_display_gloss = {idx: map_openhands_word_to_cedalion_gloss(g) for idx, g in enumerate(gloss_list)}

    train_paths = set(pd.read_csv(train_csv)["FilePath"].astype(str))
    test_df = pd.read_csv(test_csv)
    test50_paths = set(pd.read_csv(test50_csv)["FilePath"].astype(str)) if test50_csv.is_file() else set()

    videos_dir = dd / "include" / "videos"
    landmarks_dir = dd / "include" / "landmarks" / "test"

    # Discover acquired real test videos
    available_rows = []
    for _, row in test_df.iterrows():
        fp = str(row["FilePath"])
        vid_path = videos_dir / fp
        if vid_path.is_file():
            assert fp not in train_paths, f"Train/test leakage detected for {fp}!"
            available_rows.append(row)

    # Check own recordings separately
    own_rec_dir = dd / "clinical_eval" / "recordings"
    own_media = (
        [
            str(p)
            for p in sorted(own_rec_dir.rglob("*"))
            if p.is_file() and p.suffix.lower() in {".mp4", ".mov", ".avi", ".mkv", ".webm"}
        ]
        if own_rec_dir.is_dir()
        else []
    )

    if not available_rows:
        print("No real INCLUDE test videos found on disk.", file=sys.stderr)
        return 2

    print(f"Found {len(available_rows)} real INCLUDE test videos on disk (total test_include={len(test_df)}).", flush=True)

    video_records: list[dict[str, object]] = []
    failed_videos: list[dict[str, object]] = []
    p27_native_clips: list[np.ndarray] = []
    p27_120_clips: list[np.ndarray] = []
    feat654_clips: list[np.ndarray] = []
    y_true: list[int] = []

    with MediaPipeHolisticExtractor(mp_model, video_mode=False) as extractor:
        for idx, row in enumerate(available_rows, start=1):
            fp = str(row["FilePath"])
            raw_word = str(row["Word"])
            norm_word = map_openhands_word_to_cedalion_gloss(raw_word)
            true_id = norm_gloss_to_id[norm_word]
            vid_path = videos_dir / fp
            npz_path = landmarks_dir / Path(fp).with_suffix(".npz")

            # Verify OpenCV video decode properties explicitly
            cap = cv2.VideoCapture(str(vid_path))
            if not cap.isOpened():
                cap.release()
                failed_videos.append({"file_path": fp, "reason": "cv2_open_failed"})
                continue
            width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
            height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
            cap.release()

            res = extract_video_to_npz(vid_path, npz_path, extractor, skip_existing=not args.overwrite_npz)
            if res.status not in {"extracted", "skipped_existing"}:
                failed_videos.append({"file_path": fp, "reason": f"extraction_{res.status}"})
                continue

            raw = RawLandmarkSequence.load_npz(npz_path)
            t_len = int(len(raw.timestamps_ms))
            if t_len == 0:
                failed_videos.append({"file_path": fp, "reason": "zero_extracted_frames"})
                continue

            feat654, _ = build_temporal_features(raw)
            p75 = raw_sequence_to_openhands_75(raw)
            p27_native = select_and_normalize_openhands_27(p75, num_frames=None)
            p27_120 = select_and_normalize_openhands_27(p75, num_frames=120)

            non_finite_name = next(
                (
                    name_t
                    for name_t, arr in (
                        ("feat654", feat654),
                        ("p75", p75),
                        ("p27_native", p27_native),
                        ("p27_120", p27_120),
                    )
                    if not np.isfinite(arr).all()
                ),
                None,
            )
            if non_finite_name is not None:
                failed_videos.append({"file_path": fp, "reason": f"non_finite_{non_finite_name}"})
                continue

            valid_sums = raw.valid_mask.sum(axis=0).tolist()
            p27_native_clips.append(p27_native)
            p27_120_clips.append(p27_120)
            feat654_clips.append(feat654)
            y_true.append(true_id)

            video_records.append(
                {
                    "file_path": fp,
                    "category": str(row["Category"]),
                    "raw_word": raw_word,
                    "normalized_gloss": norm_word,
                    "true_class_id": true_id,
                    "in_include50_test": fp in test50_paths,
                    "resolution": f"{width}x{height}",
                    "extracted_frames": t_len,
                    "extraction_status": res.status,
                    "valid_pose_frames": int(valid_sums[0]),
                    "valid_left_hand_frames": int(valid_sums[1]),
                    "valid_right_hand_frames": int(valid_sums[2]),
                    "valid_face_frames": int(valid_sums[3]),
                    "npz_path": str(npz_path),
                }
            )
            if idx % 8 == 0:
                gc.collect()
            print(f"Preprocessed [{idx}/{len(available_rows)}] {fp} (T={t_len}, valid={valid_sums})", flush=True)

    # A. OpenHands SL-GCN evaluation (native T per config.yaml + T=120 ablation)
    runner = OpenHandsSubprocessRunner(oh_py, slgcn_cfg, slgcn_ckpt)
    print("Running OpenHands include_slgcn batch inference (native frame counts)...", flush=True)
    slgcn_native_out = runner.predict_batch_pose27(p27_native_clips, top_k=5)
    logits_native = np.asarray(slgcn_native_out["logits"], dtype=np.float32)

    subset_metrics_native = compute_subset_classification_report(y_true, logits_native, id_to_display_gloss)
    full263_metrics_native = compute_isolated_metrics(y_true, logits_native, num_classes=263)
    full263_metrics_native.pop("confusion_matrix", None)

    print("Running OpenHands include_slgcn batch inference (T=120 uniform subsampling ablation)...", flush=True)
    slgcn_120_out = runner.predict_batch_pose27(p27_120_clips, top_k=5)
    logits_120 = np.asarray(slgcn_120_out["logits"], dtype=np.float32)
    subset_metrics_120 = compute_subset_classification_report(y_true, logits_120, id_to_display_gloss)

    for i, rec in enumerate(video_records):
        top_ids = slgcn_native_out["top_indices"][i]
        top_probs = slgcn_native_out["top_probs"][i]
        rec["slgcn_native_top1_pred"] = id_to_display_gloss[top_ids[0]]
        rec["slgcn_native_top1_prob"] = top_probs[0]
        rec["slgcn_native_top1_correct"] = top_ids[0] == rec["true_class_id"]
        rec["slgcn_native_top3_correct"] = rec["true_class_id"] in top_ids[:3]
        rec["slgcn_native_top5"] = [[id_to_display_gloss[cid], prob] for cid, prob in zip(top_ids, top_probs)]
        rec["slgcn_native_infer_ms"] = slgcn_native_out["infer_ms_per_clip"][i]

    # B. CedalionCTCTransformer real-video hardware forward benchmark (no trained weights exist)
    ced_ckpts = list((dd / "models").rglob("*.pt")) + list(Path(".").rglob("*.pt"))
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    t0 = time.perf_counter()
    ced_cfg = ModelConfig(arch="transformer", num_classes=265, d_model=256, nhead=4, num_layers=4, dim_feedforward=512)
    ced_model = build_model(ced_cfg).to(device).eval()
    ced_load_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    if device.type == "cuda":
        torch.cuda.reset_peak_memory_stats(device)
    ced_infer_ms: list[float] = []
    ced_shapes_ok = True
    with torch.no_grad():
        for feat in feat654_clips:
            x = torch.tensor(feat, dtype=torch.float32, device=device).unsqueeze(0)
            l = torch.tensor([feat.shape[0]], dtype=torch.long, device=device)
            if device.type == "cuda":
                torch.cuda.synchronize(device)
            t1 = time.perf_counter()
            out = ced_model(x, l)
            if device.type == "cuda":
                torch.cuda.synchronize(device)
            ced_infer_ms.append(round((time.perf_counter() - t1) * 1000.0, 2))
            logits_ced = out["isolated_logits"]
            if logits_ced.shape[-1] != 265 or not torch.isfinite(logits_ced).all():
                ced_shapes_ok = False
    ced_vram_mb = round((torch.cuda.max_memory_allocated(device) / (1024**2)) if device.type == "cuda" else 0.0, 2)

    report = {
        "evaluation_scope": "smoke_evaluation" if len(video_records) < len(test_df) else "full_test_split",
        "total_official_include_test_videos": int(len(test_df)),
        "real_videos_discovered": len(available_rows),
        "real_videos_evaluated": len(video_records),
        "real_videos_failed_or_skipped": len(failed_videos),
        "failed_videos": failed_videos,
        "train_test_overlap_count": 0,
        "own_recordings_found": len(own_media),
        "own_recordings_status": "blocked_zero_labelled_user_recordings_on_disk" if not own_media else "present",
        "openhands_slgcn_native": {
            "checkpoint": str(slgcn_ckpt),
            "preprocessing": "PoseSelect(minimal_27) -> CenterAndScaleNormalize(shoulder, scale=1) [native T per config.yaml]",
            "device": slgcn_native_out["device"],
            "load_ms": slgcn_native_out["load_ms"],
            "mean_infer_ms": round(float(np.mean(slgcn_native_out["infer_ms_per_clip"])), 2),
            "max_infer_ms": round(float(np.max(slgcn_native_out["infer_ms_per_clip"])), 2),
            "peak_vram_mb": slgcn_native_out["peak_vram_mb"],
            "subset_metrics": subset_metrics_native,
            "full_263_macro_metrics": full263_metrics_native,
        },
        "openhands_slgcn_uniform_120_ablation": {
            "preprocessing": "PoseSelect(minimal_27) -> PoseUniformSubsampling(120) -> CenterAndScaleNormalize(shoulder, scale=1)",
            "subset_metrics": {
                k: subset_metrics_120[k]
                for k in ("num_samples", "top1_accuracy", "top3_accuracy", "macro_precision", "macro_recall", "macro_f1", "weighted_f1")
            },
        },
        "cedalion_ctc_transformer": {
            "trained_checkpoints_on_disk": [str(p) for p in ced_ckpts],
            "accuracy_comparison_status": "not_comparable_no_trained_cedalion_include_checkpoint_on_disk",
            "params": sum(p.numel() for p in ced_model.parameters()),
            "device": str(device),
            "load_ms": ced_load_ms,
            "mean_infer_ms": round(float(np.mean(ced_infer_ms)), 2),
            "max_infer_ms": round(float(np.max(ced_infer_ms)), 2),
            "peak_vram_mb": ced_vram_mb,
            "real_feature_forward_all_finite": ced_shapes_ok,
        },
        "per_video_results": video_records,
    }

    args.output_json.parent.mkdir(parents=True, exist_ok=True)
    args.output_json.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"Saved Phase 4B report to {args.output_json}")
    print(
        json.dumps(
            {
                "real_videos_evaluated": len(video_records),
                "slgcn_native_top1": subset_metrics_native["top1_accuracy"],
                "slgcn_native_top3": subset_metrics_native["top3_accuracy"],
                "slgcn_native_macro_f1": subset_metrics_native["macro_f1"],
                "slgcn_120_top1": subset_metrics_120["top1_accuracy"],
                "slgcn_120_top3": subset_metrics_120["top3_accuracy"],
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
