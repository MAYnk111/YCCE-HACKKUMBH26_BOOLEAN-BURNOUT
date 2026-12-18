"""Verify SHA-256 and extract manually downloaded ISL-CSLTR corpus archive."""

from __future__ import annotations

import argparse
import os
import sys
import zipfile
from pathlib import Path

from cedalion.data.audit import verify_file_checksum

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

    actual_size = zip_path.stat().st_size
    if actual_size != EXPECTED_SIZE_BYTES:
        print(f"Size mismatch: {actual_size} != {EXPECTED_SIZE_BYTES}", file=sys.stderr)
        return 2

    if not verify_file_checksum(zip_path, EXPECTED_SHA256, algorithm="sha256"):
        print("SHA-256 verification failed!", file=sys.stderr)
        return 3

    print(f"[VERIFIED] {zip_path} ({actual_size} bytes, sha256={EXPECTED_SHA256})")
    if args.extract:
        raw_dir = args.data_dir / "isl_csltr" / "raw"
        raw_dir.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(zip_path, "r") as zf:
            zf.extractall(raw_dir)
        print(f"[EXTRACTED] -> {raw_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
