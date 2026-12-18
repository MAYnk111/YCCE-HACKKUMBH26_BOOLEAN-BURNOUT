"""Resumable, MD5-verified Zenodo 4010759 downloader for AI4Bharat INCLUDE/INCLUDE-50."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path


def md5_file(path: Path) -> str:
    h = hashlib.md5()
    with path.open("rb") as fh:
        while chunk := fh.read(4 * 1024 * 1024):
            h.update(chunk)
    return h.hexdigest().lower()


def main() -> int:
    parser = argparse.ArgumentParser(description="Download and verify AI4Bharat INCLUDE zips from Zenodo.")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=Path(os.environ.get("CEDALION_DATA_DIR", r"C:\Users\ADMIN\cedalion_data")),
        help="External dataset directory outside Git/OneDrive.",
    )
    parser.add_argument(
        "--categories",
        nargs="*",
        default=None,
        help="Optional category filename prefixes (e.g. Seasons Pronouns).",
    )
    parser.add_argument("--extract", action="store_true", help="Extract verified zip archives.")
    parser.add_argument("--dry-run", action="store_true", help="Print planned downloads without downloading.")
    args = parser.parse_args()

    record_json = args.data_dir / "include" / "metadata" / "zenodo" / "record_4010759.json"
    if not record_json.exists():
        print(f"Missing Zenodo metadata JSON at {record_json}.", file=sys.stderr)
        return 1

    record = json.loads(record_json.read_text(encoding="utf-8"))
    zips_dir = args.data_dir / "include" / "zips"
    videos_dir = args.data_dir / "include" / "videos"
    zips_dir.mkdir(parents=True, exist_ok=True)
    videos_dir.mkdir(parents=True, exist_ok=True)

    zip_entries = [f for f in record.get("files", []) if f.get("key", "").endswith(".zip")]
    if args.categories:
        prefixes = tuple(c.lower() for c in args.categories)
        zip_entries = [f for f in zip_entries if f["key"].lower().startswith(prefixes)]

    print(f"Selected {len(zip_entries)} archive(s), total {sum(f['size'] for f in zip_entries) / 1024**3:.2f} GB.")
    if args.dry_run:
        for entry in zip_entries:
            print(f"  [DRY-RUN] {entry['key']} ({entry['size'] / 1024**2:.1f} MB)")
        return 0

    for entry in zip_entries:
        key = entry["key"]
        expected_md5 = entry["checksum"].split(":")[-1].lower()
        dest = zips_dir / key
        url = f"https://zenodo.org/api/records/4010759/files/{key}/content"

        if dest.exists() and dest.stat().st_size == entry["size"] and md5_file(dest) == expected_md5:
            print(f"[SKIP] Verified {key}")
        else:
            print(f"[DOWNLOAD] {key} ({entry['size'] / 1024**2:.1f} MB)...")
            subprocess.run(["curl.exe", "-L", "-C", "-", "-o", str(dest), url], check=True)
            actual = md5_file(dest)
            if actual != expected_md5:
                print(f"[ERROR] MD5 mismatch for {key}: got {actual}, expected {expected_md5}", file=sys.stderr)
                return 2
            print(f"[VERIFIED] {key} md5={actual}")

        if args.extract:
            with zipfile.ZipFile(dest, "r") as zf:
                zf.extractall(videos_dir)
            print(f"[EXTRACTED] {key} -> {videos_dir}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
