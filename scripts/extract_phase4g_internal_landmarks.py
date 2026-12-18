"""Resumable CPU-safe parallel landmark extraction for Phase 4G internal benchmark."""

from __future__ import annotations

import csv
import gc
import json
import os
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from cedalion.vision.constants import DEFAULT_TARGET_FPS
from cedalion.vision.extractor import MediaPipeHolisticExtractor
from cedalion.vision.pipeline import extract_video_to_npz

_EXTRACTOR: MediaPipeHolisticExtractor | None = None


def _init_worker(model_path_str: str) -> None:
    global _EXTRACTOR  # noqa: PLW0603
    _EXTRACTOR = MediaPipeHolisticExtractor(Path(model_path_str), video_mode=False)


def _process_one(job: tuple[str, str, str, str, float]) -> list[object]:
    sample_id, split, src_str, dst_str, target_fps = job
    assert _EXTRACTOR is not None
    res = extract_video_to_npz(
        Path(src_str),
        Path(dst_str),
        _EXTRACTOR,
        target_fps=target_fps,
        skip_existing=True,
    )
    return [
        sample_id,
        split,
        res.status,
        res.source_frames,
        res.sampled_frames,
        res.source_fps,
        res.quality_ok_ratio,
        dst_str,
    ]


def main() -> int:
    data_dir = Path(os.environ.get("CEDALION_DATA_DIR", r"C:\Users\ADMIN\cedalion_data"))
    manifest_path = data_dir / "datasets" / "isl_csltr" / "metadata" / "internal_benchmark_manifest.json"
    model_path = data_dir / "models" / "mediapipe" / "holistic_landmarker.task"
    landmarks_root = data_dir / "datasets" / "isl_csltr" / "landmarks"
    landmarks_root.mkdir(parents=True, exist_ok=True)

    mdata = json.loads(manifest_path.read_text(encoding="utf-8"))
    jobs = [
        (str(item["sample_id"]), str(item["split"]), str(item["video_path"]), str(item["npz_path"]), float(DEFAULT_TARGET_FPS))
        for item in mdata["samples"]
    ]

    t0 = time.perf_counter()
    rows: list[list[object]] = []
    with ProcessPoolExecutor(max_workers=2, initializer=_init_worker, initargs=(str(model_path),)) as pool:
        for idx, row in enumerate(pool.map(_process_one, jobs), start=1):
            rows.append(row)
            if idx % 50 == 0 or idx == len(jobs):
                elapsed = round(time.perf_counter() - t0, 1)
                print(f"[EXTRACT] {idx}/{len(jobs)} done in {elapsed}s (last={row[2]})", flush=True)
                gc.collect()

    csv_path = landmarks_root / "extraction_manifest.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["sample_id", "split", "status", "source_frames", "sampled_frames", "source_fps", "quality_ok_ratio", "output_npz"])
        w.writerows(rows)

    print(f"Extraction finished: {len(rows)} clips -> {csv_path} in {round(time.perf_counter()-t0, 2)}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
