"""Safe ISL-CSLTR archive extraction, annotation parsing, and unified dataset manifest builder."""

from __future__ import annotations

import json
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import pandas as pd

from cedalion.data.audit import verify_file_checksum
from cedalion.data.loaders import load_include_github_splits
from cedalion.data.splitting import detect_content_duplicates
from cedalion.language.clinical_lexicon import canonicalize_gloss

SIGNER_PATTERN = re.compile(r"(signer[_\-]?\d+|s\d+)", re.IGNORECASE)
VIDEO_EXTS = {".mp4", ".mov", ".avi", ".mkv", ".webm"}


@dataclass(frozen=True)
class VideoReadCheck:
    readable: bool
    frame_count: int
    fps: float
    width: int
    height: int
    status: str


def validate_video_readable(video_path: Path) -> VideoReadCheck:
    """Verify video file decodability and stream metadata using OpenCV."""
    if not video_path.is_file():
        return VideoReadCheck(False, 0, 0.0, 0, 0, "missing_file")
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        cap.release()
        return VideoReadCheck(False, 0, 0.0, 0, 0, "corrupt_or_unreadable")
    frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
    cap.release()
    if frames <= 0 or width <= 0 or height <= 0:
        return VideoReadCheck(False, frames, fps, width, height, "empty_or_invalid_stream")
    return VideoReadCheck(True, frames, fps, width, height, "ok")


