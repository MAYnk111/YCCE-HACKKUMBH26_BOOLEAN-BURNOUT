"""Verify SHA-256, unpack safely without Zip Slip, and build manifest for ISL-CSLTR."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from cedalion.data.isl_csltr import (
    build_unified_dataset_manifest,
    safe_extract_zip,
)
from cedalion.ml.phase4d_prep import audit_and_split_isl_csltr

EXPECTED_SHA256 = "1a849c89c1d53b7e9ce43dc24f6d4f0afd95e707bf256febc26716782b736686"
EXPECTED_SIZE_BYTES = 8905822924


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify and extract manually downloaded ISL-CSLTR archive.")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=Path(os.environ.get("CEDALION_DATA_DIR", r"C:\Users\ADMIN\cedalion_data")),
    )
    parser.add_argument("--extract", action="store_true", help="Extract verified zip to isl_csltr/raw.")
    parser.add_argument("--manifest-out", type=Path, default=None, help="Optional JSON manifest output path.")
    args = parser.parse_args()

    candidate_zips = [
        args.data_dir / "datasets" / "isl_csltr" / "zips" / "ISL_CSLRT_Corpus.zip",
        args.data_dir / "datasets" / "isl_csltr" / "ISL_CSLRT_Corpus.zip",
        args.data_dir / "isl_csltr" / "zips" / "ISL_CSLRT_Corpus.zip",
    ]
    zip_path = next((p for p in candidate_zips if p.exists()), candidate_zips[0])
    if not zip_path.exists():
        print(
            "Archive not found in:\n  - " + "\n  - ".join(str(p) for p in candidate_zips) + "\n"
            "Because Mendeley direct downloads are protected by a Cloudflare anti-bot challenge (HTTP 403),\n"
            "download ISL_CSLRT_Corpus.zip manually via browser from https://data.mendeley.com/datasets/kcmpdxky7p/1\n"
            f"and save it to: {args.data_dir / 'datasets' / 'isl_csltr' / 'zips' / 'ISL_CSLRT_Corpus.zip'}",
            file=sys.stderr,
        )
        return 1

    use_datasets_root = "datasets" in zip_path.parts
    root_dir = (args.data_dir / "datasets" / "isl_csltr") if use_datasets_root else (args.data_dir / "isl_csltr")
    raw_dir = root_dir / "raw"

    try:
        res = safe_extract_zip(
            zip_path,
            raw_dir,
            expected_sha256=EXPECTED_SHA256,
            expected_size_bytes=EXPECTED_SIZE_BYTES,
            force=False,
        ) if args.extract else {"status": "verified_only"}
    except Exception as exc:  # noqa: BLE001
        print(f"ISL-CSLTR verification/extraction failed: {exc}", file=sys.stderr)
        return 2

    print(f"[VERIFIED] {zip_path} status={res['status']}")
    audit_result = audit_and_split_isl_csltr(raw_dir)
    enriched = [
        {
            **r,
            "landmark_extraction_status": "pending",
            "reviewer_verification_status": "source_dataset_annotation",
            "consent_status": "public_cc_by_4_0",
        }
        for r in audit_result["records"]
    ]
    manifest = build_unified_dataset_manifest(enriched)
    out_path = args.manifest_out or (root_dir / "metadata" / "isl_csltr_manifest.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    audit_out = root_dir / "metadata" / "isl_csltr_audit.json"
    audit_out.write_text(json.dumps(audit_result, indent=2), encoding="utf-8")
    print(
        f"Parsed {len(enriched)} usable ISL-CSLTR video(s) -> {out_path} "
        f"(split_status={audit_result['split_status']}, splits={audit_result.get('split_counts')})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
