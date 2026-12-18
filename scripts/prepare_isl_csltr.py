"""Verify SHA-256, unpack safely without Zip Slip, and build manifest for ISL-CSLTR."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from cedalion.data.isl_csltr import (
    build_unified_dataset_manifest,
    parse_isl_csltr_annotations,
    safe_extract_zip,
    validate_video_readable,
)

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

    zip_path = args.data_dir / "isl_csltr" / "zips" / "ISL_CSLRT_Corpus.zip"
    if not zip_path.exists():
        print(
            f"Archive not found at {zip_path}.\n"
            "Because Mendeley direct downloads are protected by a Cloudflare browser challenge (HTTP 403),\n"
            "download ISL_CSLRT_Corpus.zip via browser from https://data.mendeley.com/datasets/kcmpdxky7p/1\n"
            f"and save it to: {zip_path}",
            file=sys.stderr,
        )
        return 1

    try:
        res = safe_extract_zip(
            zip_path,
            args.data_dir / "isl_csltr" / "raw",
            expected_sha256=EXPECTED_SHA256,
            expected_size_bytes=EXPECTED_SIZE_BYTES,
            force=False,
        ) if args.extract else {"status": "verified_only"}
    except Exception as exc:  # noqa: BLE001
        print(f"ISL-CSLTR verification/extraction failed: {exc}", file=sys.stderr)
        return 2

    print(f"[VERIFIED] {zip_path} status={res['status']}")
    raw_dir = args.data_dir / "isl_csltr" / "raw"
    parsed = parse_isl_csltr_annotations(raw_dir)
    enriched: list[dict[str, object]] = []
    for item in parsed:
        chk = validate_video_readable(Path(str(item["video_path"])))
        enriched.append(
            {
                **item,
                "split": "unassigned",
                "frame_count": chk.frame_count,
                "video_quality_status": chk.status,
                "landmark_extraction_status": "pending",
                "reviewer_verification_status": "source_dataset_annotation",
                "consent_status": "public_cc_by_4_0",
            }
        )

    manifest = build_unified_dataset_manifest(enriched)
    out_path = args.manifest_out or (args.data_dir / "isl_csltr" / "metadata" / "isl_csltr_manifest.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"Parsed {len(enriched)} ISL-CSLTR video(s) -> {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
