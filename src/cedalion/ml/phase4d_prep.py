"""Phase 4D dataset audit, signer-independent splitting, and CTC feature validation."""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

from cedalion.data.isl_csltr import (
    SIGNER_PATTERN,
    VIDEO_EXTS,
    parse_isl_csltr_annotations,
    validate_video_readable,
)
from cedalion.data.schemas import DatasetSampleRecord
from cedalion.data.splitting import build_signer_independent_splits, check_leakage, detect_content_duplicates
from cedalion.ml.vocabulary import BLANK_ID, SignVocabulary
from cedalion.vision.constants import UNIFIED_FEAT_DIM
from cedalion.vision.features import RawLandmarkSequence, build_temporal_features

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp"}


def _inspect_annotation_tables(raw_dir: Path) -> dict[str, object]:
    """Inspect CSV/XLSX annotation schemas, row counts, and timestamp column presence."""
    tables: list[dict[str, object]] = []
    timestamp_columns_found: set[str] = set()
    annotated_video_keys: dict[str, dict[str, object]] = {}

    for table_path in sorted(raw_dir.rglob("*")):
        if not table_path.is_file():
            continue
        ext = table_path.suffix.lower()
        df: pd.DataFrame | None = None
        if ext == ".csv":
            df = pd.read_csv(table_path)
        elif ext in {".xlsx", ".xls"}:
            df = pd.read_excel(table_path)
        if df is None:
            continue

        cols = [str(c) for c in df.columns]
        cols_lower = {c.strip().lower(): c for c in cols}
        ts_cols = [c for c in cols if any(k in c.lower() for k in ("start", "end", "timestamp", "time", "duration"))]
        timestamp_columns_found.update(ts_cols)

        path_col = next((cols_lower[k] for k in ("file", "filepath", "video", "video_path", "filename") if k in cols_lower), None)
        if path_col and not df.empty:
            for _, row in df.iterrows():
                key = Path(str(row[path_col])).name.lower()
                annotated_video_keys[key] = {col: (None if pd.isna(row[col]) else str(row[col])) for col in cols}

        tables.append(
            {
                "path": table_path.relative_to(raw_dir).as_posix(),
                "rows": int(len(df)),
                "columns": cols,
                "timestamp_columns": ts_cols,
            }
        )

    return {
        "tables": tables,
        "table_count": len(tables),
        "timestamp_columns_found": sorted(timestamp_columns_found),
        "has_word_timestamps": len(timestamp_columns_found) > 0,
        "annotated_row_count": len(annotated_video_keys),
    }


def _scan_word_level_images(raw_dir: Path) -> dict[str, object]:
    """Count word-level image files and infer class folder labels where available."""
    img_paths = [p for p in sorted(raw_dir.rglob("*")) if p.is_file() and p.suffix.lower() in IMAGE_EXTS]
    label_counts = Counter(p.parent.name for p in img_paths)
    return {
        "word_image_count": len(img_paths),
        "word_image_classes": len(label_counts),
        "top_word_image_labels": dict(label_counts.most_common(20)),
    }


