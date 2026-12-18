"""Selective clinical train/val HTTP-Range downloader for verified equivalent INCLUDE glosses ONLY."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from cedalion.data.isl_csltr import select_clinical_train_val_paths

sys.path.insert(0, str(Path(__file__).resolve().parent))
from download_include_test_subset import (  # noqa: E402
    extract_entry_from_remote_zip,
    fetch_remote_zip_directory,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Download clinical INCLUDE train/val clips via Zenodo Range.")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=Path(os.environ.get("CEDALION_DATA_DIR", r"C:\Users\ADMIN\cedalion_data")),
    )
    parser.add_argument("--coverage-json", type=Path, default=Path("clinical_vocabulary_coverage.json"))
    parser.add_argument("--include-needs-verification", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--limit", type=int, default=0)
    args = parser.parse_args()

    targets = select_clinical_train_val_paths(
        args.data_dir,
        args.coverage_json,
        include_needs_verification=args.include_needs_verification,
    )
    if args.limit > 0:
        targets = targets[: args.limit]
    print(f"Selected {len(targets)} train/val clinical INCLUDE clip(s) (strictly 0 test clips).")
    if args.dry_run:
        return 0

    rec = json.loads((args.data_dir / "include" / "metadata" / "zenodo" / "record_4010759.json").read_text(encoding="utf-8"))
    size_map = {f["key"]: int(f["size"]) for f in rec["files"] if f["key"].endswith(".zip")}
    cd_cache = args.data_dir / "include" / "metadata" / "zenodo" / "cd_cache"
    videos_dir = args.data_dir / "include" / "videos"
    parts_dir = args.data_dir / "include" / "zips" / "_parts"

    target_set = {t["relative_path"] for t in targets}
    downloaded: list[dict[str, object]] = []
    for key, sz in sorted(size_map.items()):
        prefix = key.split("_")[0].lower()
        if not any(t.lower().startswith(prefix) for t in target_set):
            continue
        entries = fetch_remote_zip_directory(key, sz, cd_cache)
        for entry in entries:
            if str(entry["name"]) in target_set:
                res = extract_entry_from_remote_zip(key, entry, videos_dir, parts_dir)
                downloaded.append(res)

    manifest_out = args.data_dir / "include" / "metadata" / "downloaded_clinical_train_val_manifest.json"
    manifest_out.write_text(json.dumps(downloaded, indent=2), encoding="utf-8")
    print(f"Downloaded/verified {len(downloaded)} clips -> {manifest_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