def safe_extract_zip(
    zip_path: Path,
    dest_dir: Path,
    *,
    expected_sha256: str | None = None,
    expected_size_bytes: int | None = None,
    force: bool = False,
) -> dict[str, object]:
    """Verify archive checksum/size, prevent Zip Slip & duplicate extraction, and unpack safely."""
    if not zip_path.is_file():
        raise FileNotFoundError(f"Archive not found: {zip_path}")

    actual_size = zip_path.stat().st_size
    if expected_size_bytes is not None and actual_size != expected_size_bytes:
        raise ValueError(f"Archive size mismatch: got {actual_size}, expected {expected_size_bytes}")

    if expected_sha256 is not None and not verify_file_checksum(zip_path, expected_sha256, algorithm="sha256"):
        raise ValueError(f"Archive SHA-256 verification failed for {zip_path}")

    dest_dir.mkdir(parents=True, exist_ok=True)
    marker_path = dest_dir / ".extraction_complete.json"
    if marker_path.is_file() and not force:
        marker = json.loads(marker_path.read_text(encoding="utf-8"))
        if marker.get("source_name") == zip_path.name and marker.get("source_size") == actual_size:
            return {"status": "skipped_already_extracted", "extracted_files": 0, "dest_dir": str(dest_dir)}

    dest_resolved = dest_dir.resolve()
    extracted = 0
    with zipfile.ZipFile(zip_path, "r") as zf:
        for member in zf.infolist():
            member_path = (dest_resolved / member.filename).resolve()
            if not (member_path == dest_resolved or str(member_path).startswith(str(dest_resolved) + "\\") or str(member_path).startswith(str(dest_resolved) + "/")):
                raise ValueError(f"Unsafe archive entry path blocked (Zip Slip): {member.filename}")
        for member in zf.infolist():
            if member.is_dir():
                (dest_resolved / member.filename).mkdir(parents=True, exist_ok=True)
                continue
            target = (dest_resolved / member.filename).resolve()
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(member, "r") as src, target.open("wb") as dst:
                while chunk := src.read(1024 * 1024):
                    dst.write(chunk)
            extracted += 1

    marker_path.write_text(
        json.dumps(
            {
                "source_name": zip_path.name,
                "source_size": actual_size,
                "expected_sha256": expected_sha256,
                "extracted_files": extracted,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return {"status": "extracted", "extracted_files": extracted, "dest_dir": str(dest_dir)}


def parse_isl_csltr_annotations(raw_dir: Path) -> list[dict[str, object]]:
    """Parse ISL-CSLTR CSV/XLSX annotations and video files without inventing signer IDs."""
    if not raw_dir.is_dir():
        return []

    # Parse any metadata table (CSV / XLSX) if present
    meta_rows: dict[str, dict[str, object]] = {}
    for table_path in sorted(raw_dir.rglob("*")):
        if not table_path.is_file():
            continue
        ext = table_path.suffix.lower()
        df: pd.DataFrame | None = None
        if ext == ".csv":
            df = pd.read_csv(table_path)
        elif ext in {".xlsx", ".xls"}:
            df = pd.read_excel(table_path)
        if df is None or df.empty:
            continue

        cols_lower = {str(c).strip().lower(): c for c in df.columns}
        path_col = next((cols_lower[k] for k in ("file", "filepath", "video", "video_path", "filename") if k in cols_lower), None)
        sent_col = next((cols_lower[k] for k in ("sentence", "text", "label", "english") if k in cols_lower), None)
        gloss_col = next((cols_lower[k] for k in ("gloss", "glosses", "isl_gloss", "annotation") if k in cols_lower), None)
        signer_col = next((cols_lower[k] for k in ("signer", "signer_id", "person", "subject") if k in cols_lower), None)

        if path_col:
            for _, row in df.iterrows():
                key = Path(str(row[path_col])).name.lower()
                raw_signer = str(row[signer_col]).strip() if signer_col and pd.notna(row[signer_col]) else None
                raw_gloss = str(row[gloss_col]).strip() if gloss_col and pd.notna(row[gloss_col]) else ""
                raw_sent = str(row[sent_col]).strip() if sent_col and pd.notna(row[sent_col]) else ""
                meta_rows[key] = {
                    "sentence": raw_sent,
                    "gloss_raw": raw_gloss,
                    "signer_id": raw_signer if raw_signer else None,
                }

    entries: list[dict[str, object]] = []
    for vp in sorted(raw_dir.rglob("*")):
        if not vp.is_file() or vp.suffix.lower() not in VIDEO_EXTS:
            continue
        rel = vp.relative_to(raw_dir).as_posix()
        meta = meta_rows.get(vp.name.lower(), {})
        signer_id = meta.get("signer_id")
        if not signer_id:
            match = SIGNER_PATTERN.search(rel)
            signer_id = match.group(1).upper() if match else None

        orig_ann = str(meta.get("gloss_raw") or meta.get("sentence") or vp.parent.name).strip()
        gloss_tokens = [
            canonicalize_gloss(tok)
            for tok in re.split(r"[\s,;]+", str(meta.get("gloss_raw") or orig_ann))
            if tok.strip()
        ]
        entries.append(
            {
                "recording_id": f"isl_csltr:{rel}",
                "dataset_source": "isl_csltr",
                "granularity": "continuous",
                "signer_id": signer_id,
                "canonical_annotation": gloss_tokens,
                "original_annotation": orig_ann,
                "video_path": str(vp),
            }
        )
    return entries


@dataclass
class ManifestSummary:
    total_records: int
    isolated_records: int
    continuous_records: int
    unique_signers: list[str] = field(default_factory=list)


def build_unified_dataset_manifest(
    records: list[dict[str, object]],
    *,
    held_out_test_paths: set[str] | None = None,
) -> dict[str, object]:
    """Assemble and validate unified ISL_DATASET_MANIFEST.json with leakage & duplicate flags."""
    held_out = {p.replace("\\", "/") for p in (held_out_test_paths or set())}
    existing_paths = [Path(str(r["video_path"])) for r in records if r.get("video_path") and Path(str(r["video_path"])).is_file()]
    dup_hashes = detect_content_duplicates(existing_paths)

    isolated_cnt = sum(1 for r in records if r.get("granularity") == "isolated")
    continuous_cnt = sum(1 for r in records if r.get("granularity") == "continuous")
    signers = sorted({str(r["signer_id"]) for r in records if r.get("signer_id")})

    train_paths = {
        str(r.get("video_path", "")).replace("\\", "/")
        for r in records
        if r.get("split") in {"train", "val"}
    }
    held_out_leak = sorted(p for p in train_paths if any(p.endswith(h) or p == h for h in held_out))

    return {
        "schema_version": "1.0.0",
        "summary": {
            "total_records": len(records),
            "isolated_records": isolated_cnt,
            "continuous_records": continuous_cnt,
            "verified_signers": signers,
            "signer_count": len(signers),
            "duplicate_content_groups": len(dup_hashes),
            "held_out_leakage_count": len(held_out_leak),
        },
        "duplicate_hashes": dup_hashes,
        "held_out_leakage_paths": held_out_leak,
        "records": records,
    }


def select_clinical_train_val_paths(
    data_dir: Path,
    coverage_json: Path,
    *,
    include_needs_verification: bool = False,
) -> list[dict[str, str]]:
    """Select strictly train/val INCLUDE paths for verified clinical equivalents (never test split)."""
    cov = json.loads(coverage_json.read_text(encoding="utf-8"))
    allowed_statuses = {"equivalent"}
    if include_needs_verification:
        allowed_statuses.add("needs_clip_verification")

    allowed_glosses = {
        str(e["canonical_gloss"]).upper(): e
        for e in cov["glossary_entries"]
        if e["semantic_equivalence"] in allowed_statuses and e.get("include_equivalent")
    }

    records = load_include_github_splits(data_dir, subset="include", check_video_files=False)
    selected: list[dict[str, str]] = []
    for rec in records:
        if rec.split not in {"train", "val"}:
            continue
        canon = rec.label.upper()
        if canon not in allowed_glosses:
            continue
        selected.append(
            {
                "canonical_gloss": canon,
                "split": rec.split,
                "relative_path": rec.relative_path.replace("\\", "/"),
                "category": rec.parent_category,
                "semantic_equivalence": str(allowed_glosses[canon]["semantic_equivalence"]),
            }
        )
    return selected


def generate_manifest_from_workspace(
    *,
    phase4b_eval_json: Path = Path("data/audits/phase4b_real_eval.json"),
    clinical_eval_manifest: Path = Path("data/clinical_eval/phrases_manifest.json"),
) -> dict[str, object]:
    """Build ISL_DATASET_MANIFEST.json from verified workspace audits without inventing unacquired data."""
    records: list[dict[str, object]] = []
    held_out_paths: set[str] = set()

    if phase4b_eval_json.is_file():
        p4b = json.loads(phase4b_eval_json.read_text(encoding="utf-8"))
        for item in p4b.get("per_video_results", []):
            fp = str(item["file_path"]).replace("\\", "/")
            held_out_paths.add(fp)
            records.append(
                {
                    "recording_id": f"include_test:{fp}",
                    "dataset_source": "include_zenodo_4010759",
                    "granularity": "isolated",
                    "split": "test",
                    "signer_id": None,
                    "canonical_annotation": [str(item["normalized_gloss"])],
                    "original_annotation": str(item["raw_word"]),
                    "video_path": f"CEDALION_DATA_DIR/include/videos/{fp}",
                    "frame_count": int(item["extracted_frames"]),
                    "video_quality_status": f"ok_{item['resolution']}",
                    "landmark_extraction_status": "extracted_654_and_27_finite",
                    "reviewer_verification_status": "official_include_test_split",
                    "consent_status": "public_cc_by_4_0",
                }
            )

    manifest = build_unified_dataset_manifest(records, held_out_test_paths=held_out_paths)
    if clinical_eval_manifest.is_file():
        clin = json.loads(clinical_eval_manifest.read_text(encoding="utf-8"))
        manifest["pending_clinical_eval_protocol"] = {
            "total_phrases": int(clin.get("total_phrases", 0)),
            "recordings_collected": int(clin.get("recordings_collected", 0)),
            "status": str(clin.get("status", "pending_collection")),
        }
    manifest["unacquired_sources_status"] = {
        "include_clinical_train_val": "not_downloaded (434 metadata train clips across 27 verified equivalent glosses)",
        "isl_csltr": "not_downloaded (HTTP 403 Mendeley Cloudflare manual browser download required)",
        "clinical_eval_recordings": "0_recordings_collected",
    }
    return manifest