def audit_and_split_isl_csltr(
    raw_dir: Path,
    *,
    held_out_include_paths: set[str] | None = None,
    val_ratio: float = 0.15,
    test_ratio: float = 0.20,
) -> dict[str, object]:
    """Audit extracted ISL-CSLTR files and construct signer-independent video-level splits."""
    if not raw_dir.is_dir():
        return {
            "status": "missing_raw_dir",
            "raw_dir": str(raw_dir),
            "usable_video_count": 0,
            "corrupt_or_missing_videos": [],
            "split_status": "blocked",
            "records": [],
        }

    ann_info = _inspect_annotation_tables(raw_dir)
    img_info = _scan_word_level_images(raw_dir)
    parsed = parse_isl_csltr_annotations(raw_dir)

    video_paths = [Path(str(item["video_path"])) for item in parsed]
    dup_groups = detect_content_duplicates([p for p in video_paths if p.is_file()])

    decoded_ok: list[dict[str, object]] = []
    corrupt_videos: list[dict[str, object]] = []
    sentence_counts: Counter[str] = Counter()
    signer_counts: Counter[str] = Counter()

    for item in parsed:
        vp = Path(str(item["video_path"]))
        chk = validate_video_readable(vp)
        signer = str(item.get("signer_id") or "") or None
        orig_ann = str(item.get("original_annotation") or "").strip()
        gloss_seq = [str(g).upper() for g in item.get("canonical_annotation", []) if str(g).strip()]
        record_dict = {
            **item,
            "signer_id": signer,
            "canonical_annotation": gloss_seq,
            "frame_count": chk.frame_count,
            "fps": round(chk.fps, 2),
            "resolution": f"{chk.width}x{chk.height}" if chk.width and chk.height else "0x0",
            "video_quality_status": chk.status,
            "split": "unassigned",
        }
        if not chk.readable:
            corrupt_videos.append(record_dict)
            continue
        decoded_ok.append(record_dict)
        sentence_counts[orig_ann] += 1
        signer_counts[signer or "UNKNOWN_SIGNER"] += 1

    dataset_samples: list[DatasetSampleRecord] = []
    all_have_signers = bool(decoded_ok) and all(bool(r["signer_id"]) for r in decoded_ok)
    unique_signers = sorted({str(r["signer_id"]) for r in decoded_ok if r["signer_id"]})

    split_status = "blocked"
    split_reason = ""
    leakage_dict: dict[str, object] | None = None

    if not decoded_ok:
        split_reason = "No readable videos found."
    elif not all_have_signers:
        missing_n = sum(1 for r in decoded_ok if not r["signer_id"])
        split_reason = f"{missing_n} usable video(s) lack verified signer_id metadata."
    elif len(unique_signers) < 3:
        split_reason = f"Need >=3 signers for train/val/test signer-independent splits; found {len(unique_signers)}."
    else:
        for r in decoded_ok:
            rel = Path(str(r["video_path"])).relative_to(raw_dir).as_posix()
            dataset_samples.append(
                DatasetSampleRecord(
                    dataset="isl_csltr",
                    subset="sentences",
                    split="train",
                    label=" ".join(r["canonical_annotation"]) or str(r["original_annotation"]),
                    parent_category=str(r["original_annotation"]),
                    sample_id=str(r["recording_id"]),
                    relative_path=rel,
                    signer_id=str(r["signer_id"]),
                    file_exists=True,
                )
            )
        assigned = build_signer_independent_splits(dataset_samples, val_ratio=val_ratio, test_ratio=test_ratio)
        leak = check_leakage("isl_csltr", assigned, held_out_paths=held_out_include_paths)
        split_by_id = {s.sample_id: s.split for s in assigned}
        for r in decoded_ok:
            r["split"] = split_by_id[str(r["recording_id"])]
        split_status = "ready" if leak.passed else "failed_leakage_check"
        split_reason = "Signer-independent splits verified." if leak.passed else "; ".join(leak.notes)
        leakage_dict = leak.model_dump()

    split_counts = Counter(str(r["split"]) for r in decoded_ok)
    split_signers: dict[str, list[str]] = defaultdict(list)
    for r in decoded_ok:
        if r["signer_id"] and str(r["signer_id"]) not in split_signers[str(r["split"])]:
            split_signers[str(r["split"])].append(str(r["signer_id"]))

    return {
        "status": "audited",
        "raw_dir": str(raw_dir),
        "annotations": ann_info,
        "word_images": img_info,
        "total_videos_found": len(parsed),
        "usable_video_count": len(decoded_ok),
        "corrupt_or_missing_count": len(corrupt_videos),
        "corrupt_or_missing_videos": corrupt_videos,
        "unique_sentence_count": len(sentence_counts),
        "sentence_distribution": dict(sentence_counts),
        "signer_distribution": dict(signer_counts),
        "duplicate_content_groups": len(dup_groups),
        "duplicate_hashes": dup_groups,
        "split_status": split_status,
        "split_reason": split_reason,
        "split_counts": dict(split_counts),
        "split_signers": {k: sorted(v) for k, v in split_signers.items()},
        "leakage_report": leakage_dict,
        "records": decoded_ok,
    }


