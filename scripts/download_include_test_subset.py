"""Resumable HTTP-Range downloader for official INCLUDE test-split videos inside Zenodo 4010759 zips."""

from __future__ import annotations

import argparse
import json
import os
import struct
import time
import urllib.error
import urllib.request
import zlib
from pathlib import Path

import pandas as pd

ZENODO_RECORD_URL = "https://zenodo.org/records/4010759/files/{key}?download=1"


def _http_range_get(url: str, start: int, end: int, *, timeout: int = 120, retries: int = 4) -> bytes:
    last_err: Exception | None = None
    for attempt in range(retries):
        req = urllib.request.Request(
            url,
            headers={
                "Range": f"bytes={start}-{end}",
                "User-Agent": "CedalionMED04Research/1.0",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except urllib.error.HTTPError as exc:
            last_err = exc
            if exc.code == 429:
                wait_s = int(exc.headers.get("Retry-After", "60"))
                time.sleep(min(wait_s + 2, 70))
                continue
            time.sleep(2 ** attempt)
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            time.sleep(2 ** attempt)
    raise RuntimeError(f"Range fetch failed for {url} [{start}-{end}]: {last_err}")


def fetch_remote_zip_directory(key: str, total_size: int, cache_dir: Path) -> list[dict[str, object]]:
    """Fetch and cache the ZIP Central Directory via two small HTTP Range requests."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_file = cache_dir / f"{key}.cd.json"
    if cache_file.is_file():
        return json.loads(cache_file.read_text(encoding="utf-8"))

    url = ZENODO_RECORD_URL.format(key=key)
    tail_size = min(total_size, 65536 + 22)
    tail = _http_range_get(url, total_size - tail_size, total_size - 1, timeout=60)
    idx = tail.rfind(b"PK\x05\x06")
    if idx < 0:
        raise ValueError(f"Could not locate ZIP End-of-Central-Directory in {key}")

    _, _, _, _, _, cd_size, cd_offset, _ = struct.unpack("<4sHHHHIIH", tail[idx : idx + 22])
    time.sleep(1.0)
    cd = _http_range_get(url, cd_offset, cd_offset + cd_size - 1, timeout=60)

    entries: list[dict[str, object]] = []
    pos = 0
    while pos < len(cd) and cd[pos : pos + 4] == b"PK\x01\x02":
        _, _, _, _, method, _, _, crc, comp_sz, uncomp_sz, nl, el, cl, _, _, _, lho = struct.unpack(
            "<4sHHHHHHIIIHHHHHII", cd[pos : pos + 46]
        )
        name = cd[pos + 46 : pos + 46 + nl].decode("utf-8", errors="replace")
        entries.append(
            {
                "name": name,
                "method": method,
                "crc32": crc,
                "compressed_size": comp_sz,
                "uncompressed_size": uncomp_sz,
                "local_header_offset": lho,
            }
        )
        pos += 46 + nl + el + cl

    cache_file.write_text(json.dumps(entries, indent=2), encoding="utf-8")
    return entries


def _download_range_resumable(url: str, start: int, end: int, part_path: Path, *, chunk_bytes: int = 8 * 1024 * 1024) -> None:
    """Download [start, end] cleanly into part_path with byte-offset resume."""
    total_target = end - start + 1
    existing = part_path.stat().st_size if part_path.is_file() else 0
    if existing > total_target:
        part_path.unlink()
        existing = 0

    mode = "ab" if existing > 0 else "wb"
    cur_start = start + existing
    while cur_start <= end:
        cur_end = min(end, cur_start + chunk_bytes - 1)
        data = _http_range_get(url, cur_start, cur_end, timeout=180)
        if not data:
            raise RuntimeError(f"Empty read on {url} range {cur_start}-{cur_end}")
        with part_path.open(mode) as fh:
            fh.write(data)
        mode = "ab"
        cur_start += len(data)
        time.sleep(0.25)


def extract_entry_from_remote_zip(
    key: str,
    entry: dict[str, object],
    videos_dir: Path,
    parts_dir: Path,
) -> dict[str, object]:
    """Download one zip entry via HTTP Range, inflate, verify CRC-32, and save."""
    name = str(entry["name"])
    method = int(entry["method"])
    expected_crc = int(entry["crc32"])
    comp_sz = int(entry["compressed_size"])
    uncomp_sz = int(entry["uncompressed_size"])
    lho = int(entry["local_header_offset"])

    dest = videos_dir / name
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.is_file() and dest.stat().st_size == uncomp_sz:
        actual_crc = zlib.crc32(dest.read_bytes()) & 0xFFFFFFFF
        if actual_crc == expected_crc:
            return {
                "file_path": name,
                "archive": key,
                "status": "verified_existing",
                "crc32": f"{actual_crc:08x}",
                "bytes": uncomp_sz,
            }

    url = ZENODO_RECORD_URL.format(key=key)
    header_raw = _http_range_get(url, lho, lho + 29, timeout=60)
    _, _, _, _, _, _, _, _, _, nl, el = struct.unpack("<4sHHHHHIIIHH", header_raw[:30])
    data_start = lho + 30 + nl + el
    data_end = data_start + comp_sz - 1

    parts_dir.mkdir(parents=True, exist_ok=True)
    part_path = parts_dir / f"{key}__{Path(name).name}.part"
    t0 = time.perf_counter()
    _download_range_resumable(url, data_start, data_end, part_path)
    dt = time.perf_counter() - t0

    comp_bytes = part_path.read_bytes()
    if len(comp_bytes) != comp_sz:
        raise ValueError(f"Compressed size mismatch for {name}: got {len(comp_bytes)}, expected {comp_sz}")

    raw_bytes = zlib.decompress(comp_bytes, -zlib.MAX_WBITS) if method == 8 else comp_bytes
    if len(raw_bytes) != uncomp_sz:
        raise ValueError(f"Uncompressed size mismatch for {name}: got {len(raw_bytes)}, expected {uncomp_sz}")

    actual_crc = zlib.crc32(raw_bytes) & 0xFFFFFFFF
    if actual_crc != expected_crc:
        raise ValueError(f"CRC-32 mismatch for {name}: got {actual_crc:08x}, expected {expected_crc:08x}")

    dest.write_bytes(raw_bytes)
    part_path.unlink(missing_ok=True)
    return {
        "file_path": name,
        "archive": key,
        "source_url": url,
        "byte_range": f"{data_start}-{data_end}",
        "status": "downloaded_crc_verified",
        "crc32": f"{actual_crc:08x}",
        "compressed_bytes": comp_sz,
        "bytes": uncomp_sz,
        "download_seconds": round(dt, 2),
        "speed_kbps": round((comp_sz / 1024.0) / max(dt, 1e-6), 1),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Download official INCLUDE test-split videos via Zenodo HTTP Range.")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=Path(os.environ.get("CEDALION_DATA_DIR", r"C:\Users\ADMIN\cedalion_data")),
    )
    parser.add_argument(
        "--archives",
        nargs="+",
        default=["Electronics_2of2.zip"],
        help="Zenodo zip archive key(s) sorted by preference.",
    )
    parser.add_argument("--limit", type=int, default=15, help="Max test videos to fetch (0 = all in listed archives).")
    args = parser.parse_args()

    rec_path = args.data_dir / "include" / "metadata" / "zenodo" / "record_4010759.json"
    test_csv = args.data_dir / "models" / "openhands" / "include_metadata" / "Train_Test_Split" / "test_include.csv"
    record = json.loads(rec_path.read_text(encoding="utf-8"))
    size_map = {f["key"]: int(f["size"]) for f in record.get("files", []) if f.get("key", "").endswith(".zip")}
    test_paths = set(pd.read_csv(test_csv)["FilePath"].astype(str))

    cd_cache = args.data_dir / "include" / "metadata" / "zenodo" / "cd_cache"
    videos_dir = args.data_dir / "include" / "videos"
    parts_dir = args.data_dir / "include" / "zips" / "_parts"

    candidates: list[tuple[str, dict[str, object]]] = []
    for key in args.archives:
        entries = fetch_remote_zip_directory(key, size_map[key], cd_cache)
        hits = [e for e in entries if str(e["name"]) in test_paths]
        hits.sort(key=lambda e: int(e["compressed_size"]))
        candidates.extend((key, h) for h in hits)

    if args.limit > 0:
        candidates = candidates[: args.limit]

    results: list[dict[str, object]] = []
    for idx, (key, entry) in enumerate(candidates, start=1):
        print(f"[{idx}/{len(candidates)}] {key} :: {entry['name']} ({int(entry['compressed_size'])/1024**2:.2f} MB)...", flush=True)
        res = extract_entry_from_remote_zip(key, entry, videos_dir, parts_dir)
        results.append(res)
        print(f"    -> {res['status']} crc={res['crc32']}", flush=True)

    manifest_path = args.data_dir / "include" / "metadata" / "downloaded_test_subset_manifest.json"
    manifest_path.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"Saved manifest ({len(results)} entries) to {manifest_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
