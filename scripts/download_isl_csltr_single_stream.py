"""Controlled single-stream Mendeley ISL-CSLTR downloader (no parallel ranges, no Cloudflare bypass)."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

EXPECTED_SIZE = 8905822924
EXPECTED_SHA256 = "1a849c89c1d53b7e9ce43dc24f6d4f0afd95e707bf256febc26716782b736686"
PUBLIC_API_URL = "https://data.mendeley.com/public-api/datasets/kcmpdxky7p/files?folder_id=root&version=1"
DEFAULT_DEST = Path(r"C:\Users\ADMIN\cedalion_data\downloads\ISL_CSLRT_Corpus_antigravity.zip")
CHUNK_SIZE = 4 * 1024 * 1024  # 4 MiB single stream


def fetch_official_file_metadata() -> dict[str, object]:
    """Retrieve official single-file URL, size, and SHA-256 from Mendeley public-api."""
    req = urllib.request.Request(PUBLIC_API_URL, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        items = json.loads(resp.read().decode("utf-8"))
    for item in items:
        if item.get("filename") == "ISL_CSLRT_Corpus.zip":
            cd = item.get("content_details", {})
            return {
                "filename": item["filename"],
                "size": int(cd.get("size") or item.get("size") or 0),
                "sha256": str(cd.get("sha256_hash") or ""),
                "download_url": str(cd.get("download_url") or ""),
                "download_expiry_time": cd.get("download_expiry_time"),
            }
    raise RuntimeError("ISL_CSLRT_Corpus.zip entry missing from Mendeley public-api response.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Single-stream ISL-CSLTR download & SHA-256/ZIP verifier.")
    parser.add_argument("--dest", type=Path, default=DEFAULT_DEST)
    parser.add_argument("--audit-json", type=Path, default=Path("data/audits/phase4g_download_attempt.json"))
    args = parser.parse_args()

    dest: Path = args.dest
    part = dest.with_name(dest.name + ".part")
    dest.parent.mkdir(parents=True, exist_ok=True)

    du = shutil.disk_usage(dest.parent)
    meta = fetch_official_file_metadata()
    url = str(meta["download_url"])

    report: dict[str, object] = {
        "source_dataset": "https://data.mendeley.com/datasets/kcmpdxky7p/1",
        "metadata_api": PUBLIC_API_URL,
        "download_url": url,
        "single_stream_only": True,
        "range_headers_used": False,
        "resume_used": False,
        "destination": str(dest),
        "disk_free_gb_before": round(du.free / (1024**3), 2),
        "expected_size_bytes": EXPECTED_SIZE,
        "expected_sha256": EXPECTED_SHA256,
        "metadata_size_matches": meta["size"] == EXPECTED_SIZE,
        "metadata_sha256_matches": meta["sha256"] == EXPECTED_SHA256,
        "status": "STARTED",
    }

    if meta["size"] != EXPECTED_SIZE or meta["sha256"] != EXPECTED_SHA256:
        report["status"] = "FAILED_METADATA_MISMATCH"
        args.audit_json.parent.mkdir(parents=True, exist_ok=True)
        args.audit_json.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(json.dumps(report, indent=2))
        return 2

    if part.exists():
        part.unlink()

    t0 = time.perf_counter()
    req = urllib.request.Request(url, method="GET", headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            http_status = int(resp.status)
            hdrs = {k.lower(): v for k, v in resp.headers.items()}
            ctype = hdrs.get("content-type", "")
            clen = hdrs.get("content-length")
            report["http_status"] = http_status
            report["response_headers"] = {
                k: v for k, v in hdrs.items() if k in {"content-type", "content-length", "accept-ranges", "etag", "server", "cf-ray", "cf-mitigated"}
            }
            if "text/html" in ctype.lower():
                report["status"] = "BLOCKED"
                report["blocker"] = "Server returned HTML challenge page instead of binary ZIP payload."
                report["elapsed_sec"] = round(time.perf_counter() - t0, 3)
                args.audit_json.parent.mkdir(parents=True, exist_ok=True)
                args.audit_json.write_text(json.dumps(report, indent=2), encoding="utf-8")
                print(json.dumps(report, indent=2))
                return 3

            downloaded = 0
            last_log_bytes = 0
            hasher = hashlib.sha256()
            with part.open("wb") as out_fh:
                while chunk := resp.read(CHUNK_SIZE):
                    out_fh.write(chunk)
                    hasher.update(chunk)
                    downloaded += len(chunk)
                    if downloaded - last_log_bytes >= 256 * 1024 * 1024:
                        last_log_bytes = downloaded
                        pct = round((downloaded / EXPECTED_SIZE) * 100.0, 2)
                        print(f"[PROGRESS] {downloaded}/{EXPECTED_SIZE} bytes ({pct}%)", flush=True)

        elapsed = round(time.perf_counter() - t0, 3)
        report["elapsed_sec"] = elapsed
        report["bytes_transferred"] = downloaded
        report["content_length_header"] = clen

        if downloaded != EXPECTED_SIZE:
            report["status"] = "FAILED_SIZE_MISMATCH"
            args.audit_json.write_text(json.dumps(report, indent=2), encoding="utf-8")
            print(json.dumps(report, indent=2))
            return 4

        part.replace(dest)
        actual_sha = hasher.hexdigest()
        report["actual_size_bytes"] = dest.stat().st_size
        report["actual_sha256"] = actual_sha
        if actual_sha != EXPECTED_SHA256:
            report["status"] = "FAILED_SHA256_MISMATCH"
            args.audit_json.write_text(json.dumps(report, indent=2), encoding="utf-8")
            print(json.dumps(report, indent=2))
            return 5

        diag_out = Path("data/audits/phase4g_antigravity_zip_forensics.json")
        diag = subprocess.run(
            [sys.executable, "scripts/diagnose_isl_csltr_zip.py", str(dest), "--out-json", str(diag_out)],
            capture_output=True,
            text=True,
            check=True,
        )
        diag_summary = json.loads(diag.stdout)
        report["zip_diagnostic"] = diag_summary
        report["status"] = "VERIFIED" if diag_summary.get("failed_entries", 1) == 0 else "FAILED_ZIP_CRC"
    except urllib.error.HTTPError as err:
        hdrs = {k.lower(): v for k, v in err.headers.items()}
        report["http_status"] = err.code
        report["http_reason"] = err.reason
        report["response_headers"] = {
            k: v for k, v in hdrs.items() if k in {"content-type", "content-length", "server", "cf-ray", "cf-mitigated"}
        }
        report["elapsed_sec"] = round(time.perf_counter() - t0, 3)
        report["status"] = "BLOCKED"
        report["blocker"] = (
            f"HTTP {err.code} {err.reason} (cf-mitigated={hdrs.get('cf-mitigated')}, cf-ray={hdrs.get('cf-ray')}). "
            "Cloudflare blocked automated single-stream transfer; do not bypass."
        )
        if part.exists():
            part.unlink()
    except Exception as exc:  # noqa: BLE001
        report["elapsed_sec"] = round(time.perf_counter() - t0, 3)
        report["status"] = "FAILED"
        report["blocker"] = repr(exc)
        if part.exists():
            part.unlink()

    args.audit_json.parent.mkdir(parents=True, exist_ok=True)
    args.audit_json.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0 if report["status"] == "VERIFIED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
