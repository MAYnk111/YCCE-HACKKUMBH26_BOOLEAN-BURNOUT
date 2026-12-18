"""Batch memory-safe MediaPipe landmark extraction CLI for INCLUDE, ISL-CSLTR, or custom folders."""

from __future__ import annotations

import argparse
import csv
import gc
import json
import os
import sys
from pathlib import Path

from cedalion.data.loaders import load_include_github_splits, scan_isl_csltr_directory
from cedalion.vision.constants import DEFAULT_TARGET_FPS
from cedalion.vision.extractor import MediaPipeHolisticExtractor
from cedalion.vision.pipeline import extract_video_to_npz


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract MediaPipe landmarks into compact .npz sequences.")
    parser.add_argument("--dataset", choices=["include", "include50", "isl_csltr", "manifest", "video_dir"], required=True)
    parser.add_argument("--manifest", type=Path, default=None, help="JSON manifest path when --dataset=manifest.")
    parser.add_argument("--video-dir", type=Path, default=None, help="Required when --dataset=video_dir.")
    parser.add_argument("--output-dir", type=Path, default=None, help="Optional output dir for .npz files.")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=Path(os.environ.get("CEDALION_DATA_DIR", r"C:\Users\ADMIN\cedalion_data")),
    )
    parser.add_argument("--model-path", type=Path, default=None)
    parser.add_argument("--target-fps", type=float, default=DEFAULT_TARGET_FPS)
    parser.add_argument("--limit", type=int, default=0, help="Optional max clips to process (0 = all).")
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()

    model_path = args.model_path or (args.data_dir / "models" / "mediapipe" / "holistic_landmarker.task")
    if not model_path.is_file():
        print(f"Missing MediaPipe model at {model_path}. Run scripts/download_mediapipe_models.py.", file=sys.stderr)
        return 1

    jobs: list[tuple[str, str, Path, Path]] = []
    if args.dataset in {"include", "include50"}:
        records = load_include_github_splits(args.data_dir, subset=args.dataset, check_video_files=True)
        present = [r for r in records if r.file_exists]
        if not present:
            print(
                f"No raw {args.dataset} video files found on disk under {args.data_dir / 'include' / 'videos'}.\n"
                "Metadata is audited, but raw Zenodo zips have not been downloaded/extracted yet.",
                file=sys.stderr,
            )
            return 2
        out_root = args.output_dir or (args.data_dir / "include" / "landmarks")
        for r in present:
            src = args.data_dir / "include" / "videos" / r.relative_path
            dst = out_root / r.split / f"{Path(r.relative_path).with_suffix('.npz').as_posix()}"
            jobs.append((r.sample_id, r.split, src, dst))
    elif args.dataset == "isl_csltr":
        records = scan_isl_csltr_directory(args.data_dir)
        if not records:
            print(
                f"No ISL-CSLTR videos found under {args.data_dir / 'isl_csltr' / 'raw'}.\n"
                "Download ISL_CSLRT_Corpus.zip via browser and run scripts/prepare_isl_csltr.py --extract.",
                file=sys.stderr,
            )
            return 2
        out_root = args.output_dir or (args.data_dir / "isl_csltr" / "landmarks")
        for r in records:
            src = args.data_dir / "isl_csltr" / "raw" / r.relative_path
            dst = out_root / f"{Path(r.relative_path).with_suffix('.npz').as_posix()}"
            jobs.append((r.sample_id, r.split, src, dst))
    elif args.dataset == "manifest":
        if not args.manifest or not args.manifest.is_file():
            print("--manifest must point to a valid JSON manifest.", file=sys.stderr)
            return 1
        mdata = json.loads(args.manifest.read_text(encoding="utf-8"))
        out_root = args.output_dir or (args.data_dir / "datasets" / "isl_csltr" / "landmarks")
        for item in mdata.get("samples", []):
            jobs.append((str(item["sample_id"]), str(item["split"]), Path(item["video_path"]), Path(item["npz_path"])))
    else:
        if not args.video_dir or not args.video_dir.is_dir():
            print("--video-dir must point to an existing directory.", file=sys.stderr)
            return 1
        out_root = args.output_dir or (args.video_dir / "landmarks_npz")
        exts = {".mp4", ".mov", ".avi", ".mkv"}
        for p in sorted(args.video_dir.rglob("*")):
            if p.is_file() and p.suffix.lower() in exts:
                rel = p.relative_to(args.video_dir)
                jobs.append((rel.as_posix(), "custom", p, out_root / rel.with_suffix(".npz")))

    if args.limit > 0:
        jobs = jobs[: args.limit]

    manifest_csv = out_root / "extraction_manifest.csv"
    manifest_csv.parent.mkdir(parents=True, exist_ok=True)
    rows: list[list[object]] = []

    with MediaPipeHolisticExtractor(model_path, video_mode=False) as extractor:
        for idx, (sid, split, src, dst) in enumerate(jobs, start=1):
            res = extract_video_to_npz(
                src,
                dst,
                extractor,
                target_fps=args.target_fps,
                skip_existing=not args.overwrite,
            )
            rows.append([sid, split, res.status, res.source_frames, res.sampled_frames, res.source_fps, res.quality_ok_ratio, str(dst)])
            if idx % 16 == 0:
                gc.collect()

    with manifest_csv.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["sample_id", "split", "status", "source_frames", "sampled_frames", "source_fps", "quality_ok_ratio", "output_npz"])
        w.writerows(rows)

    print(f"Processed {len(rows)} video(s). Manifest written to {manifest_csv}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