def validate_ctc_feature_manifest(
    manifest_path: Path,
    *,
    subsample: int = 2,
    min_target_len: int = 1,
    held_out_video_paths: set[str] | None = None,
) -> dict[str, object]:
    """Validate extracted .npz landmark sequences, gloss IDs, CTC lengths, and zero split leakage."""
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    vocab = SignVocabulary(tokens=data.get("vocab", []))
    samples = data.get("samples", [])
    held_out = {p.replace("\\", "/").lower() for p in (held_out_video_paths or set())}

    issues: list[dict[str, object]] = []
    split_videos: dict[str, set[str]] = defaultdict(set)
    split_signers: dict[str, set[str]] = defaultdict(set)
    valid_count = 0

    for item in samples:
        sid = str(item.get("sample_id", "unknown"))
        split = str(item.get("split", "unassigned"))
        npz_path = Path(str(item["npz_path"]))
        signer = str(item["signer_id"]) if item.get("signer_id") else None
        vid = str(item.get("video_path", "")).replace("\\", "/").lower()

        if vid:
            split_videos[split].add(vid)
            if split in {"train", "val"} and any(vid == h or vid.endswith(h) for h in held_out):
                issues.append({"sample_id": sid, "error": f"held_out_test_leakage:{vid}"})
        if signer:
            split_signers[split].add(signer)

        glosses = [str(g).upper().strip() for g in item.get("gloss_sequence", []) if str(g).strip()]
        for g in glosses:
            vocab.add_token(g)
        target_ids = vocab.encode(glosses)

        if len(target_ids) < min_target_len or any(tid == BLANK_ID for tid in target_ids):
            issues.append({"sample_id": sid, "error": "invalid_or_empty_target_ids"})
            continue

        if not npz_path.is_file():
            issues.append({"sample_id": sid, "error": f"missing_npz:{npz_path}"})
            continue

        raw = RawLandmarkSequence.load_npz(npz_path)
        feats, _ = build_temporal_features(raw, include_velocity=True)
        if feats.ndim != 2 or feats.shape[1] != UNIFIED_FEAT_DIM or feats.shape[0] <= 0:
            issues.append({"sample_id": sid, "error": f"invalid_feature_shape:{list(feats.shape)}"})
            continue
        if not np.all(np.isfinite(feats)):
            issues.append({"sample_id": sid, "error": "non_finite_features"})
            continue

        t_in = int(feats.shape[0])
        t_out = (t_in + 1) // 2 if subsample == 2 else t_in
        if t_out < len(target_ids):
            issues.append(
                {
                    "sample_id": sid,
                    "error": f"ctc_length_too_short:t_out={t_out}<target_len={len(target_ids)}",
                }
            )
            continue

        valid_count += 1

    path_overlaps = {
        "train_val": len(split_videos["train"] & split_videos["val"]),
        "train_test": len(split_videos["train"] & split_videos["test"]),
        "val_test": len(split_videos["val"] & split_videos["test"]),
    }
    signer_overlaps = {
        "train_val": len(split_signers["train"] & split_signers["val"]),
        "train_test": len(split_signers["train"] & split_signers["test"]),
        "val_test": len(split_signers["val"] & split_signers["test"]),
    }
    if any(path_overlaps.values()):
        issues.append({"sample_id": "__split__", "error": f"video_overlap:{path_overlaps}"})
    if any(signer_overlaps.values()):
        issues.append({"sample_id": "__split__", "error": f"signer_overlap:{signer_overlaps}"})

    return {
        "manifest_path": str(manifest_path),
        "total_samples": len(samples),
        "valid_samples": valid_count,
        "issue_count": len(issues),
        "issues": issues,
        "vocab_size": vocab.num_classes,
        "path_overlaps": path_overlaps,
        "signer_overlaps": signer_overlaps,
        "passed": len(issues) == 0 and valid_count == len(samples) and len(samples) > 0,
    }
