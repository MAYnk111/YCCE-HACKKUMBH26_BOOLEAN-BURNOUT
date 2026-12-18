"""Streaming, memory-safe forensic ZIP diagnostic tool (read-only; zero extraction)."""

from __future__ import annotations

import argparse
import json
import struct
import zipfile
import zlib
from collections import Counter
from pathlib import Path

LOCAL_HEADER_SIG = 0x04034B50
CHUNK_BYTES = 1024 * 1024  # 1 MiB streaming buffer


def _read_local_data_offset(fh, header_offset: int) -> tuple[bool, int]:
    """Read 30-byte ZIP local file header to find exact compressed payload start offset."""
    fh.seek(header_offset)
    hdr = fh.read(30)
    if len(hdr) < 30:
        return False, -1
    sig, _ver, _flag, _method, _time, _date, _crc, _csz, _usz, fname_len, extra_len = struct.unpack(
        "<IHHHHHIIIHH", hdr
    )
    if sig != LOCAL_HEADER_SIG:
        return False, -1
    return True, header_offset + 30 + fname_len + extra_len


def _sample_compressed_payload_stats(fh, data_offset: int, compress_size: int) -> dict[str, object]:
    """Inspect compressed byte header & detect all-zero / sparse gaps without reading whole files."""
    if data_offset < 0 or compress_size <= 0:
        return {"head_hex": "", "zero_byte_ratio_sample": None}
    fh.seek(data_offset)
    head = fh.read(min(32, compress_size))
    # Check up to first 64 KiB of compressed stream for unexpected all-zero spans
    fh.seek(data_offset)
    sample = fh.read(min(65536, compress_size))
    zero_count = sample.count(0)
    return {
        "head_hex": head[:16].hex(),
        "ascii_preview": "".join(chr(b) if 32 <= b < 127 else "." for b in head[:32]),
        "sample_len": len(sample),
        "zero_byte_ratio_sample": round(zero_count / max(len(sample), 1), 4),
    }


def diagnose_zip(zip_path: Path, *, max_recorded_failures: int = 50) -> dict[str, object]:
    """Stream every ZIP entry individually via 1 MiB chunks and pinpoint exact failure offsets."""
    if not zip_path.is_file():
        raise FileNotFoundError(f"ZIP not found: {zip_path}")

    passed = 0
    failed = 0
    dir_count = 0
    method_counts: Counter[int] = Counter()
    exc_counts: Counter[str] = Counter()
    failures_recorded: list[dict[str, object]] = []
    min_fail_offset: int | None = None
    max_fail_offset: int | None = None
    passed_before_first_fail = 0
    passed_after_first_fail = 0

    with zipfile.ZipFile(zip_path, "r") as zf, zip_path.open("rb") as raw_fh:
        infos = zf.infolist()
        for idx, info in enumerate(infos):
            if info.is_dir():
                dir_count += 1
                continue
            method_counts[info.compress_type] += 1
            sig_ok, data_offset = _read_local_data_offset(raw_fh, info.header_offset)
            actual_crc = 0
            bytes_read = 0
            err_detail: str | None = None
            err_type: str | None = None

            try:
                with zf.open(info, "r") as entry_fh:
                    while chunk := entry_fh.read(CHUNK_BYTES):
                        actual_crc = zlib.crc32(chunk, actual_crc)
                        bytes_read += len(chunk)
                actual_crc &= 0xFFFFFFFF
                if actual_crc != info.CRC:
                    err_type = "CRCMismatch"
                    err_detail = f"CRC mismatch: expected 0x{info.CRC:08x}, got 0x{actual_crc:08x}"
            except Exception as exc:  # noqa: BLE001
                err_type = type(exc).__name__
                err_detail = str(exc)

            if err_detail is None:
                passed += 1
                if failed == 0:
                    passed_before_first_fail += 1
                else:
                    passed_after_first_fail += 1
            else:
                failed += 1
                exc_counts[f"{err_type}: {err_detail}"] += 1
                if min_fail_offset is None or info.header_offset < min_fail_offset:
                    min_fail_offset = info.header_offset
                end_off = (data_offset + info.compress_size) if data_offset >= 0 else info.header_offset
                if max_fail_offset is None or end_off > max_fail_offset:
                    max_fail_offset = end_off

                if len(failures_recorded) < max_recorded_failures:
                    payload_stats = _sample_compressed_payload_stats(raw_fh, data_offset, info.compress_size)
                    failures_recorded.append(
                        {
                            "entry_index": idx,
                            "filename": info.filename,
                            "compress_type": info.compress_type,
                            "file_size": info.file_size,
                            "compress_size": info.compress_size,
                            "expected_crc": f"0x{info.CRC:08x}",
                            "actual_crc_until_error": f"0x{(actual_crc & 0xFFFFFFFF):08x}",
                            "bytes_decompressed_before_error": bytes_read,
                            "local_header_sig_ok": sig_ok,
                            "header_offset": info.header_offset,
                            "compressed_data_offset": data_offset,
                            "compressed_data_end_offset": end_off,
                            "error_type": err_type,
                            "error_detail": err_detail,
                            **payload_stats,
                        }
                    )

    return {
        "zip_path": str(zip_path),
        "zip_size_bytes": zip_path.stat().st_size,
        "total_central_directory_entries": len(infos) if "infos" in locals() else 0,
        "directory_entries": dir_count,
        "file_entries_tested": passed + failed,
        "compression_methods": dict(method_counts),
        "passed_entries": passed,
        "failed_entries": failed,
        "passed_before_first_failure": passed_before_first_fail,
        "passed_after_first_failure": passed_after_first_fail,
        "failure_span_header_min_offset": min_fail_offset,
        "failure_span_end_max_offset": max_fail_offset,
        "failure_error_summary": dict(exc_counts),
        "first_recorded_failures": failures_recorded,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Memory-safe entry-by-entry ZIP corruption forensic scanner.")
    parser.add_argument("zip_path", type=Path)
    parser.add_argument("--out-json", type=Path, default=None)
    parser.add_argument("--max-failures", type=int, default=50)
    args = parser.parse_args()

    res = diagnose_zip(args.zip_path, max_recorded_failures=args.max_failures)
    text = json.dumps(res, indent=2)
    if args.out_json is not None:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(text, encoding="utf-8")
    summary = {k: v for k, v in res.items() if k != "first_recorded_failures"}
    summary["first_5_failures"] = res["first_recorded_failures"][:5]
    summary["last_recorded_failure"] = res["first_recorded_failures"][-1] if res["first_recorded_failures"] else None
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
