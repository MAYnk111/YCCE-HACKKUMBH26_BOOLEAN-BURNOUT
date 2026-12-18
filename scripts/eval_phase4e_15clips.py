"""Phase 4E read-only evaluation of updated OpenHands + safety calibration on the 15 held-out INCLUDE Electronics test clips.

Does NOT modify checkpoint weights, tune thresholds on test clips, or disturb the live demo at 127.0.0.1:8767.
"""

from __future__ import annotations

import json
import os
import statistics
import tempfile
import time
from pathlib import Path

import numpy as np
import pandas as pd

from cedalion.data.loaders import normalize_include_label
from cedalion.language.gloss_reconstructor import GlossReconstructor
from cedalion.ml.clinical_recognition import ClinicalRecognitionPipeline
from cedalion.ml.metrics import compute_subset_classification_report
from cedalion.vision.extractor import MediaPipeHolisticExtractor
from cedalion.vision.features import RawLandmarkSequence
from cedalion.vision.pipeline import extract_video_to_npz


def main() -> int:
    data_dir = Path(os.environ.get("CEDALION_DATA_DIR", r"C:\Users\ADMIN\cedalion_data"))
    mp_model = data_dir / "models" / "mediapipe" / "holistic_landmarker.task"
    test_csv = data_dir / "models" / "openhands" / "include_metadata" / "Train_Test_Split" / "test_include.csv"
    train_csv = data_dir / "models" / "openhands" / "include_metadata" / "Train_Test_Split" / "train_include.csv"
    train_paths = set(pd.read_csv(train_csv)["FilePath"].astype(str))
    test_df = pd.read_csv(test_csv)

    all_test: list[tuple[str, str, Path]] = []
    for _, row in test_df.iterrows():
        fp = str(row["FilePath"])
        vp = data_dir / "include" / "videos" / fp
        if vp.is_file():
            assert fp not in train_paths, f"Train/test leakage detected for {fp}!"
            all_test.append((fp, str(row["Word"]), vp))

    if not all_test:
        print("No local INCLUDE held-out test clips found.")
        return 1

    pipe = ClinicalRecognitionPipeline(GlossReconstructor(), data_dir=data_dir)
    if not pipe.is_ready:
        print("OpenHands pipeline unavailable.")
        return 1

    extractor = MediaPipeHolisticExtractor(model_path=mp_model, video_mode=True)
    y_true: list[int] = []
    logits_rows: list[np.ndarray] = []
    per_clip: list[dict[str, object]] = []
    gloss_to_id = {normalize_include_label(g).upper(): i for i, g in enumerate(pipe._gloss_list)}
    id_to_name = {i: normalize_include_label(g).upper() for i, g in enumerate(pipe._gloss_list)}

    try:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            landmarks_dir = data_dir / "include" / "landmarks" / "test"
            for idx, (rel_fp, raw_word, vp) in enumerate(all_test):
                cached_npz = landmarks_dir / Path(rel_fp).with_suffix(".npz")
                if cached_npz.is_file():
                    raw_seq = RawLandmarkSequence.load_npz(cached_npz)
                else:
                    npz_out = tmp_dir / f"clip_{idx}.npz"
                    extract_video_to_npz(vp, npz_out, extractor)
                    raw_seq = RawLandmarkSequence.load_npz(npz_out)

                t0 = time.perf_counter()
                out = pipe.recognize_raw_sequence(raw_seq, top_k=5)
                lat = round((time.perf_counter() - t0) * 1000.0, 2)

                true_gloss = normalize_include_label(raw_word).upper()
                true_id = gloss_to_id[true_gloss]
                y_true.append(true_id)

                row = np.full(len(pipe._gloss_list), -1e4, dtype=np.float32)
                for cand in out.top_predictions:
                    cid = gloss_to_id.get(cand.canonical_gloss)
                    if cid is not None:
                        row[cid] = float(cand.confidence)
                logits_rows.append(row)

                p1 = out.top_predictions[0].confidence if out.top_predictions else 0.0
                p2 = out.top_predictions[1].confidence if len(out.top_predictions) > 1 else 0.0
                per_clip.append(
                    {
                        "relative_path": rel_fp,
                        "ground_truth": true_gloss,
                        "predicted": out.recognized_sign,
                        "correct_top1": out.recognized_sign == true_gloss,
                        "correct_top3": true_gloss in [p.canonical_gloss for p in out.top_predictions[:3]],
                        "confidence": out.confidence,
                        "top1_top2_margin": round(p1 - p2, 4),
                        "clinical_mapping_status": out.clinical_mapping_status,
                        "needs_confirmation": out.needs_confirmation,
                        "frames_processed": out.frames_processed,
                        "valid_hand_frames": out.valid_hand_frames,
                        "latency_ms": lat,
                        "top3": [{"gloss": p.canonical_gloss, "conf": p.confidence} for p in out.top_predictions[:3]],
                    }
                )
    finally:
        extractor.close()
        pipe.close()

    report = compute_subset_classification_report(y_true, np.vstack(logits_rows), id_to_name)
    confs = [c["confidence"] for c in per_clip]
    margins = [c["top1_top2_margin"] for c in per_clip]
    lats = [c["latency_ms"] for c in per_clip]
    summary = {
        "evaluation_scope": "15 held-out AI4Bharat INCLUDE non-clinical Electronics test clips ONLY (small nonclinical eval; pretrained SL-GCN weights untouched)",
        "clip_count": len(per_clip),
        "metrics": report,
        "confidence_min": round(min(confs), 4),
        "confidence_mean": round(statistics.mean(confs), 4),
        "margin_min": round(min(margins), 4),
        "margin_mean": round(statistics.mean(margins), 4),
        "needs_confirmation_count": sum(1 for c in per_clip if c["needs_confirmation"]),
        "mean_recognition_latency_ms": round(statistics.mean(lats), 2),
        "per_clip": per_clip,
    }
    out_path = Path("data/audits/phase4e_15clips_eval.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "per_clip"}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
